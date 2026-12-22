# Medicare Part D Cost Pipeline

An end-to-end analytics pipeline on public CMS data: Python ingestion, a DuckDB
warehouse, dbt models with tests, Dagster orchestration, GitHub Actions CI, and a
natural-language "ask the warehouse" tool built on Claude, with an eval set that
measures its accuracy.

It is deliberately small: one dataset, two years, about 230,000 rows. The point is
to show each layer done properly, not to cover every drug question.

Built with [Claude Code](https://claude.com/claude-code), Anthropic's AI coding tool,
including the code, the docs and the eval questions.

## The business question

**What drove the growth in Medicare Part D drug spending from 2023 to 2024, and
how did it differ by state?**

A health plan's pharmacy and finance teams ask this every year. To answer it you
need clean, trusted drug-level and state-level cost data, and that is what this
pipeline builds.

## What this project covers

| Skill | Where it is |
|---|---|
| Python ingestion from a public API/file source | [`pipeline/ingest.py`](pipeline/ingest.py) |
| Data warehouse (DuckDB, a local single-file database) | `warehouse/health.duckdb`, built by the pipeline |
| dbt: staging, intermediate and mart layers | [`transform/models/`](transform/models) |
| Dimensional modeling (star schema) | [`transform/models/marts/`](transform/models/marts) |
| dbt tests: built-in, custom generic, singular | `_*.yml` files, [`transform/tests/`](transform/tests) |
| Orchestration (Dagster) | [`orchestration/definitions.py`](orchestration/definitions.py) |
| Data-quality checks after the build | [`pipeline/quality.py`](pipeline/quality.py) |
| CI (GitHub Actions) | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| LLM natural-language-to-SQL with guardrails | [`ask/ask_warehouse.py`](ask/ask_warehouse.py), [`ask/sql_guard.py`](ask/sql_guard.py) |
| LLM evaluation (20 questions, execution accuracy) | [`ask/eval_questions.yaml`](ask/eval_questions.yaml), [`ask/run_eval.py`](ask/run_eval.py) |

## Architecture

```mermaid
flowchart LR
    CMS["data.cms.gov<br/>Part D Prescribers<br/>by Geography and Drug<br/>2023 + 2024 CSVs"]

    subgraph Dagster["Dagster job: full_pipeline"]
        direction LR
        ING["1. Ingest<br/>pipeline/ingest.py"]
        DBT["2. dbt build<br/>models + tests"]
        DQ["3. Quality checks<br/>pipeline/quality.py"]
        ING --> DBT --> DQ
    end

    subgraph DuckDB["DuckDB warehouse (one file)"]
        direction TB
        RAW[("raw<br/>text, as published")]
        STG[("staging<br/>typed, renamed")]
        INT[("intermediate<br/>keys, filters")]
        MARTS[("marts<br/>star schema +<br/>reporting tables")]
        RAW --> STG --> INT --> MARTS
    end

    CMS --> ING
    ING --> RAW
    DBT -.builds.-> STG
    DQ -.reads.-> MARTS

    subgraph AI["Ask the warehouse"]
        Q["Question in English"] --> CL["Claude<br/>claude-opus-5-6"]
        CL --> G["SQL guard<br/>SELECT only, marts only"]
        G --> RUN["Read-only DuckDB<br/>connection"]
    end
    MARTS --> RUN
    MARTS -. "dbt column docs<br/>(manifest.json)" .-> CL
```

CI runs the same steps on a small sample committed to the repo, so it never
depends on the CMS website and needs no secrets.

## Data model

The marts layer is a star schema with two fact tables that share the drug
dimension, plus two reporting tables built on top of them.

```mermaid
erDiagram
    dim_drug ||--o{ fct_prescribing_state : drug_key
    dim_geography ||--o{ fct_prescribing_state : geography_key
    dim_drug ||--o{ fct_prescribing_national : drug_key

    dim_drug {
        varchar drug_key PK
        varchar brand_name
        varchar generic_name
        bool is_opioid
        bool is_antibiotic
        bool is_antipsychotic
    }
    dim_geography {
        varchar geography_key PK
        varchar geo_code
        varchar geo_name
        varchar state_abbr
        varchar geo_type
        varchar census_region
    }
    fct_prescribing_state {
        varchar prescribing_key PK
        varchar geography_key FK
        varchar drug_key FK
        int data_year
        int claim_count
        double fill_30day_count
        decimal total_drug_cost
        int beneficiary_count
    }
    fct_prescribing_national {
        varchar national_prescribing_key PK
        varchar drug_key FK
        int data_year
        int claim_count
        decimal total_drug_cost
    }
```

| Table | Grain | Rows (full data) |
|---|---|---|
| `dim_drug` | one drug (brand name + generic name) | 3,843 |
| `dim_geography` | one state-level geography (states, DC, territories, CMS "Unknown" etc.) | 61 |
| `fct_prescribing_state` | state x drug x year | 226,356 |
| `fct_prescribing_national` | drug x year | 7,239 |
| `mart_state_year_summary` | state x year, with year-over-year change | 121 |
| `mart_drug_national_yoy` | drug, 2023 vs 2024 side by side | 3,843 |

Design choices worth knowing:

- **Why two fact tables?** CMS publishes a National row and state rows for each
  drug. States add up to slightly less than National (about 0.2% less), because
  CMS hides state rows with fewer than 11 claims. Keeping them separate stops
  anyone from adding states and National together, which would double-count.
  A dbt test checks that states reconcile to National within that expected band.
- **Additive vs non-additive measures.** Claims and cost can be summed. Beneficiary
  and prescriber counts cannot be summed across drugs (one person on three drugs
  is counted three times). The column docs say so, and the AI tool is told so.
- **Raw is stored as text.** The loader never casts types, so a bad value in a
  new file cannot break ingestion; casting happens in the staging model, where it
  is tested.

## How to run it

Requirements: macOS or Linux, [uv](https://docs.astral.sh/uv/) and `make`.
uv installs Python 3.12 and every dependency into a local `.venv`.

```bash
git clone <this repo> && cd portfolio-health-pipeline
make pipeline
```

`make pipeline` installs dependencies, downloads the two CMS files (about 28 MB,
cached in `data/raw/`), and runs the Dagster job: ingest, then `dbt build`, then
the quality checks. It takes about 30 seconds after the download.

Other commands:

```bash
make sample-pipeline   # what CI runs: the same steps on the committed sample
make test              # Python unit tests for the SQL guard and the eval scorer
make docs              # dbt docs site with the lineage graph, at http://localhost:8080
make dagster-ui        # Dagster UI with asset lineage and run history, at http://localhost:3000
make charts            # rebuild the charts below from the marts
```

The AI tool needs an Anthropic API key. Keep the key in your shell or in a `.env`
file. `.env` is git-ignored, so it is never committed:

```bash
cp .env.example .env      # then put your key in .env (git-ignored); make loads it
make ask Q="Which 5 states had the highest drug cost in 2024?"
make eval
```

## Key findings

All figures are gross drug cost (what plans, patients and others paid together),
**before manufacturer rebates**, which CMS does not publish at this level. Net cost
to Medicare is lower, by different amounts for different drugs.

**1. Total cost grew 4.6%, and all of the growth came from claim volume and drug mix.**
National Part D drug cost went from $275.8B in 2023 to $288.6B in 2024 (+$12.8B).
Claims rose 5.8% (1.62B to 1.71B), while average cost per claim dipped from
$170.57 to $168.65. Spending grew because there were more prescriptions,
concentrated in expensive drugs. The average prescription did not get more expensive.

**2. A handful of drugs explain the increase, led by diabetes and GLP-1 drugs.**
The ten drugs with the biggest increases added $18.8B, more than the total net
increase, because 2,455 of 3,843 drugs went down. Mounjaro (+$4.0B) and Ozempic
(+$3.8B) led. Several insulins fell sharply (Lantus Solostar -$2.5B,
Novolog Flexpen -$1.6B), which matches the insulin list-price cuts makers announced
for 2024. This data shows the drop but cannot by itself prove the cause.

![Top 10 drug cost increases](docs/images/top_drug_cost_increases.png)

**3. Spending on GLP-1 products rose from $22.6B to $27.9B (+23%).** This total
includes every product whose generic name contains a GLP-1 ingredient, including two
insulin combinations. Within the class, spending moved from Trulicity and Victoza
toward Ozempic and Mounjaro.

![GLP-1 product cost](docs/images/glp1_cost_by_product.png)

**4. State growth ranged from -2% to +15%.** DC (+14.7%), Utah and Maryland grew
fastest; Maine was the only state where cost fell. These are prescriber-state
totals with no population adjustment (see limitations), so they show where
spending changed, not why.

![State cost growth](docs/images/state_cost_growth.png)

**5. Beneficiaries paid a smaller share out of pocket.** Out-of-pocket cost fell
from 6.8% to 6.1% of total drug cost. That fits the 2024 Part D change that removed
cost sharing in the catastrophic coverage phase. As with the insulins, the
data matches that explanation but does not prove it.

## Ask the warehouse (AI layer)

`ask/ask_warehouse.py` turns a plain-English question into SQL, runs it, and
returns the result.

Example (real output, SQL reformatted for width):

```text
$ make ask Q="Which 5 states had the highest share of claims for opioids in 2024, and what was their cost per claim?"

SQL:
SELECT geo_name, opioid_claim_share, cost_per_claim
FROM marts.mart_state_year_summary
WHERE data_year = 2024 AND geo_type = 'state_or_dc'
ORDER BY opioid_claim_share DESC NULLS LAST LIMIT 5

How: Ranks the 50 states plus DC by the fraction of 2024 Part D claims that were
for opioid-flagged drugs and returns the top 5. Cost per claim is the state's
overall gross drug cost per claim across all drugs, not just opioids.

geo_name  opioid_claim_share  cost_per_claim
Alabama   0.0520              164.51
Utah      0.0513              157.68
Idaho     0.0502              155.60
Oklahoma  0.0477              157.58
Arkansas  0.0474              131.66
```

How it works:

1. **Schema context from dbt.** The prompt lists every `marts` table and column,
   with the descriptions from the dbt YAML files (read from `manifest.json`).
   The docs a person reads and the context the model reads come from the same file.
2. **Structured output.** The model must answer as JSON `{sql, explanation}`,
   or return `sql: null` when the data cannot answer the question.
3. **Guardrails enforced in code, not just in the prompt.** The guard
   ([`ask/sql_guard.py`](ask/sql_guard.py)) parses the SQL with sqlglot and accepts only a
   single SELECT that reads `marts` tables. It rejects other schemas, file-reading
   functions like `read_csv`, and multiple statements, and caps results at 1,000 rows.
   The DuckDB connection is also read-only with file and URL access turned off.
   Unit tests cover the rejected cases.
4. **One self-correction.** If DuckDB returns an error, the error goes back to
   the model once so it can fix the query.

### Evaluation

[`ask/eval_questions.yaml`](ask/eval_questions.yaml) has 20 questions, from simple
totals to multi-table joins and year-over-year comparisons. One question can't be
answered from this data (drug rebates), and the model passes it only by declining.
Each answerable question has a reference ("gold") SQL query.
[`ask/run_eval.py`](ask/run_eval.py) runs gold and model queries and compares the
**results**, not the SQL text. The comparison ignores column names, extra columns
and row order, and allows a 0.5% numeric tolerance; see [`ask/scoring.py`](ask/scoring.py).

**Result:** 20/20 on 2026-12-22 with `claude-opus-5-6`: 19 correct answers and one
correct decline, all on the first attempt. The run took 32 seconds and cost about
$0.08 in API usage (with the schema prompt already cached).

Limits of this eval: 20 questions is small, and the questions and the
schema docs were written together, so the score shows the tool works on questions like these. It
does not show how well it handles any question a user might ask. This is one run,
and a perfect score also means the set is too easy to show where the tool breaks.
Harder and more ambiguous questions are the next step.

## Testing and data quality

`dbt build` runs 64 data tests; then 6 warehouse checks run. Three layers, each catching a different kind of problem:

| Layer | What it checks | Examples |
|---|---|---|
| dbt generic tests | rules for each model | unique and not-null keys, foreign keys to dimensions, accepted values, custom `non_negative` and `unique_combination` (grain) tests |
| dbt singular tests | business logic | staging row counts match raw exactly; states reconcile to National within 97-100.1%; the summary mart's dollars match the fact table to the cent (catches join fan-out) |
| `pipeline/quality.py` (6 checks) | does this batch look normal? | both years present, all 50 states + DC present, row counts and national cost within expected year-over-year bands, suppression rate, plausible cost per claim |

One data issue in the source is handled on purpose: each year's CMS file has one
"State" row with no state code. A warn-level dbt test reports it, and the
intermediate model removes it before the marts. Running `dbt build` shows
`PASS=72 WARN=1`, and that warning is this row.

Another source quirk: CMS sets drug class flags on each row, and for about 50
drugs the antipsychotic flag differs between states or years. `dim_drug` marks a
drug as antipsychotic if any row flags it, and the column doc says so.

## Limitations

- **Gross cost, not net.** No rebates, so these numbers overstate what Medicare
  and plans finally pay, more for some drugs than others.
- **Location is the prescriber's state**, not the patient's.
- **No population or enrollment data**, so there are no per-member or per-capita
  comparisons between states. State differences partly reflect state size and age mix.
- **Two years only.** Year-over-year change, not a trend.
- **Small counts are suppressed by CMS** (fewer than 11 claims or beneficiaries),
  so state rows undercount rare drugs slightly.

## Next steps

- Add Part D enrollment by state to compute cost per enrollee.
- Load more years (CMS publishes 2013 onward) with dbt incremental models.
- Run the same dbt project on Snowflake or MotherDuck by adding a profile target.
- Add a small dashboard (e.g. Evidence or Streamlit) on top of the marts.
- Grow the eval set with real user questions and track accuracy over time in CI
  on a schedule, separate from the main build.

## Repo layout

```text
pipeline/        ingest.py, quality.py, make_sample.py, config.py
transform/       dbt project: models/{staging,intermediate,marts}, tests/, seeds/, macros/
orchestration/   Dagster definitions (assets, checks, job)
ask/             NL-to-SQL tool, SQL guard, eval set, eval runner, scorer
analysis/        chart script for this README
tests/           pytest unit tests
data/sample/     small committed sample used by CI (about 7,300 rows)
docs/images/     charts
```

Data source: Centers for Medicare & Medicaid Services, [Medicare Part D Prescribers - by Geography and Drug](https://data.cms.gov/provider-summary-by-type-of-service/medicare-part-d-prescribers/medicare-part-d-prescribers-by-geography-and-drug).
