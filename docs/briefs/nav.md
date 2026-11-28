# Brief: nav (the position bound, fix spacing and the ice reading)

For the worker with handle `audit`, continuing on branch `lantern-audit` in
`C:\Monad-Hackathon-Project\.claude\worktrees\audit`. This follows your
`docs/audit.md`. The leader has ruled on your nine decisions; the rulings
below are settled from the area 3 draft and the sources, so do not reopen
them. You now change code.

## Rulings

- **Decision 1, fix spacing.** The draft's sec. 4.2 gives the rule:
  e(d) = efix + 0.02 d against the drill-site limit. The spec says nothing
  is drawn from a table of published errors. So the spacing is computed by
  that rule from the Scouts' own 95th-percentile error just after a fix.
  The 79 m from ShadowNav's worst traverse and ShadowNav 2024's 250 to
  300 m become labelled cases.
- **Decision 2, the position bound.** The draft already says the filter's
  own uncertainty is too small (sec. 4.2) and that each reading is stored
  with a 95th-percentile position bound (sec. 4.4). So readings, finds and
  the second Scout's search radius use the draft's bound e(d), not the
  filter's spread. The filter's spread stays in the record as its own
  field. How often each bound holds is a finding for the paper.
- **Decision 5, the ice reading.** A reading averages over a 5 m footprint
  (VIPER payload requirement L2-SPL-5: horizontal resolution no greater
  than 5 m). The 6 m confirm limit and the search grid stay `assumed` and
  get labelled cases (6 m, 10 m, none).
- **Decisions 6 to 9.** Label as assumed: the deposit shape, the crater
  size range, every lidar number, the dock registration bound, the site
  screening thresholds. Fix the six wrong comments you found. Add labelled
  cases in the settings for deposits tens of metres across and for craters
  down to 2.3 m and up to 50 m. Do not run them.
- **Decisions 3 and 4** and the power split belong to the `drive` worker.

## Tasks, in order

1. **Find the cause of the too-small bound before changing the filter.**
   Read `sim/nav.py`. Each particle carries a scale error and the scale
   walk is 0, so check whether resampling collapses the scale errors, and
   whether the spread depends on the 2 m step length. A filter-only numeric
   check that renders nothing is allowed. Report the cause as verified or
   not. Change the filter only if the cause is a fault against ShadowNav's
   own equations (cite them); an overconfident but faithful filter stays.
2. **The stored bound** (ruling on decision 2). A record format change means
   `docs/handoffs.md` in the same commit and an `fyi` mail to `leader`.
3. **The 5 m footprint** (ruling on decision 5).
4. **Fix spacing from the Scouts' own fixes** (ruling on decision 1). Write
   the code and the calibration command. The calibration needs the sim slot.
5. **Labels, comments and labelled cases** (decisions 6 to 9).

## The sim slot

Only one sim runs on this machine and `drive` holds the slot. Do not run
`live_runs`, `calibrate`, `build_assets` or a render until a mail from
`leader` says the slot is yours. When tasks 1 to 5 are coded, mail `leader`
a `question` asking for the slot, with the exact commands you will run.

## Limits

- Do not edit `sim/rover.py`, or the turning, photo-stop and return-route
  code in `sim/campaign_camera.py`. Those are `drive`'s. Keep your edits in
  `sim/campaign_camera.py` small and local so the branches merge.
- Every number gets its source or `assumed`, in `sim/settings.py`.
- No change whose purpose is a better outcome. No new tests or harnesses.
- Commit and push `lantern-audit` early. Never merge. Never call `Agent`.

## Done when

A report mail gives: the verified cause of the too-small bound; the share of
steps on which the true error lies inside the stored bound, before and after,
from a run you looked at; and the before and after of one ice reading across
a deposit edge.
