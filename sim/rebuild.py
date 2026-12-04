"""Rebuild a batch's outputs from saved records, pooling one or more batch folders.

    python -m sim.rebuild --out data/campaigns/<new_id> [--by-world] <batch folder> [<batch folder> ...]

Drives no sortie. Each run folder's record.json gives its Settings, its
'fixed' spacing (record fix_spacing) and its check events; its row.json
gives the summary row, by-sortie rows and drills the run wrote. The new
folder gets summary.csv (the row with every setting the run held off its
default, sim/campaign.py summary_settings, and h_check_with_drive),
by_sortie.csv, drills.csv, Figures 1a and 1b (sim/figures.py; --by-world
draws each run at its world's density), report.md and rebuild.json. The
source folders are only read; --out may not be one of them or inside one.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import fields
from pathlib import Path

from sim import campaign as C
from sim.batch import hand_checks, stop_budget_assumptions, write_csv
from sim.settings import Settings


def _tuples(v):
    return tuple(_tuples(x) for x in v) if isinstance(v, list) else v


def record_settings(saved: dict) -> tuple[Settings, list, list]:
    """Settings from a record's 'settings', with the fields this code does not
    know and the fields the record lacks (left at their default)."""
    names = {f.name for f in fields(Settings)}
    unknown = sorted(k for k in saved if k not in names)
    missing = sorted(names - set(saved))
    return Settings(**{k: _tuples(v) for k, v in saved.items() if k in names}), unknown, missing


def read_run(folder: Path) -> dict:
    rec = json.loads((folder / "record.json").read_text(encoding="utf-8"))
    row = json.loads((folder / "row.json").read_text(encoding="utf-8"))
    s, unknown, missing = record_settings(rec["settings"])
    spacing = (rec.get("fix_spacing") or {}).get("spacing_m")
    summary = {"run_id": row["summary"]["run_id"], "seed": row["summary"]["seed"],
               **C.summary_settings(s, spacing_m=spacing)}
    summary.update(row["summary"])   # its world draws (crater_n_ge10_per_km2) replace the settings', as in summary()
    if s.nav == "camera":
        summary["h_check_with_drive"] = C.check_with_drive_h(rec["events"])
    return {"settings": s, "summary": summary, "by_sortie": row["by_sortie"], "drills": row["drills"],
            "unknown": unknown, "missing": missing}


def main():
    ap = argparse.ArgumentParser(description="Rebuild outputs from saved records (no sortie driven).")
    ap.add_argument("sources", nargs="+", help="batch folders to read")
    ap.add_argument("--out", required=True, help="new folder for the rebuilt outputs")
    ap.add_argument("--by-world", action="store_true", help="Figure 1a: each run a point at its world's density")
    a = ap.parse_args()
    src = [Path(p).resolve() for p in a.sources]
    out = Path(a.out).resolve()
    for p in src:
        if out == p or p in out.parents:
            raise SystemExit(f"--out {out} is a source folder or inside one ({p})")
    if out.exists() and ((out / "record.json").exists() or any(out.glob("*/record.json"))):
        raise SystemExit(f"--out {out} holds run records; give a new folder")
    runs = []
    for p in src:
        folders = sorted(d for d in p.iterdir() if (d / "record.json").exists() and (d / "row.json").exists())
        if not folders:
            raise SystemExit(f"no run with record.json and row.json in {p}")
        runs += [dict(read_run(d), source=p.name) for d in folders]
    ids = [r["summary"]["run_id"] for r in runs]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"run ids in more than one source: {dup}")
    out.mkdir(parents=True, exist_ok=True)
    runs.sort(key=lambda r: r["summary"]["run_id"])
    write_csv(out / "summary.csv", C.summary_table([r["summary"] for r in runs]))
    write_csv(out / "by_sortie.csv", sorted((b for r in runs for b in r["by_sortie"]),
                                            key=lambda b: (b["run_id"], b["sortie_n"])))
    write_csv(out / "drills.csv", sorted((d for r in runs for d in r["drills"]),
                                         key=lambda d: (d["run_id"], d["sortie_id"])))
    from sim import figures
    figs = figures.make(out, by_world=a.by_world)
    designs = list({r["settings"].key(): r["settings"] for r in runs}.values())
    hc_text, _ = hand_checks(designs[0], 0, None, None, one_scout_run=False, designs=designs)
    hc_text = hc_text.replace("Skipped (--no-hand-run).", "Skipped: a rebuild drives no sortie.")
    unknown = sorted({k for r in runs for k in r["unknown"]})
    missing = sorted({k for r in runs for k in r["missing"]})
    lines = [f"# Rebuilt outputs: {out.name}", "",
             "Rebuilt from saved records by `python -m sim.rebuild`; no sortie was driven. Sources: "
             + ", ".join(f"`{p.name}`" for p in src) + ".", "",
             "| run | source | site | seed | fixed_row | fix spacing (m) |", "|---|---|---|---|---|---|"]
    lines += [f"| {r['summary']['run_id']} | {r['source']} | {r['summary']['site']} | {r['summary']['seed']} | "
              f"{r['summary']['fixed_row']} | {r['summary']['fix_spacing_m'] or ''} |" for r in runs]
    lines += ["", "Record settings this code does not know: " + (", ".join(unknown) or "none") + ".",
              "Settings fields the records lack (newer than the code that ran them), at today's default here: " + (", ".join(missing) or "none") + ".",
              "", hc_text, "", stop_budget_assumptions(designs[0], designs), "", "## Figures", ""]
    lines += [f"- `{f.name}`" for f in figs]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "rebuild.json").write_text(json.dumps({"sources": [str(p) for p in src], "runs": ids,
                                                  "by_world": a.by_world}, indent=1), encoding="utf-8")
    print(f"{len(runs)} runs from {len(src)} folders -> {out}")


if __name__ == "__main__":
    main()
