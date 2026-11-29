"""The Scouts' own error just after a fix, per site and fix spacing policy.

Reads the check events of camera runs (data/campaigns/<batch>/<run>/record.json)
and prints the 95th percentile of true_err_m over the fixes that updated the
filter (fixed true), per site and the run's fixed_row (record fix_spacing),
for the draft 4.2 rule e(d) = e_fix + drift_frac * d, then a table of every check by outcome (fixed, not fixed, false match, good).
Only checks of the given modes count (default: preplanned, the default
cam_fix_mode). Reads records only; runs nothing.

    python -m sim.fix_e95 data/campaigns/<batch> [more batch folders] [--mode preplanned]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def checks(batches, modes):
    """Every check event of the given modes with a true error, per run."""
    out = {}
    for b in batches:
        for rec in sorted(Path(b).glob("*/record.json")):
            r = json.loads(rec.read_text(encoding="utf-8"))
            ev = r.get("events") or [e for so in r.get("sorties", []) for e in so.get("events", [])]
            row = (r.get("fix_spacing") or {}).get("fixed_row", "-")
            out[f"{r.get('terrain', {}).get('site')} {row} {Path(b).name}/{rec.parent.name}"] = [
                e for e in ev if e.get("type") == "check" and e.get("mode") in modes
                and e.get("true_err_m") is not None]
    return out


def fix_errors(batches, modes):
    """true_err_m of every fixed check of the given modes, per run."""
    return {k: [e["true_err_m"] for e in cs if e.get("fixed")] for k, cs in checks(batches, modes).items()}


# Rows of the printed table: every check of the modes, split by outcome.
# A false match is fixed with more than half its rim points wrong (wrong_match);
# the Scout cannot tell it apart, so fix_e95_own_m counts it.
TABLE = (("fixed: an exposure saw a rim and updated the filter", lambda e: e.get("fixed")),
         ("not fixed: no rim seen on any exposure", lambda e: not e.get("fixed")),
         ("fixed, false match", lambda e: e.get("fixed") and e.get("wrong_match")),
         ("fixed, good match", lambda e: e.get("fixed") and not e.get("wrong_match")))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("batches", nargs="+")
    ap.add_argument("--mode", nargs="*", default=["preplanned"])
    a = ap.parse_args()
    per = fix_errors(a.batches, set(a.mode))
    allv = np.array([v for vs in per.values() for v in vs], float)
    for k, vs in per.items():
        if vs:
            print(f"{k}: {len(vs)} fixes, p50 {np.percentile(vs, 50):.2f} m, p95 {np.percentile(vs, 95):.2f} m")
    if not len(allv):
        print("no fixed checks found")
        return
    print(f"all: {len(allv)} fixes, p50 {np.percentile(allv, 50):.2f} m, "
          f"p95 {np.percentile(allv, 95):.2f} m (pooled over sites; not used)")
    site = {}
    for k, vs in per.items():
        site.setdefault(" ".join(k.split(" ")[:2]), []).extend(vs)
    print("per site and fixed_row (Settings.fix_e95_own_m takes a site's): " + repr(tuple(
        (k, round(float(np.percentile(v, 95)), 2)) for k, v in site.items() if v)))
    ev = [e for cs in checks(a.batches, set(a.mode)).values() for e in cs]
    print(f"\n| {', '.join(a.mode)} checks | count | median true error | 95th pct |\n|---|---|---|---|")
    for label, keep in TABLE:
        v = [e["true_err_m"] for e in ev if keep(e)]
        print(f"| {label} | {len(v)} | " + (f"{np.percentile(v, 50):.2f} m | {np.percentile(v, 95):.2f} m |"
                                           if v else "- | - |"))


if __name__ == "__main__":
    main()
