"""Draw the README figures, each in a light and a dark version (GitHub picks one with <picture>).

    python docs/readme/make_readme_figures.py

Writes docs/readme/{overview,answer,numbers}-{light,dark}.png. Every number is copied from
docs/report/final_report.md, which is checked against Snowflake; change it there first.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = Path(__file__).resolve().parent

THEMES = {
    "light": dict(bg="#ffffff", ink="#191919", ink2="#5e5e5e", line="#8a8a8a", src="#f2f2f2",
                  stages=["#dbe9fb", "#b6d5f8", "#84b9f3", "#338ced"], stage_ink=["#191919"] * 3 + ["#ffffff"],
                  out="#fdf0e6", out_edge="#e8a76f", hero="#1f6fd1"),
    "dark": dict(bg="#0d1117", ink="#e6edf3", ink2="#9aa4ae", line="#7d8590", src="#1c2128",
                 stages=["#16304f", "#1b4170", "#225694", "#2f74c9"], stage_ink=["#e6edf3"] * 4,
                 out="#2b1f14", out_edge="#b5703a", hero="#6cb0ff"),
}


def _canvas(w, h, t):
    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    fig.patch.set_facecolor(t["bg"])
    ax.set_facecolor(t["bg"])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def _box(ax, x, y, w, h, face, edge=None, r=0.12):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                linewidth=1.4 if edge else 0, edgecolor=edge or face, facecolor=face))


def _arrow(ax, x1, y1, x2, y2, t, lw=1.6):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=14,
                                 linewidth=lw, color=t["line"], shrinkA=0, shrinkB=0))


def _save(fig, name, mode):
    fig.savefig(HERE / f"{name}-{mode}.png", facecolor=fig.get_facecolor(), bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


# ------------------------------------------------------------------ 1. overview: sources -> stages -> answers

def overview(mode):
    t = THEMES[mode]
    W = 18
    fig, ax = _canvas(W, 5.6, t)
    top = 4.95  # top edge of the boxes

    ax.text(0.2, 5.3, "SOURCES", fontsize=10, color=t["ink2"], fontweight="bold")
    ax.text(3.6, 5.3, "PIPELINE  (one stage per team member)", fontsize=10, color=t["ink2"], fontweight="bold")
    ax.text(14.7, 5.3, "ANSWERS", fontsize=10, color=t["ink2"], fontweight="bold")

    sources = [
        ("DOL LCA disclosures", "1.15M rows, FY2025–26: who filed,\nfor what job, at what wage"),
        ("USCIS Employer Data Hub", "154K rows, FY2021–23:\napprovals and denials"),
        ("OFLC prevailing wages", "wage level I–IV for\nevery job and area"),
        ("Greenhouse + Lever boards", "55 employers, every 15 minutes:\n18,714 posting events"),
    ]
    sh, sg = 1.04, 0.15
    mids = []
    for i, (name, body) in enumerate(sources):
        y = top - sh - i * (sh + sg)
        _box(ax, 0.2, y, 2.95, sh, t["src"])
        ax.text(0.35, y + sh - 0.27, name, fontsize=10, fontweight="bold", color=t["ink"], va="center")
        ax.text(0.35, y + 0.36, body, fontsize=8.3, color=t["ink2"], va="center", linespacing=1.35)
        mids.append(y + sh / 2)
    ax.plot([3.3, 3.3], [mids[-1], mids[0]], color=t["line"], lw=1.4)
    for m in mids:
        ax.plot([3.15, 3.3], [m, m], color=t["line"], lw=1.4)
    bottom = top - 4 * sh - 3 * sg
    mid = (top + bottom) / 2
    _arrow(ax, 3.3, mid, 3.6, mid, t)

    stages = [
        ("1  Ingest + stream", "Xinyao Huang",
         "GCS: raw → bronze parquet\nPoller on a GCE VM\nSpark Structured Streaming\nturns polls into OPENED /\nCHANGED / CLOSED events",
         "bronze/ + posting events"),
        ("2  Clean + match", "Tingting Wang",
         "PySpark on Databricks:\nwages, wage levels, SOC\nEmployer crosswalk:\n200K raw names → 146K ids\nCloud SQL (MySQL), 8 tables",
         "silver/ + Cloud SQL"),
        ("3  Warehouse + DQ", "Junyisun Cai",
         "Snowflake star schema:\n3 facts, 5 dimensions\nServing views for the app\n109 checks after every build\nReconciled with DOL totals",
         "MART serving views"),
        ("4  Serve", "Hao Kang",
         "One read-only query layer\nStreamlit app, 4 pages\nMCP server, 5 tools\nfor Claude\nInsight charts",
         "app + MCP server"),
    ]
    x0, w, gap = 3.6, 2.5, 0.25
    for i, (title, who, body, hand) in enumerate(stages):
        x = x0 + i * (w + gap)
        _box(ax, x, bottom, w, top - bottom, t["stages"][i])
        ink = t["stage_ink"][i]
        ax.text(x + 0.15, top - 0.3, title, fontsize=10.5, fontweight="bold", color=ink, va="center")
        ax.text(x + 0.15, top - 0.62, who, fontsize=8.5, color=ink, alpha=0.8, va="center", style="italic")
        ax.text(x + 0.15, top - 0.95, body, fontsize=8.5, color=ink, va="top", linespacing=1.55)
        ax.plot([x + 0.15, x + w - 0.15], [bottom + 0.62, bottom + 0.62], color=ink, alpha=0.3, lw=1)
        ax.text(x + 0.15, bottom + 0.32, "→ " + hand, fontsize=8.5, color=ink, va="center", fontweight="bold")
        if i < 3:
            _arrow(ax, x + w, mid, x + w + gap, mid, t)
    xe = x0 + 4 * w + 3 * gap
    _arrow(ax, xe, mid, 14.7, mid, t)

    oh = (top - bottom - 0.2) / 2
    outs = [
        ("Streamlit app", "Employer profile\nOpen roles with sponsorship history\nWho sponsors this role\nData quality"),
        ("Claude, through MCP", "\u201cIs Stripe a good bet for H-1B\nas a backend engineer?\u201d\nanswered from the warehouse,\nwith fiscal years on every number"),
    ]
    for i, (name, body) in enumerate(outs):
        y = top - oh - i * (oh + 0.2)
        _box(ax, 14.7, y, W - 0.2 - 14.7, oh, t["out"], edge=t["out_edge"])
        ax.text(14.87, y + oh - 0.3, name, fontsize=10.5, fontweight="bold", color=t["ink"], va="center")
        ax.text(14.87, y + oh - 0.6, body, fontsize=8.5, color=t["ink2"], va="top", linespacing=1.45)

    _save(fig, "overview", mode)


# ------------------------------------------------------------------ 2. how Claude answers one question

def answer(mode):
    t = THEMES[mode]
    W = 18
    fig, ax = _canvas(W, 3.7, t)
    top, bottom = 3.0, 0.2

    _box(ax, 0.2, bottom + 0.35, 2.9, top - bottom - 0.7, t["out"], edge=t["out_edge"])
    ax.text(0.37, top - 0.62, "A job seeker asks", fontsize=9, color=t["ink2"], fontweight="bold", va="center")
    ax.text(0.37, top - 0.95, "\u201cIs Stripe a good bet for\nH-1B sponsorship for a\nbackend engineer?\u201d",
            fontsize=10.5, color=t["ink"], va="top", linespacing=1.4, style="italic")

    calls = [
        ("find_employer", 'name="Stripe"', "Stripe's employer_id\n569 certified H-1B LCAs\n(FY2025–26)"),
        ("employer_profile", "employer_id", "LCAs: 271 (FY25) → 298 (FY26)\n40% at wage Level IV\n2.86 lottery entries per LCA\n96/96 first petitions approved\n(USCIS, FY2021–23)"),
        ("list_open_roles", 'keyword="backend"', "4 open US backend roles\nall STRONG: 349 Software\nDeveloper LCAs behind them"),
    ]
    x0, w, gap = 3.6, 3.3, 0.35
    ax.text(x0, top + 0.35, "Claude calls three read-only tools; each runs one parameterized query on the Snowflake serving views",
            fontsize=9.5, color=t["ink2"], fontweight="bold", va="center")
    mid = (top + bottom) / 2
    _arrow(ax, 3.1, mid, x0, mid, t)
    for i, (tool, args, result) in enumerate(calls):
        x = x0 + i * (w + gap)
        ink = t["stage_ink"][i]
        _box(ax, x, bottom, w, top - bottom, t["stages"][i])
        ax.text(x + 0.15, top - 0.28, tool, fontsize=10.5, fontweight="bold", color=ink, family="monospace", va="center")
        ax.text(x + 0.15, top - 0.58, args, fontsize=8.3, color=ink, alpha=0.8, family="monospace", va="center")
        ax.plot([x + 0.15, x + w - 0.15], [top - 0.8, top - 0.8], color=ink, alpha=0.25, lw=1)
        ax.text(x + 0.15, top - 0.95, result, fontsize=8.8, color=ink, va="top", linespacing=1.5)
        _arrow(ax, x + w, mid, x + w + gap, mid, t)

    xa = x0 + 3 * (w + gap)
    _box(ax, xa, bottom, W - 0.2 - xa, top - bottom, t["src"])
    ax.text(xa + 0.15, top - 0.28, "Answer", fontsize=10.5, fontweight="bold", color=t["ink"], va="center")
    ax.text(xa + 0.15, top - 0.6, "Yes: a steady, growing sponsor\nthat leans senior. Every number\ncomes from a tool result and\nnames its fiscal years. An LCA\nis a filing, not a hire.",
            fontsize=8.8, color=t["ink"], va="top", linespacing=1.5)
    _save(fig, "answer", mode)


# ------------------------------------------------------------------ 3. the numbers strip

def numbers(mode):
    t = THEMES[mode]
    fig, ax = _canvas(16, 2.1, t)
    stats = [
        ("1.14M", "LCA cases, FY2025–26"),
        ("146K", "employers, one id each\n(from 200K raw names)"),
        ("12,601", "open postings\n8,214 in the US"),
        ("99% / 39%", "of US postings at H-1B filers /\nwith a strong record for that job"),
        ("105 / 109", "data checks pass\n(4 warn, 0 fail)"),
    ]
    w = 16 / len(stats)
    for i, (big, small) in enumerate(stats):
        cx = w * i + w / 2
        ax.text(cx, 1.45, big, ha="center", va="center", fontsize=24, fontweight="bold", color=t["hero"])
        ax.text(cx, 0.62, small, ha="center", va="center", fontsize=9.5, color=t["ink2"], linespacing=1.4)
        if i:
            ax.plot([w * i, w * i], [0.25, 1.85], color=t["line"], alpha=0.35, lw=1)
    _save(fig, "numbers", mode)


if __name__ == "__main__":
    for m in THEMES:
        overview(m)
        answer(m)
        numbers(m)
    print("Wrote", ", ".join(sorted(p.name for p in HERE.glob("*.png"))))
