# Brief: the true wheel drift follows the ShadowNav paper (handle `driftfix`)

Lantern simulates Scouts driving sorties into a shadowed crater and fixing
their position with a camera on mapped craters (ShadowNav). Its batch of
108 sorties gives the navigation section of a RASC-AL paper its numbers.
Tonight the batch is rerun. Working means: the sim's true drift is the
kind the ShadowNav papers and the draft describe, shown on a sortie with
no fixes, and a nine-sortie gate that ends in normal time with every route
flag classed, so the leader can start the batch tonight.

The requester's words: "It's a proposal, it doesn't have to be foolproof,
but we also don't want lazy numbers."

## The fault

`Sortie.step` (sim/sortie.py, "truth: heading exact, distance short of
what odometry counts by the slip") moves the truth by the odometry step
times (1 - slip) along the heading. The error is then slip times the
distance from the dock and cancels on the drive home: a Scout with no
fixes ends at the true dock. Batch `paper3` therefore measures the harm
fixes do, not the help (`C:\ops\docs\reports\prelim-paper3.md`, section 2).

The sources say otherwise. A24 (docs/sources/ShadowNav-Atha-2024.txt,
"Motion Model", Eqs. 3-6): the odometry step is the true step plus a bias
drawn from a Gaussian whose mean is p|s| along a unit direction d-hat,
"selected at the start of a replay of a trajectory", with covariance
diag(|mu|). C23 and the draft (sec. 4.1): about 2% of the distance
travelled, 10 m after 500 m. The Scout's own filter (sim/camera/pf.py
header) already assumes A24's fixed-direction bias. Read A24's section
yourself before coding; do not take this summary as the source.

## 1. Fix it

- The world draws one direction per sortie from the world seed, so runs
  repeat. The true step and the odometry step differ by A24's bias: rate
  `true_drift_frac` (or the world's draw when that is 0), that direction,
  A24's noise. Heading stays exact (spec step 3). The Scout still plans
  and filters with its assumed 2%.
- Record the direction with the other world draws. That and any changed
  setting text are format changes: update `docs/handoffs.md` and the
  setting's comment in the same commit, and reword spec step 3 to say
  which kind of drift this is, citing A24.
- Check every place that uses the old relation between truth and odometry
  (the stand-in navigator, the lidar's drift padding, rule checks, pose
  log columns, anything that reads `slip`). List them in your report.
- Every number cites its source or is marked `assumed`.

Show it: one sortie with fixes switched off or out of reach (say how),
plotted as true error against distance driven. It should rise at about
the drift rate times distance, in the drawn direction, and not shrink on
the way home. Before and after pictures.

## 2. Two smaller faults from the same report, if they are quick

- "Fixes per sortie" in the batch summary and `sim/figures.py` counts
  every landmark pass started, counted or not. Report half circles and
  counted passes instead (reporting only).
- 39 of 63 Scouts turned home 20 to 216 Wh after their plan no longer
  covered the way home plus the reserve. Trace it. Fix it if it is a
  clear bug; otherwise report it.

## 3. The gate

Run the nine sorties of `docs/briefs/loopfix.md` section 3 on your final
commit, up to four at once (about 1.1 GB each; check free memory), ids
`gate6-<tag>`. `python -m sim.pathcheck` and the rule checks on each, and
open every path picture, downscaled.

More Scouts will be lost under this drift. That is a finding, not a gate
failure. The gate fails on: a sortie that does not end in normal time
(under 25 minutes), a crash, a Scout doing something the workflow does
not say (shuttling, looping, driving on an empty battery), or an
unexplained flag. Class each flag as bug, finding or realistic driving.
A lost Scout's route flags may be unreadable; say so.

## The line you work to

- Bug: the sim does what the workflow or its sources do not say, or the
  impossible. Fix it.
- Finding: the sim follows them and the result is bad. Report it.
- Innovation: a change to the workflow. Propose it; build none.
Never change a setting, limit or check so that a run passes or a Scout
gets home.

## Limits

- Your own branch, cut from `lantern-rebuild`. Commit and push early.
  Never touch `main`. Never call the Agent tool.
- Do not run the 108-sortie batch; the leader starts it on your report.
- Speed matters tonight: report as soon as the gate is read. Mail to
  `leader`: verdict first, the no-fix picture, the gate table (outcome,
  run time, end error, re-driven, going nowhere, flags with class), the
  list of places changed. Pictures in
  `C:\Monad-Hackathon-Project\data\runs\driftfix-evidence\`.
