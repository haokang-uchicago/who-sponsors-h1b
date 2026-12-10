"""
Draw the Cloud SQL schema (sql/cloudsql/01_schema.sql) as an ER diagram: batch/figures/cloudsql_er.png.

    python -m batch.er_diagram

Row counts are from the team instance on 2026-12-09 (batch load 2026-12-08, job_posting sync 2026-12-09).
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

FIG = os.path.join(os.path.dirname(__file__), "figures")
DIM, FACT, LIVE = "#DCE9F5", "#FDEBD3", "#E3F1DF"

# name: (x center, y top, color, rows, PK columns, FK lines, other columns)
TABLES = {
    "occupation":      (2.4, 9.0, DIM, "915", ["soc_code"], [], ["soc_title"]),
    "employer":        (7.0, 9.0, DIM, "146,041", ["employer_id"], [], ["name", "naics_code", "hq_state", "id_source"]),
    "job_board":       (11.6, 9.0, DIM, "55", ["platform", "slug"], ["employer_id → employer"], []),
    "prevailing_wage": (1.2, 4.6, FACT, "449,440", ["area_code", "soc_code", "wage_year"], ["soc_code → occupation"],
                        ["level1..4_annual"]),
    "lca_filing":      (4.1, 4.6, FACT, "1,137,178", ["case_number"], ["employer_id → employer", "soc_code → occupation"],
                        ["fiscal_year, case_status", "worksite_*", "offered_wage_annual", "pw_wage_level"]),
    "employer_alias":  (7.0, 4.6, FACT, "182,061", ["source_system", "name_normalized"], ["employer_id → employer"],
                        ["example_raw_name", "tax_id_last4"]),
    "uscis_outcome":   (9.9, 4.6, FACT, "128,850", ["employer_id", "fiscal_year", "state"], ["employer_id → employer"],
                        ["initial_approvals", "initial_denials"]),
    "job_posting":     (12.8, 4.6, LIVE, "12,601", ["source", "slug", "job_id"],
                        ["(source, slug) → job_board", "employer_id → employer"], ["title, location_raw", "salary_min/max"]),
}
EDGES = [("prevailing_wage", "occupation"), ("lca_filing", "occupation"), ("lca_filing", "employer"),
         ("employer_alias", "employer"), ("uscis_outcome", "employer"), ("job_board", "employer"),
         ("job_posting", "job_board"), ("job_posting", "employer")]
W, LINE = 2.7, 0.33


def main():
    fig, ax = plt.subplots(figsize=(14, 7.5))
    ax.set_xlim(-0.3, 14.3); ax.set_ylim(0, 10.2); ax.axis("off")
    box = {}
    for name, (x, top, color, rows, pk, fk, other) in TABLES.items():
        lines = [(f"PK  {c}", "bold") for c in pk] + [(f"FK  {c}", "normal") for c in fk] + [(f"    {c}", "normal") for c in other]
        h = 0.8 + LINE * len(lines)
        ax.add_patch(FancyBboxPatch((x - W / 2, top - h), W, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    facecolor=color, edgecolor="#555", linewidth=1))
        ax.text(x, top - 0.3, name, ha="center", va="center", fontsize=11.5, fontweight="bold", family="monospace")
        ax.text(x, top - 0.62, f"{rows} rows", ha="center", va="center", fontsize=8.5, color="#555")
        ax.plot([x - W / 2, x + W / 2], [top - 0.8, top - 0.8], color="#999", linewidth=0.8)
        for i, (t, w) in enumerate(lines):
            ax.text(x - W / 2 + 0.1, top - 0.8 - LINE * (i + 0.6), t, va="center", fontsize=8, fontweight=w,
                    family="monospace")
        box[name] = (x, top, h)
    for child, parent in EDGES:
        cx, ct, _ = box[child]
        px, pt, ph = box[parent]
        if pt == ct:   # same row: side to side
            start, end = (cx - W / 2, ct - 0.5), (px + W / 2, pt - 0.5)
        else:
            start, end = (cx, ct), (px + (cx - px) * 0.25, pt - ph)
        ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=12, color="#666", linewidth=1.1))
    for i, (c, t) in enumerate([(DIM, "dimension (upserted, pruned)"), (FACT, "batch fact (replaced each load)"),
                                (LIVE, "live (written by the posting sync)")]):
        ax.add_patch(FancyBboxPatch((0.0 + i * 4.3, 0.25), 0.35, 0.3, boxstyle="round,pad=0.01", facecolor=c, edgecolor="#555"))
        ax.text(0.45 + i * 4.3, 0.4, t, va="center", fontsize=9)
    ax.text(14.2, 0.4, "arrow: foreign key, child → parent", ha="right", va="center", fontsize=9, color="#555")
    ax.set_title("Cloud SQL operational store (MySQL 8.0, 3NF): 8 tables, keyed on employer_id and soc_code",
                 fontsize=12.5, loc="left")
    os.makedirs(FIG, exist_ok=True)
    fig.tight_layout()
    fig.savefig(f"{FIG}/cloudsql_er.png", dpi=150)


if __name__ == "__main__":
    main()
