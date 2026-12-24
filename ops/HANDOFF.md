# Where things stand

**The newest entry is "23 Dec, morning", below the 22 Dec entry. Read it first; where the two differ, it wins.**

**22 Dec, morning. Read this entry first; it supersedes the entries below where they differ.**

The paper's result exists. Three batches of the same 108 one-Scout
sorties (7 km sortie, 1.3 m map error from Robbins 2014, drift 1 to 4%,
106/336/1,540 craters per km2, fixes every 80/108/348 m, three crater
fields), Scouts home with the reserve:

| Drift | Published (`paper6-base`) | Every crater scored (`paper6-all`) | With wide look (`paper6-wide`) |
|---|---|---|---|
| 1% | 18 | 27 | 27 |
| 2% | 0 | 20 | 22 |
| 3% | 0 | 15 | 16 |
| 4% | 0 | 1 | 13 |
| All | 18 | 63 | 78 |

- **Why the published method fails (not a bug):** A24 tests fixed paths.
  A Scout aims its camera and places its half circle from its belief, so
  past 6 to 10 m off the landmark leaves the picture and it never
  recovers. An exact map does not rescue it (0 of 6).
- **Every crater scored** (`--set fix_scoring=all_craters`,
  `sim/camera/joint.py`): each rim piece against every mapped crater near
  it, map error carried per crater, 120 matchings kept open. Each crater
  field gives 21 of 36, so the fit on field 1 did not favour it. Counted
  three times independently (leader, `figures`, `allview`, `maperr`).
- **Wide look** (`--set fix_wide_deg=50`): one more frame to each side at
  every fix image. Solid only at 4% drift on 336 craters per km2 or more
  (12 gained, none lost). Turning the camera costs nothing in the sim;
  the paper must say a mast turns it. **Not yet in the draft; Joseph has
  been asked whether it goes in.**
- **Tried and dropped:** a recovery filter (`filter_recovery=relocate`,
  beat the published method, lost to every-crater scoring on sparse
  ground), `missing_rims=1`, planning for 4% drift, turning the camera to
  the crater it sees, remembering drift longer than 200 m.
- **Limits the paper states:** the filter's 95% bound is too tight once a
  Scout is lost; one PSR site with three crater fields, one sortie per
  cell, one drift direction per field; rim odds fitted on rendered
  craters; the dock is found within 20 m (assumed; counts barely move at
  10 or 30 m); no rocks; no drilling time; 21 sorties fail the late-fix
  rule in every batch, cause untraced beyond three examples.

Where things are:

- Code for the runs: branch `lantern-improved` (worktree
  `.claude/worktrees/improved`) = `lantern-rebuild` + all-crater scoring +
  `sim/batch.py --set` + figures. The wide look is on
  `claude/lantern-figures-3cee45` only. **Neither is merged into
  `lantern-rebuild` yet.** `main` is untouched.
- Draft: branch `maperr-draft` (e827bd8), built by
  `docs/paper/build_area3.py` with numbers from `docs/paper/results.py`;
  .docx at `.claude/worktrees/lantern-maperr-6c1f00/docs/paper/`. Joseph
  has it. Open in it: the "no earlier use with lamp-lit rims" claim (two
  quick searches), and the quoted A24 range "2.1 to 4.2 m" which the
  leader could not find in the source text.
- Figures: `docs/paper/figures/paper6-base-vs-paper6-all[-vs-paper6-wide]_*`
  on `lantern-improved`.
