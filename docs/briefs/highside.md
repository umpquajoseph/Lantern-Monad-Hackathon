# Brief: high-side fixes, the slow sortie, and the nine-sortie gate (handle `highside`)

Lantern simulates Scouts driving sorties into a shadowed crater and fixing
their position with a camera on mapped craters. Tonight a 108-sortie batch
produces the navigation paper's numbers. Working means: the two approved
landmark rules are in, nine gate sorties run to the end in normal time,
and their routes are either clean or explained, so the batch can start.

You continue the work of worker `routeaudit`. Read its report
`C:\ops\docs\reports\routeaudit-paper2.md` and its mail in
`C:\ops\mailboxes\leader\archive\` (files of 18 Dec from `routeaudit`).
Your branch is cut from its branch, which holds three commits:
db338b3 and f2ccfb3 (two fixes for route planning) and 948a5ef (a Scout
picks only landmarks whose fix circle is clear on the map).

## The line you work to

The requester's words: "theres a line between bug fixing and innovating
and forcing runs. i feel like workers are doing the worst, which is not
bug fixing or innovating but forcing runs".

- **Bug**: the sim does something the workflow in `docs/spec.md` does not
  say, or something physically impossible. Fix it.
- **Finding**: the sim follows the workflow and the result is bad. Report
  it. Change nothing.
- **Innovation**: a change to the workflow itself. Only the requester
  approves one. Two are approved, below. Propose others in your report;
  do not build them.

Never change a setting, a limit or a check so that a run passes.

## 1. Approved rule: half circles on the high side

A landmark uphill of the Scout cannot be seen from the 1.6 m mast, so its
fix corrects nothing (see the `routeaudit` question mail of 11:40 and the
frames in `data\runs\loopfix-evidence\lost\`). The Scout carries the
orbital map and its elevations. Rule: the Scout drives its half circle on
the side of the landmark from which the map shows the crater floor is in
view from the mast, the high side. If no side gives a view, the crater is
not a landmark. Use only what the Scout's map holds, at the map's own
resolution, never the true ground. Reword spec step 4 in the same commit.
Keep the clear-circle rule (948a5ef); the two must work together.

Report, for each density, how many landmarks each rule removes and how
many are left. That table is a result for the paper.

Show it works: rerun seed 2, 106 craters/km2, 2% drift, 108 m spacing
(lost before, 67 m off) and open the first fix's camera frame before and
after.

## 2. The slow sortie

Gate sortie seed 3, 1,540 craters/km2, 4% drift, 80 m spacing ran over
50 minutes on commit 948a5ef and was cut off by a power-off; the other
dense sorties took 7 to 19 minutes. Find out why before anything else
runs for long. A sortie that cannot end is a bug. A Scout that is lost
and wandering until its battery turns it home may be a finding. Say which,
with evidence.

## 3. The gate

Run the nine sorties of `docs/briefs/loopfix.md` section 3 on your final
commit, up to four at once (check free memory first; about 1.1 GB each),
ids `gate3-<tag>`. Run `python -m sim.pathcheck` and the rule checks on
each and open every path picture, downscaled.

The gate judges routes. For each flag say which of the three it is: bug
(fix it and rerun), finding (leave it, explain it with a picture), or
realistic driving. A lost Scout is not a gate failure. Do not aim for
zero flags; aim for no unexplained flag and no bug.

## Limits

- Commit and push early on your own branch. Never touch `main`.
- Every new number cites a source or is a named setting marked `assumed`.
- Do not run the 108-sortie batch.
- Never call the Agent tool.
- Report by mail to `leader`: the landmark table, the slow sortie's cause,
  the gate table (outcome, run time, re-driven share, longest stay,
  going-nowhere share, each flag with its class, picture path). Save
  pictures in `C:\Monad-Hackathon-Project\data\runs\highside-evidence\`.
