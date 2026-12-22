"""Ask the warehouse a question in plain English; Claude writes the SQL.

Flow for one question:
  1. Build a schema description of the `marts` tables from two places:
     DuckDB (column names and types) and dbt's manifest.json (the table and
     column descriptions written in transform/models/marts/_marts.yml).
     Keeping the docs in dbt means the AI tool and the human docs share one source.
  2. Send the question and that schema to Claude (claude-opus-5-6). Structured
     output forces the reply into {"sql": ..., "explanation": ...}.
  3. Check the SQL with ask/sql_guard.py (read-only, marts tables only).
  4. Run it on a read-only DuckDB connection. If DuckDB raises an error, send
     the error back to Claude once so it can fix the query.

Usage:
    export ANTHROPIC_API_KEY=...        # never commit this
    uv run python -m ask.ask_warehouse "Which 5 states had the highest drug cost in 2024?"
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field

import anthropic
import duckdb

from ask.sql_guard import ALLOWED_SCHEMA, UnsafeSQLError, validate
from pipeline.config import DBT_PROJECT_DIR, DUCKDB_PATH

MODEL = "claude-opus-5-6"
MANIFEST_PATH = DBT_PROJECT_DIR / "target" / "manifest.json"

SYSTEM_RULES = """You translate questions about Medicare Part D prescription drug data into one DuckDB SQL query.

Data: CMS "Medicare Part D Prescribers - by Geography and Drug", calendar years 2023 and 2024, \
modeled as a star schema in the `marts` schema (described below).

