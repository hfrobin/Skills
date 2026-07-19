#!/usr/bin/env python3
"""Analyze school performance/perception/observation data for Cognia-style
self-assessment.

Reads one or more CSV exports, then for each category (e.g. subject/grade) and
subgroup (e.g. demographic) computes:
  - status      : latest-year value
  - improvement : first vs last delta + direction over years
  - growth      : per-year change (cohort-style trend)
  - gaps        : spread across subgroups in the latest common year, and whether
                  the gap is widening

It emits a Markdown brief the agent uses to write the narrative analyses
(evidence -> findings -> theories of action). This is deterministic and uses only
the Python standard library.

Example
-------
python analyze_school_data.py \
    --file ela.csv --file math.csv \
    --year-col Year --group-col Subgroup --value-col Proficiency \
    --category-col Subject --out brief.md
"""
import argparse
import csv
import os
import statistics
from collections import defaultdict

Record = dict  # keys: category, group, year(int), value(float), source


def read_csvs(paths, mapping):
    recs = []
    yc, gc, vc = mapping["year"], mapping["group"], mapping["value"]
    cc = mapping["category"]
    for p in paths:
        src = os.path.basename(p)
        with open(p, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    year = int(float(row[yc]))
                    val = float(row[vc])
                except (KeyError, ValueError, TypeError):
                    continue
                grp = (row[gc] if gc and row.get(gc) not in (None, "") else "All")
                cat = (row[cc] if cc and row.get(cc) not in (None, "") else "Overall")
                recs.append({"category": cat, "group": grp,
                             "year": year, "value": val, "source": src})
    return recs


def series_by(recs):
    """Return nested dict category -> group -> sorted list of (year, value)."""
    d = defaultdict(lambda: defaultdict(list))
    for r in recs:
        d[r["category"]][r["group"]].append((r["year"], r["value"]))
    for cat in d:
        for grp in d[cat]:
            d[cat][grp].sort(key=lambda x: x[0])
    return d


def trend_stats(points):
    """points: list of (year, value) sorted by year."""
    if not points:
        return None
    years = [y for y, _ in points]
    vals = [v for _, v in points]
    first, last = vals[0], vals[-1]
    delta = last - first
    if len(vals) >= 2:
        per_year = (last - first) / max(1, (years[-1] - years[0]))
    else:
        per_year = 0.0
    direction = "up" if delta > 0 else ("down" if delta < 0 else "flat")
    return {
        "first_year": years[0], "last_year": years[-1],
        "first": first, "last": last, "delta": delta,
        "per_year": per_year, "direction": direction,
        "n_years": len(years),
        "mean": statistics.mean(vals),
    }


def gap_analysis(cat_groups):
    """For the latest common year across groups, compute spread and trend."""
    # find latest year present in every group
    common = None
    for grp, pts in cat_groups.items():
        ys = {y for y, _ in pts}
        common = ys if common is None else (common & ys)
    if not common:
        return None
    latest = max(common)
    latest_vals = {}
    for grp, pts in cat_groups.items():
        for y, v in pts:
            if y == latest:
                latest_vals[grp] = v
    if len(latest_vals) < 2:
        return None
    spread = max(latest_vals.values()) - min(latest_vals.values())
    # gap trend: compare spread at earliest common year
    earliest = min(common)
    early_vals = {}
    for grp, pts in cat_groups.items():
        for y, v in pts:
            if y == earliest:
                early_vals[grp] = v
    early_spread = (max(early_vals.values()) - min(early_vals.values())
                    if len(early_vals) >= 2 else None)
    return {
        "latest_year": latest,
        "spread": spread,
        "widening": (early_spread is not None and spread > early_spread),
        "narrowing": (early_spread is not None and spread < early_spread),
        "latest_vals": latest_vals,
    }


def build_markdown(data, higher_better=True):
    lines = ["# School Data Analysis Brief", ""]
    declining, growing_gap = [], []
    for cat, groups in data.items():
        lines.append(f"## {cat}")
        lines.append("")
        lines.append("| Subgroup | Years | Status (latest) | Improvement (Δ first→last) | Per-yr trend | Direction |")
        lines.append("|---|---|---|---|---|---|")
        for grp, pts in groups.items():
            s = trend_stats(pts)
            if not s:
                continue
            lines.append(
                f"| {grp} | {s['first_year']}–{s['last_year']} "
                f"({s['n_years']}) | {s['last']:.1f} | {s['delta']:+.1f} "
                f"| {s['per_year']:+.2f}/yr | {s['direction']} |")
            if higher_better and s["direction"] == "down":
                declining.append((cat, grp, s))
            elif not higher_better and s["direction"] == "up":
                declining.append((cat, grp, s))
        lines.append("")
        g = gap_analysis(groups)
        if g:
            lines.append(f"- **Achievement gap (latest {g['latest_year']}):** "
                         f"spread = {g['spread']:.1f}; "
                         f"{'WIDENING' if g['widening'] else ('narrowing' if g['narrowing'] else 'stable')}.")
            if g["widening"]:
                growing_gap.append((cat, g))
            lines.append("")
    lines.append("## Drafted findings (refine with context)")
    lines.append("")
    lines.append("### Areas of Noteworthy Achievement")
    for cat, groups in data.items():
        for grp, pts in groups.items():
            s = trend_stats(pts)
            if s and ((higher_better and s["direction"] == "up") or
                      (not higher_better and s["direction"] == "down")):
                lines.append(f"- {cat} / {grp}: improved from "
                             f"{s['first']:.1f} ({s['first_year']}) to "
                             f"{s['last']:.1f} ({s['last_year']}) "
                             f"({s['delta']:+.1f}).")
    lines.append("")
    lines.append("### Areas in Need of Improvement")
    for cat, grp, s in declining:
        lines.append(f"- {cat} / {grp}: declined from {s['first']:.1f} "
                     f"({s['first_year']}) to {s['last']:.1f} "
                     f"({s['last_year']}) ({s['delta']:+.1f}).")
    for cat, g in growing_gap:
        lines.append(f"- {cat}: achievement gap widening (spread "
                     f"{g['spread']:.1f} in {g['latest_year']}).")
    lines.append("")
    lines.append("> Note: replace raw numbers with analyzed narrative. Apply "
                 "root-cause analysis (fishbone / five whys) before drafting "
                 "if/then/so-that theories of action.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", action="append", required=True,
                    help="CSV file (repeatable). Header row required.")
    ap.add_argument("--year-col", required=True)
    ap.add_argument("--group-col", required=True,
                    help="Subgroup column (e.g. demographic). Empty -> 'All'.")
    ap.add_argument("--value-col", required=True,
                    help="Numeric metric column (e.g. Proficiency).")
    ap.add_argument("--category-col", default=None,
                    help="Optional split column (e.g. Subject, Grade).")
    ap.add_argument("--lower-is-better", action="store_true",
                    help="Flip direction semantics (e.g. dropout rate).")
    ap.add_argument("--out", default="brief.md")
    args = ap.parse_args()

    mapping = {"year": args.year_col, "group": args.group_col,
               "value": args.value_col, "category": args.category_col}
    recs = read_csvs(args.file, mapping)
    if not recs:
        raise SystemExit("No valid rows parsed. Check column names/types.")
    data = series_by(recs)
    md = build_markdown(data, higher_better=not args.lower_is_better)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"Wrote {args.out} ({len(recs)} rows, "
          f"{sum(len(v) for v in data.values())} series).")


if __name__ == "__main__":
    main()
