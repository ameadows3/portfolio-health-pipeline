"""Build the README charts straight from the marts (so they always match the data).

Usage:  uv run python -m analysis.make_charts
Writes PNGs to docs/images/.
"""

from __future__ import annotations

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, MultipleLocator, PercentFormatter  # noqa: E402

from pipeline.config import DUCKDB_PATH, REPO_ROOT  # noqa: E402

OUT = REPO_ROOT / "docs" / "images"

# Colors: a validated colorblind-safe pair (blue, orange) plus neutral text/grid.
BLUE, ORANGE = "#2a78d6", "#eb6834"
SURFACE, TEXT, TEXT_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"

GLP1_PATTERN = "semaglutide|tirzepatide|dulaglutide|liraglutide|exenatide|lixisenatide"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": TEXT_2, "xtick.color": TEXT_2, "ytick.color": TEXT_2,
    "text.color": TEXT, "font.size": 10, "axes.titlesize": 13, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8,
})

billions = FuncFormatter(lambda v, _: f"${v / 1e9:,.0f}B" if abs(v) >= 1e9 or v == 0 else f"${v / 1e9:,.1f}B")


def _finish(fig, ax, title: str, subtitle: str, name: str) -> None:
    ax.set_title(title, loc="left", pad=24)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, color=TEXT_2, fontsize=9.5, va="bottom")
    fig.text(0.01, 0.01, "Source: CMS Medicare Part D Prescribers by Geography and Drug, 2023-2024. Gross cost before rebates.",
             color=TEXT_2, fontsize=8)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path = OUT / name
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"wrote {path.relative_to(REPO_ROOT)}")


def chart_top_drug_increases(con) -> None:
    rows = con.execute(
        """
        select brand_name, total_drug_cost_change
        from marts.mart_drug_national_yoy
        order by total_drug_cost_change desc limit 10
        """
    ).fetchall()
    total_change = con.execute("select sum(total_drug_cost_change) from marts.mart_drug_national_yoy").fetchall()[0][0]
    names = [r[0] for r in rows][::-1]
    vals = [float(r[1]) for r in rows][::-1]
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.barh(names, vals, color=BLUE, height=0.6)
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(billions)
    for y, v in enumerate(vals):
        ax.text(v, y, f"  +${v / 1e9:.1f}B", va="center", fontsize=9, color=TEXT)
    ax.set_xlim(0, max(vals) * 1.18)
    _finish(fig, ax, "Ten drugs drove 2023-2024 Part D cost growth",
            f"Largest increases in national drug cost. Net change across all drugs: +${float(total_change) / 1e9:.1f}B",
            "top_drug_cost_increases.png")


def chart_glp1(con) -> None:
    rows = con.execute(
        f"""
        select brand_name, coalesce(total_drug_cost_2023, 0), coalesce(total_drug_cost_2024, 0)
        from marts.mart_drug_national_yoy
        where regexp_matches(lower(generic_name), '{GLP1_PATTERN}')
          and coalesce(total_drug_cost_2024, 0) >= 1e8
        order by total_drug_cost_2024 desc
        """
    ).fetchall()[::-1]
    names = [r[0] for r in rows]
    y = range(len(rows))
    h = 0.38
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.barh([i + h / 2 + 0.02 for i in y], [float(r[1]) for r in rows], height=h, color=BLUE, label="2023")
    ax.barh([i - h / 2 - 0.02 for i in y], [float(r[2]) for r in rows], height=h, color=ORANGE, label="2024")
    ax.set_yticks(list(y), names)
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(billions)
    for i, r in enumerate(rows):
        ax.text(float(r[2]), i - h / 2 - 0.02, f"  ${float(r[2]) / 1e9:.1f}B", va="center", fontsize=8.5, color=TEXT)
    ax.set_xlim(0, max(float(r[2]) for r in rows) * 1.15)
    ax.legend(frameon=False, loc="lower right")
    tot = con.execute(
        f"""
        select sum(total_drug_cost_2023), sum(total_drug_cost_2024) from marts.mart_drug_national_yoy
        where regexp_matches(lower(generic_name), '{GLP1_PATTERN}')
        """
    ).fetchall()[0]
    _finish(fig, ax, "GLP-1 products: national drug cost by product",
            f"All GLP-1 products: ${float(tot[0]) / 1e9:.1f}B (2023) to ${float(tot[1]) / 1e9:.1f}B (2024). "
            "Shown: products over $0.1B in 2024",
            "glp1_cost_by_product.png")


def chart_state_growth(con) -> None:
    rows = con.execute(
        """
        select state_abbr, total_drug_cost_yoy_pct
        from marts.mart_state_year_summary
        where data_year = 2024 and geo_type = 'state_or_dc'
        order by total_drug_cost_yoy_pct desc
        """
    ).fetchall()
    national = con.execute(
        """
        select sum(total_drug_cost) filter (where data_year = 2024) / sum(total_drug_cost) filter (where data_year = 2023) - 1
        from marts.fct_prescribing_national
        """
    ).fetchall()[0][0]
    abbrs = [r[0] for r in rows]
    vals = [r[1] for r in rows]
    fig, ax = plt.subplots(figsize=(11, 4.4))
    ax.bar(abbrs, vals, color=BLUE, width=0.7)
    ax.axhline(float(national), color=TEXT_2, linewidth=1, linestyle="--")
    ax.text(len(abbrs) - 0.5, float(national), f"National +{float(national):.1%}", ha="right", va="bottom",
            fontsize=9, color=TEXT_2)
    ax.axhline(0, color=TEXT_2, linewidth=0.8)
    ax.yaxis.set_major_locator(MultipleLocator(0.02))
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.grid(axis="x", visible=False)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.set_xlim(-0.6, len(abbrs) - 0.4)
    _finish(fig, ax, "Drug cost growth by state, 2023 to 2024",
            "Change in total Part D drug cost for prescribers in each state (50 states + DC)",
            "state_cost_growth.png")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as con:
        chart_top_drug_increases(con)
        chart_glp1(con)
        chart_state_growth(con)


if __name__ == "__main__":
    main()