Rules:
- Write exactly one read-only SELECT (CTEs are fine). DuckDB SQL dialect.
- Use only the tables listed below, always schema-qualified, e.g. marts.dim_drug.
- National totals come from marts.fct_prescribing_national, not from summing states.
- "States" means the 50 states plus DC: dim_geography.geo_type = 'state_or_dc' \
(mart_state_year_summary has geo_type too). Include territories only if asked.
- Never sum beneficiary_count or prescriber_count across drugs; they are not additive.
- Costs are gross drug cost in US dollars before rebates. Return raw numbers: no ROUND, \
no formatting, no unit conversion. Keep shares and _pct columns as fractions (0.05 = 5%).
- Match drug names case-insensitively (ILIKE or lower()). A drug's brand and generic name \
are both in dim_drug; brand_name is the product as dispensed (e.g. 'Ozempic').
- Return only the columns needed to answer: the label column(s) and the value(s) asked for.
- For "top N" questions, ORDER BY the measure and LIMIT N.
- If the question cannot be answered from these tables, set sql to null and say why in explanation."""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "sql": {"type": ["string", "null"], "description": "One DuckDB SELECT query, or null if unanswerable."},
        "explanation": {"type": "string", "description": "One or two sentences on how the query answers the question."},
    },
    "required": ["sql", "explanation"],
    "additionalProperties": False,
}


@dataclass
class Answer:
    question: str
    sql: str | None = None
    explanation: str = ""
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    error: str | None = None
    declined: bool = False  # the model answered "not answerable", as opposed to a failed call
    attempts: int = 0
    input_tokens: int = 0  # uncached input only; the API reports cached tokens separately
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0


def connect_read_only() -> duckdb.DuckDBPyConnection:
    """Read-only, and no access to files or URLs from SQL."""
    return duckdb.connect(str(DUCKDB_PATH), read_only=True, config={"enable_external_access": False})


def mart_tables(con: duckdb.DuckDBPyConnection) -> dict[str, list[tuple[str, str]]]:
    rows = con.execute(
        """
        select table_name, column_name, data_type
        from information_schema.columns
        where table_schema = ?
        order by table_name, ordinal_position
        """,
        [ALLOWED_SCHEMA],
    ).fetchall()
    tables: dict[str, list[tuple[str, str]]] = {}
    for table, column, dtype in rows:
        tables.setdefault(table, []).append((column, dtype))
    return tables


def schema_context(con: duckdb.DuckDBPyConnection) -> str:
    """Describe every marts table using DuckDB types plus dbt descriptions."""
    docs: dict[str, dict] = {}
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text())
        for node in manifest["nodes"].values():
            if node["resource_type"] == "model" and node["schema"] == ALLOWED_SCHEMA:
                docs[node["name"]] = node
    parts = []
    for table, cols in mart_tables(con).items():
        node = docs.get(table, {})
        desc = " ".join(node.get("description", "").split())
        lines = [f"TABLE {ALLOWED_SCHEMA}.{table}" + (f"\n  -- {desc}" if desc else "")]
        col_docs = node.get("columns", {})
        for name, dtype in cols:
            cdesc = " ".join(col_docs.get(name, {}).get("description", "").split())
            lines.append(f"  {name} {dtype}" + (f"  -- {cdesc}" if cdesc else ""))
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


class WarehouseAsker:
    def __init__(self) -> None:
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
        self.con = connect_read_only()
        self.allowed_tables = set(mart_tables(self.con))
        # The system prompt is identical for every question, so mark it cacheable:
        # repeat questions (like the eval run) reuse it at a fraction of the cost.
        self.system = [
            {
                "type": "text",
                "text": SYSTEM_RULES + "\n\nSchema:\n\n" + schema_context(self.con),
                "cache_control": {"type": "ephemeral"},
            }
        ]

    def _generate(self, messages: list[dict], answer: Answer) -> dict:
        response = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=self.system,
            messages=messages,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
            # If the request is ever declined by a safety classifier, the API
            # retries it on a fallback model inside the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        answer.input_tokens += response.usage.input_tokens
        answer.cache_write_tokens += response.usage.cache_creation_input_tokens or 0
        answer.cache_read_tokens += response.usage.cache_read_input_tokens or 0
        answer.output_tokens += response.usage.output_tokens
        if response.stop_reason == "refusal":
            raise RuntimeError("the model declined to answer this question")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("the model ran out of output tokens")
        if response.stop_reason != "end_turn":  # e.g. schema_enforcement_failed: the JSON can't be trusted
            raise RuntimeError(f"the model stopped early: {response.stop_reason}")
        text = [b.text for b in response.content if b.type == "text"][-1]
        return json.loads(text)

    def ask(self, question: str, max_attempts: int = 2) -> Answer:
        answer = Answer(question=question)
        messages: list[dict] = [{"role": "user", "content": question}]
        for attempt in range(1, max_attempts + 1):
            answer.attempts = attempt
            try:
                reply = self._generate(messages, answer)
            except (anthropic.APIError, RuntimeError) as e:
                answer.error = f"model call failed: {e}"
                return answer
            answer.sql, answer.explanation = reply["sql"], reply["explanation"]
            if not answer.sql:
                answer.declined = True
                answer.error = "model said the question cannot be answered from the marts"
                return answer
            try:
                safe_sql = validate(answer.sql, self.allowed_tables)
                cur = self.con.execute(safe_sql)
                answer.rows = cur.fetchall()
                answer.columns = [d[0] for d in cur.description]
                answer.error = None
                return answer
            except (UnsafeSQLError, duckdb.Error) as e:
                answer.error = f"{type(e).__name__}: {e}"
                # Give the model one chance to repair its query using the error text.
                messages += [
                    {"role": "assistant", "content": json.dumps(reply)},
                    {"role": "user", "content": f"That query failed with this error:\n{e}\nReturn a corrected query."},
                ]
        return answer


def _print_answer(a: Answer) -> None:
    print(f"\nQ: {a.question}")
    if a.sql:
        print(f"\nSQL:\n{a.sql}\n")
    if a.explanation:
        print(f"How: {a.explanation}\n")
    if a.error:
        print(f"Error: {a.error}")
        return
    widths = [max(len(str(c)), *(len(_fmt(r[i])) for r in a.rows[:20])) for i, c in enumerate(a.columns)] if a.rows else []
    print("  ".join(str(c).ljust(w) for c, w in zip(a.columns, widths)))
    for r in a.rows[:20]:
        print("  ".join(_fmt(v).ljust(w) for v, w in zip(r, widths)))
    if len(a.rows) > 20:
        print(f"... {len(a.rows) - 20} more rows")


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.4f}" if abs(v) < 10 else f"{v:,.2f}"
    return str(v)


def main() -> None:
    if len(sys.argv) < 2:
        print('usage: uv run python -m ask.ask_warehouse "your question"')
        sys.exit(2)
    _print_answer(WarehouseAsker().ask(" ".join(sys.argv[1:])))


if __name__ == "__main__":
    main()