- Reports: `C:\ops\mailboxes\leader\archive\`, 21 Dec 15:30 to 22 Dec 09:24.
- Workers `figures`, `allview`, `maperr` are idle with nothing left.

Next: Joseph reads the draft; his answer on the wide look; then merge
`lantern-improved`, `maperr-draft` and the wide look into
`lantern-rebuild` and rebuild the draft there.

**Start here (written 20 Dec, evening).** The newest entries are not at the
top of this file. Search for "20 Dec, 09:25", "20 Dec, 01:35" and
"20 Dec, 00:20" and read those three, newest first. Everything above them
in the file, down to the first of them, is older history: `paper1`,
`paper2` and `paper3` are not for the paper.

**21 Dec, 03:40. Batch `paper5` finished: 108 of 108 ran, no failures.**
It ran on merge fcbf40a: the paper's 7 km sortie (turn home at 5.5 km
driven), the `edge` outcome, the all-round scan before giving up, fixes
counted only when an image was taken. Median sortie 7.0 km. Outcomes:
12 home, 90 lost, 4 stuck, 2 edge. Home with reserve by true drift: 12 of
27 at 1%, 0 of 27 at 2, 3 and 4%. At 1% by density: 0 of 9 at 106 per
km2, 6 of 9 at 336, 6 of 9 at 1,540. At 1% by spacing: 3, 5 and 4 of 9
at 80, 108 and 348 m. Not yet done on `paper5`: route check over all 108,
a look at the stuck and edge runs, figures. The requester has not yet
decided on the map error (2 m per axis, no source) or on which
improvements to test (recovery step, scoring every crater in view).

Three audits reported on the evening of 20 Dec. Reports in
`C:\ops\docs\reports\`: `sources-assumptions.md`, `batch4-paper4.md`,
`claims-paper4.md`. Nothing in the sim has been changed since. What they
agree on, with the leader's own recount where marked:

- No fault changes which `paper4` Scouts got home (6 of 27 at 1% drift,
  0 of 81 above).
- Bug: the true Scout drives off the edge of the simulated ground in 29
  of 108 runs (leader recounted: 29, each 309 m or more off its belief
  when it left). Nothing stops the true position leaving the terrain.
- Bug: 2 runs sealed in by held lidar hazards on open ground
  (`w3-c1540-d1-f80`, `w3-c1540-d2-f348`).
- Reporting faults: 21 runs recorded `lost` that gave up short of the
  believed dock; "fixes per sortie" counts 743 of 4,511 half circles that
  took no image; the batch's path picture shows only the true track.
- Sortie length: about 15 km in the sim; the team brief (p. 6) and the
  draft (4.1) mean about 7 km in 22 h. The sim has no time or distance
  bound, only the battery. Waiting for the requester's decision.
- Map error of 2 m per axis: still no source.
- Finding: past about 15 m of error the camera aims past its landmark and
  the filter still updates on those images (80% of the batch's fix
  images), so the 95% bound stays near 10 m while the error reaches
  hundreds of metres. No Scout recovers.
- Error first passes 20 m at a median 3.7, 1.6, 1.0 and 0.7 km at 1, 2, 3
  and 4% drift (leader recounted). Earliest in the batch: 400 m.
- Not usable from `paper4`: final and 95th-percentile error, error at
  finds, fixes per sortie, `stuck` as its own outcome.

A session that took over on the evening of 20 Dec was discarded whole at
the requester's direction: its commit fe22ef2 is reverted (dde343b) and
its mail removed. Do not build on it. Worker `claims` re-tested its bug
claims from the records; only what `claims-paper4.md` confirms stands.

**The paper batch is approved in outline and not started.** It is 108
one-Scout, one-sortie camera runs: fix spacing 80, 108 and 348 m; crater
density 106, 336 and 1,540 per km2; true wheel drift 1, 2, 3 and 4% (set,
not drawn: `Settings.true_drift_frac`, `sim/batch.py --drift`); world
seeds 1 to 3. Joseph has approved step 1 only (checking the landmark-pass
fixes on one sortie); ask before starting the batch.

    python -u -m sim.batch --name paper1 --nav camera --seeds 1 2 3 \
        --density 106 336 1540 --drift 1 2 3 4 --spacing 80 108 348 \
        --scouts 1 --sorties 1 --workers 2

The batch can be stopped and run again with the same command: finished
runs are skipped, the batch file is rewritten after every run, and a file
`data/runs/batches/paper1.stop` pauses it (all three tested on
`lead-resume-test`). Two camera sorties and a stand-in batch ran at once
without trouble, about 6.5 minutes a camera sortie.

Headline numbers wanted from it: whether the Scout gets home with the
reserve, the distance left for survey once fixes are counted, and position
error at finds. The 2024 ShadowNav paper already varied drift (1 to 3%,
sec. V-C), so drift is reported as confirming and extending it; crater
density, fix spacing and whole-sortie closed-loop driving are the new part.

**The three landmark-pass fixes (555efa6) are merged but showed no gain.**
Seed 2, ground c336, 108 m, camera, same command: without them
(`lead-check-before-s2-f108`) 42 of 167 passes counted, 57 half circles,
14.2 km; with them (`lead-check-after-s2-f108`) 34 of 149 counted, 59 half
circles, 13.2 km. Both get home and pass every rule. Most uncounted passes
are single images taken brushing a landmark's band, not planned passes;
the record does not say which passes were planned, so one pair of runs
cannot judge the fixes.

**Batch `paper1` started 16 Dec about midnight and is running.** Early 80 m
runs on the sparsest ground show position error of 19 to 35 m mid-sortie
(108 and 348 m: 6 to 9 m). Worker `fixbias` traced it (report in
`ops/mailboxes/leader/archive/20261217-003904_fixbias_report.md`, pictures
in `data/runs/fixbias-evidence/`; the leader checked the crater depths and
the rim pictures):

- Not a fault in the camera fix. Landmarks 690 and 549 are 0.30 and 0.40 m
  deep (deep ones are 1.1 to 1.3 m). From a 1.6 m mast their near rim hides
  nothing, so the detector marks the floor and far rim and each image pulls
  the belief away from the crater (C23 sec. 6B; A24 sec. V-B, V-C).
- A planning livelock makes it large. After a half circle the drive back to
  the route uses most of the 80 m, no landmark lies ahead, and the chooser
  takes the other landmark behind the Scout: nine fixes on two shallow
  craters, the same side each time, 1 m of error becoming 30 m.

Joseph decided both on 17 Dec. (1) Landmarks stay chosen by diameter only,
and the shallow-crater effect is reported as a finding (below). (2) The
livelock is a fault and is being fixed: the Scout takes its next landmark
ahead on its route, with spec step 4 changed to match (worker `routefix`,
brief `docs/briefs/routefix.md`, which also diagnoses the eight `stuck`
sorties, seven of them at 1,540 craters per km2). `paper1` finished (108
runs, 68 home with reserve, 26 lost, 8 stuck) but is not for the paper: it
carries the livelock. Rerun the batch under a new name once the leader has
checked the worker's before and after sorties.

**20 Dec, 09:25. Batch `paper4` finished: 108 of 108 ran, no failures.**
Outcomes: 7 home (6 with reserve), 91 lost, 10 stuck. Home with reserve
by true drift: 6 of 27 at 1%, 0 of 27 at 2, 3 and 4%. Median 95th
percentile position error: 67, 266, 409 and 558 m. No sparse-ground
(106 per km2) Scout got home. Spacing shows no effect (1, 2 and 3 of 36).
Not yet done on `paper4`: the route check over all 108, a look at the 10
stuck runs (the gate's two stuck Scouts were 136 and 550 m off their
belief), and figures.

**20 Dec, 01:35. Latest; read before the 00:20 entry below.**

Done overnight: the true drift follows A24 Eqs. 4-6 (merge 3901f30; a
2 km drive with no fixes now ends 29 m off and does not cancel). Batch
`paper4` is running on it (`data\runs\batches\paper4.json`; resume with
the `paper3` command and `--name paper4`). Nine gate sorties on that code
(`gate6-*`): routes clean, but 8 of 9 Scouts lost or stuck, three at 1%.

The filter is not at fault. `bench/camera/a24_replay.py` replays A24's
own tests with Lantern's filter, 30 replays each
(`bench/camera/out/a24_replay.log` on branch
`claude/lantern-driftfix-74b37f`, merged): 621 m traverse at 2%, final
error mean 3.7 m (A24 Table 2: 2.1 to 3.8); 4.5 km loop at 2%, mean 24 m
and 60% over 10 m at the end (A24 Table 3: mean 13, 40% over 5 m). The
published method itself diverges at 2% over 4.4 km. Report:
`C:\ops\mailboxes\leader\archive\20261220-012644_driftfix_report.md`.

So the batch's likely result, "most Scouts lost on a 14 km sortie", is a
finding about ShadowNav at sortie length, and the paper's opening. Causes
named by the worker, not yet split by experiment: no recovery step once
the filter diverges (A24 Alg. 2); the assumed 2 m per axis map error
(doubles the error on A24's own tests; A24 maps landmarks exactly); fixes
taken late when no landmark is within the spacing (spec step 4); most
fixes at 348 m are passes, A24's weaker "straight" kind, and the true
stand-off runs 3.7 to 17 m against A24's tested 7 to 13 m.

Decisions waiting for the requester:
1. The map error is assumed and drives the result. Find a source for
   crater-centre accuracy from orbital images at these sizes, or report
   the batch at two map errors.
2. Which innovations to test so a Scout holds its position over a whole
   sortie: a recovery step, scoring every mapped crater in view, the
   shared map marking and correcting bad landmarks over sorties. Each is
   a workflow change and needs approval before it is built.

**20 Dec, 00:20. For the session taking over: start here.**

Batch `paper3` (108 sorties, merge 38816cb) finished on 19 Dec: routes are
sound (no loops, none stuck), 69 home and 39 lost. Its home and lost
counts are NOT for the paper. Audit: `C:\ops\docs\reports\prelim-paper3.md`.
The sim's true drift shortens each step along the heading
(`Sortie.step`), so error is drift times distance from the dock and
cancels on the way home. A24 Eqs. 3-6, C23 and the draft give drift times
distance driven, in a direction fixed per run. In the sim since the engine
was written (7a3e860, 14 Dec); the spec's step 3 never said which kind.
The first audit flagged it on 18 Dec as unverified and the leader did not
chase it.

Tonight: worker `driftfix` (brief `docs/briefs/drift.md`, mail in
`C:\ops\mailboxes\`) switches the truth to A24's model, shows it on a
no-fix sortie, fixes the "fixes per sortie" count, traces Scouts turning
home late, and runs the nine-sortie gate (`gate6-*`). On its report the
leader checks the pictures, merges into `lantern-rebuild`, and starts
`paper4` (the `paper3` command with the new name), as approved in chat on
20 Dec before the requester went to bed.

Asked for the morning, not yet done: go through every physical assumption
in the sim beside its source and look for the next fault of this kind.
Start with: the drift noise term, heading taken as exact (A24 cites
0.02 deg), the assumed 2 m per axis map error, the one-image correction
of 4 to 7% against C23's reported 1.7 to 3.8 m final error (if fixes are
this weak under real drift, check the filter against A24 Alg. 1 and 2
before believing a batch where nearly every Scout is lost), the camera
and lamp, the lidar's assumed 20 m range, battery and reserve. The
requester's words: "It's a proposal, it doesn't have to be foolproof, but
we also don't want lazy numbers."

Still open from `paper3`: 13 runs end "no way to the believed dock",
cause not traced. The draft says "about 140 m over a sortie" at 2%; the
sim's sorties are about 15 km, which would be about 300 m.

**18 Dec, 18:25: gate passed on merge 38816cb; the batch waits for a word in chat.**
Branch `claude/lantern-highside-20435e` is merged: lidar refusals are held
to the give-up distance and seen by every planner, a Scout stops on an
empty battery (new outcome `flat`), the last stretch to the dock has a
limit, the clear-circle rule is in, the high-side rule was tested and
dropped (spec "Rules on trial"). Nine gate sorties on the merged code
(`gate4-*` three dense, `gate5-*` six): all home, all rule checks pass,
7 to 19 minutes each. One still shows heavy re-driving: dense ground, 4%
drift, 80 m spacing, a few reused landmarks (41% of survey distance on
fixes); classed a finding, not a bug. The earlier line below, "a landmark
uphill of the Scout is out of the mast's view", is wrong: the frame shows
the rim. Fixes fail because one image corrects little (A24 Alg. 1), the
mapped crater positions are 1 to 4 m off (assumed 2 m per axis), and all
marks are scored against the one landmark (A24 "Orbital Crater Ground
Truth"), which crowded ground breaks. Proposed innovation, not built:
score against every mapped crater in view. Reports:
`C:\ops\mailboxes\leader\archive\20261218-17*_highside_report.md`.
Batch command, new name:
`python -u -m sim.batch --name paper3 --nav camera --seeds 1 2 3 --density 106 336 1540 --drift 1 2 3 4 --spacing 80 108 348 --scouts 1 --sorties 1 --workers 2`

**State on 18 Dec, late afternoon. Read this first after any break.**

Goal, as given on 18 Dec: present new data that takes ShadowNav further,
for the navigation section of the RASC-AL submission. The area 3 draft is
not fixed: where the sim shows the draft's assumption is wrong, the draft
changes. Sources to reread before judging a result: `docs/spec.md`
(workflow, and "Rules on trial"), `docs/paper/build_area3.py` (the draft),
`docs/sources/ShadowNav-Cauligi-2023.txt` and `ShadowNav-Atha-2024.txt`,
`docs/sources/PROSPECT-Team-Brief-RASC-AL-2027-Theme-3-1.pdf`.

The line every change is held to (stated 18 Dec after a rule was added to
make a gate pass):
- Bug: the sim does what the workflow does not say, or the impossible. Fix.
- Finding: the sim follows the workflow and the result is bad. Report it.
- Innovation: a change to the workflow. Approved in chat only, recorded in
  the spec, reported in the paper with what it costs.
Never change a setting, limit or check so that a run passes.

Where the work stands:
- Batch `paper2` (108 sorties, 17 Dec) is not for the paper. An audit
  (`C:\ops\docs\reports\routeaudit-paper2.md`) found a route-restart
  loop on dense ground and fixes that wander round neighbouring craters.
- Branch `claude/lantern-routeaudit-8e27dc`, not merged: db338b3 and
  f2ccfb3 (route planning bugs), 948a5ef (clear-circle landmark rule).
- Worker `highside` (brief `docs/briefs/highside.md`) builds the high-side
  rule, explains a gate sortie that ran over 50 minutes (seed 3, 1,540
  craters/km2, 4% drift, 80 m), and runs the nine-sortie gate. Mail to
  `leader` in `C:\ops\mailboxes\leader\inbox\`.
- The gate before any batch: nine sorties, `python -m sim.pathcheck` on
  each, pictures opened, every flag classed bug, finding or realistic.
- Then one 108-sortie batch overnight on this computer (not the cloud: the
  camera needs the graphics card and `data/` is not in git), started only
  on a word in chat. Same axes as `paper2`, new name. Then figures;
  `sim/figures.py` has no drift axis yet.

Findings so far, for the paper:
- Every run uses fix spacings from the draft's Table 1, worked out for 2%
  drift, and the Scout's filter assumes 2%. At 3 and 4% true drift the
  fixes stop correcting. Open: say so in the paper, or recompute spacing
  per drift.
- A landmark uphill of the Scout is out of the mast's view; the fix
  corrects nothing. Past about 10 m of error the published filter does
  not recover (A24 Alg. 2 has no recovery step).
- The clear-circle rule leaves dense ground 14 to 18% of its landmarks,
  medium 54 to 59%, sparse 70 to 74%.
- Proposed, not built: Scouts mark a crater that gave no rim as a poor
  landmark in the shared map, so later sorties skip it. Needs runs of
  several sorties to show.

**Worker `routefix` is merged (17 Dec) and batch `paper2` is the rerun.**
Report: `C:\ops\mailboxes\leader\archive\20261217-140317_routefix_report.md`.
A due fix now takes the cheapest landmark ahead on the route (one behind
only once per spacing of progress; spec step 4 reworded). The eight
`stuck` sorties were one planning fault: a step refused by the lidar was
planned again unchanged; a refused step now takes the nearest clear
heading (GESTALT arc selection). The leader compared the path pictures of
`routefix-loop-before` and `routefix-loop-final-r2`, and read the records
of the stuck case and the 348 m control. `paper2` is the same 108 runs as
`paper1` on the merged code; `paper1` is kept for comparison only. Mail
now lives in `C:\ops\mailboxes\`.

Older notes follow.

Lantern is rebuilt on `lantern-rebuild` against `docs/spec.md`. The workflow
runs end to end on camera navigation, and `sim/rules.py` runs after every
sortie.

**Pathfinding is fixed; the camera filter is the open fault.** Survey's new
fix rule (spec step 4) is merged at 4175833. On seed 1, ground c336, single
sorties at 108 and 348 m, stand-in and camera: every rule passes; re-driven
ground is 15-25% (was 34-45%); the most-used landmark is fixed 6-7 times at
108 m and twice at 348 m (was 13). At 348 m Scouts drive out, survey in
lanes and drive home. At 108 m the drive out is a string of half circles:
in 65 of 93 route plans no landmark could be passed before the fix fell
due. That is the spacing's cost on this ground, a Figure 1a finding.
Runs: `pass-l-std-f108`, `pass-l-std-f348`, `pass-l-cam-f108`,
`pass-l-cam-f348`. Before: `cam-check-c336-n2-f108-on-r0`.

**Camera Scouts get home when drift between fixes is small** (merged at
79acadc). At A24's 10 m stand-off, on ground c336: seed 2 (1.28% slip)
gets home at 108 and 348 m; seed 3 (2.75%) at 108 m; seed 3 at 348 m and
seed 1 (3.85%) at both spacings get lost. Loss tracks slip times spacing:
home at 1.4-4.5 m, lost at 9.6 and 13.4 m (seed 1 at 108 m, 4.2 m, is the
exception). The filter matches A24 and C23; the bound now carries the
map's landmark error. Widening the stand-off by the bound and a
bound-triggered fix both made fixes worse and are off. Best run to watch:
`rimfix-s2-f348`.

**Survey is VIPER-density crossing tracks by default** (9aed51f): tracks
22.7 m apart in x and y (VIPER PIP sec. 5.1). Per km it reads about 70%
more deposits than 5 m lanes, but misses more small ones (3-6 m radius:
44 of 103 read, lanes 84). Lanes stay selectable. Viper's runs:
`viper-*-v2`.

Next before the batch: viper is testing 3 Scouts over 2 sorties (map
refinement on and off), densities 106 and 1,540, and the 108 m knot.

Path problems still open (older runs): `rimfix-s2-f348` re-drives a whole survey lane
(about 400 m); `rimfix-s3-f108` knots at the site (one landmark used 9
times, 31% churn); `rimfix-s3-f348` fails rule 4e once, waiting on passes
that never count.

- **Leader** (`lantern-rebuild`, folder `.claude/worktrees/rebuild`):
  merges worker branches, checks every report itself, keeps this note.
- **rimfix** (`claude/lantern-rimfix-cfdb33`): done and merged (rims
  0.48 m from the rim, A24 reports within 2 m; filter checked).
- **survey** (`claude/lantern-survey-3f78ff`): done and merged; idle.
  Re-driven ground at 108 m has 1.1 km of survey and transit it could not
  explain.

Joseph has not yet approved two of rimfix's readings of A24: marking only a
crater's near rim, and linear sensor images.


## 23 Dec, morning. Read this entry first

**Where it stands.** `main` and `lantern-rebuild` held the same code on 22 Dec (7f74c68, merged at Joseph's word). `lantern-rebuild` has since taken the overnight code and the proposed draft; `main` has not. Nothing is running.

**Drafts.** `docs/paper/area3-navigation-draft-v4.docx` is the draft Joseph has read. `-v5.docx` is a proposal he has not read or approved. Both come from `docs/paper/build_area3.py`; v4's text is at 7f74c68.

**Results since the 22 Dec entry** (every crater scored, 336 and 1,540 craters per km2, fixes every 80 and 108 m, six crater fields, batches `confirm-all`, `confirm-base` and the second-draw runs listed in `C:\ops\mailboxes\leader\archive`, 22 and 23 Dec):

| Drift | Published | Every crater scored |
|---|---|---|
| 1% | 19 of 24 (one draw) | 48 of 48 |
| 2% | 1 of 48 | 45 of 48 |
| 3% | 0 of 24 (one draw) | 28 of 48 |

- The draft's 3% limit does not hold; 2% does. The first three fields gave 11 of 12 at 3% once and 5 of 12 on a second camera-noise draw.
- A "second draw" changes camera noise only. Drift direction comes from the field number (`sortie_drift`, `sim/sortie.py`), so the 48 are six routes and six directions flown eight times.
- Campaigns of three Scouts and up to five sorties each, 336 per km2, 2% drift: 46 of 58 sorties home with no shared map; 12 of 18 Scouts lost within five sorties. Cause of the gap to first sorties not found.
- Fix timing: the sim sets off for a landmark once the spacing is driven, so the first image comes about 100 to 150 m after the last fix at 108 m. A correction (`fix_due_at=due`) is merged, off by default; it made no clear difference (17 of 36 against 21 of 36 at 3%). Every count in the draft uses the old rule.
- Shared map: as written, almost no craters join. With a second Scout sent to check a reported crater (`corroborate`, needs `sighting_source=filter`, both off by default, in the spec under "Rules on trial"): five joined, four within 0.5 m, one wrong; 28 of 44 home against 46 of 58 without, not distinguishable from chance. Given the missing craters in advance, 18 of 36 home against 6 of 36 on sparse ground.
- Hardware drift (sources on `lantern-rebuild`, `docs/sources/`): wheels alone 10% or more; with cameras about 2%; a JPL lunar test rover at night by its own lights 1.2 to 3.4%.

**24 Dec, afternoon. The draft is `docs/paper/area3-navigation-draft.docx`** (merge c60f42b); `-v2` to `-v5` are superseded. It is built around one core method (every image matched against the whole crater map) with additions that show it is robust: side images, the lidar finding position (`allview`, 22 of 24 home at 3% drift against 10), and side looks along the drive with crater-to-crater routes (`home3`, 23 of 24 against 14). Both 3% comparisons recounted by the leader from the run records. `home3`'s code is on `claude/lantern-home3-3fb30f`, not merged; keep run folders `h3-base-*`, `h3-stones-*`, `lidfit-*`, `fit-*`. No simulation is running; start none without Joseph's word. Early batches `paper1` to `paper4` were moved to `D:\Lantern-archive\runs`.

**Decided 23 Dec:** v5 is not accepted. The three changes agreed for v4 are in `docs/paper/agreed-changes.md`, on hold while `allview` and `home3` try to get Scouts home at 3% drift.

**Open, for Joseph only:**
1. Adopt v5, in whole or part.
2. Fix spacing: correct the sentence (as v5 does) or make the correction the default and rerun every count.
3. Whether the side camera stays as a second improvement; it was never run on fields 4 to 6.
4. Whether "cameras and lamp on while driving" goes in the closing actions.
5. Whether to run the 24 cells at 2% with new drift directions, which needs a small setting first.

**Rules he set on 22 Dec.** Workers write draft text, not the leader. No runs without his word. Every brief carries his words verbatim (`C:\ops\CLAUDE.md`).

**Can be deleted from `data/runs`:** `corr-*`, `corr3-c*`, `corr-plant`, `due-t*`, `due-dbg`, `ceil6-*`, `ceil6none-*`, `repeat-paper6`.

## Next

1. Merge rimfix's filter work once checked: a single sortie run, its
   pathcheck read, its path picture looked at.
2. The leader watches a sortie in Mission Control (`python web/serve.py
   8071`, then `run.html?run=<run id>&sortie=S1-01`), then Joseph does.
3. Only on his go: the paper batch (seeds 1-3, the five Table 1 spacings,
   densities 106 / 336 / 1,540 per km², 1 and 3 Scouts, 2 sorties,
   refinement on; refinement off at 108 m only), then `sim/figures.py`.

Test on single sorties until the basics work. The machine has 16 GB of RAM.

## Findings for the paper

- **A landmark crater must be deep enough, not only wide enough.** The
  draft picks landmarks by diameter (7.5 to 20 m, sec. 4.1). Craters about
  11 m across but 0.30 to 0.40 m deep (depth/diameter about 0.03, the
  shallow end of C23 Table 1) give the rim detector no near-rim edge from a
  1.6 m mast: the line of sight at 10 m stand-off drops faster than the
  inner wall. The detector marks the floor and far rim, and each image
  moves the believed position away from the crater. A half circle round a
  deep landmark (1.1 to 1.3 m) changed the error by -0.55 to -1.15 m on
  average; round a shallow one by +0.03 to +0.93 m, worse 56-68% of the
  time (three `paper1` runs on seed 1, 106 craters per km2). The filter's
  bound does not widen. C23 sec. 6B reports the same front-rim and
  back-rim confusion. Joseph approved reporting this as a finding and
  leaving landmark choice as it is (17 Dec). Evidence:
  `data/runs/fixbias-evidence/`, report in
  `ops/mailboxes/leader/archive/20261217-003904_fixbias_report.md`. Not yet
  re-measured without the livelock.
- **Camera Scouts get lost at high drift between fixes, and it is not a bug.** A fix's half circle is
  planned 10 m outside the rim around the believed position. When the
  error points toward the landmark, the true path passes within about 9 m
  of the rim, where a 1.6 m mast sees no near-rim discontinuity (A24 sec.
  V-B; A24 tested 7-13 m, sec. V-C1). The fix then fits wrong points, and
  the error grows. Higher wheel drift makes it more frequent (A24 sec.
  V-C2: divergence risk at 3% and above). Every camera sortie so far was
  lost on its first sortie, at 1.28% and 3.85% slip. "Lost" means over
  20 m from the dock, an assumed value.
- **The filter's 95% bound is overconfident** once it locks onto wrong
  points: it held 5-51% of the time on lost sorties.
- **Fix cost.** With routes through landmarks and Table 1's spacing held,
  fixes take about 59% of a sortie at 80-108 m, and 57-59% at 348-358 m.
- **Table 1 assumes 2% drift.** Draft 4.6 allows 1-4%. At 4% the same
  formula gives about 180 m (10 m limit) and 55 m (5 m limit).
- **Ice sensor footprint 5 m** (Joseph approved 16 Dec). No source gives
  the neutron spectrometer's measured footprint: 5 m is VIPER's resolution
  requirement (PIP L2-SPL-5); VIPER counts coverage with a 1.7 m width.
- **Camera texture.** Raised 2.5x to match A24 Table 1's 0-10 m stereo
  (Joseph approved 15 Dec). A fit to A24, not a lunar measurement.

## Kept off

`fix_offset_adds_r95` (wider survey by the 95% bound, capped at A24's 20 m
gate) brought the lost sortie home in one test. It is off: the paper's 10 m
survey is the workflow, and losses with no bug are a finding.
