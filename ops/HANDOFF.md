# Lantern handoff

6 Dec 2026, evening. For the next session. Check every claim here against
the code, the runs and the sources before relying on it.

## Rules

- **The spec wins** (`docs/campaign-spec.md`). Read its section "The
  workflow (approved in chat on 5 Dec 2026)" first.
- **The paper draft lives in `docs/paper/area3-navigation-draft.docx`**
  (6 Dec, rebuilt around the spec's twelve workflow rules; regenerate it
  with `docs/paper/build_area3.py`). The 16 Nov draft it replaces is
  `docs/sources/area3-navigation-draft.pdf`.
- **The team's draft is a starting point, not the final word**
  (`docs/paper/area3-navigation-draft.docx`). Some of
  it doesn't make sense. Where it is wrong, unclear or silent, bring it to
  Joseph. Don't follow it blindly, and don't fill a gap with your own
  choice.
- **No runs without Joseph's go.** That includes render jobs. Reading
  records and code is fine. Before a run, check free memory and tell him:
  `(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB`. A
  camera run needs about 1.4 GB; two at once is the most.
- Work on the `lantern-workflow` branch. Nothing goes to `main` without
  his word.

## Where things stand

- **The workflow runs end to end.** A Scout finds a deposit, the other
  Scout checks it on a later trip, and it gets drilled. The latest test
  run (`data/campaigns/test-chain-1206b`) broke no rules and plays in
  Mission Control (`python app.py`, then http://localhost:8070).
- **Fixed today:** the same world used to come out as different ground
  depending on how many Scouts and trips a run had. Now one world is
  always the same ground. Runs before this fix can't be compared with
  each other.
- **The open problem: Scouts get lost on ground with few craters.** In
  the test run they ended up 30 to 50 m from where they thought they were.
  That makes everything downstream slow and rough. For example, the
  second Scout spent 6 hours sweeping a 100 m-wide circle to recheck one
  find.

- **6 Dec test run with the two rule fixes** (`data/campaigns/test-rules-1206`,
  same settings as test-chain-1206b, no rules broken). The check now
  confirms at its first reading: under a minute against about 6 h, and
  the drill hit. The full circle after a missed fix rarely helps: 135 of
  210 fixes went round, and only 15 of those then saw a rim. It added about
  16 h of fix driving (38.5 to 54.5 h of 118 h) and cut survey from 18.1 to
  15.7 km. Whether to keep it waits on the camera picture-size test.
- **The audit is done**: two rule breaks fixed, twelve open behaviours
  written into the spec as they stand.

## Next, in order

### 1. Audit the sim against the spec and the draft

Joseph keeps finding things the sim does that nobody decided. The latest:
the checking Scout reads ice 3 hours into its sweep, then keeps sweeping
for 3 more hours before it calls the find confirmed. End this with one
complete list, not one discovery at a time.

Read the spec and the draft in full first. Then go through everything a
Scout does: leaving the dock, position fixes, survey lanes, ice readings
and finds, the second Scout's search, confirming, drilling, turning back
home, charging, faults, and adding craters to the shared map. For each,
write what the sim does, what the spec and draft say, and one label:

- **Matches** the spec or draft. Keep.
- **Contradicts** them. Fix it, test it, and say what you changed.
- **The sim's own choice:** the spec and draft are silent. List it for
  Joseph.
- **The draft says it, but it doesn't make sense.** List it for Joseph,
  with why.

Bring Joseph the last two groups as one short list in plain words, each
with a recommendation, so he can decide them in one sitting. This is
reading only; no runs.

### 2. Test whether the camera picture is too small

This is the likely reason Scouts get lost. The sim draws the camera's
picture 640 pixels wide; the real camera in the source paper (Atha 2024)
is 5,120. At 15 to 20 m the sim spots about 11% of a crater's rim, where
Atha's camera spots about 35% (`docs/paper-findings.md`, finding 16).
Position fixes happen at that distance, so most of them fail.

The test: take the same fix photos and draw them at higher resolution,
then measure again how much of the rim the sim spots at 15 to 20 m. No
trips are driven, only pictures drawn, and it needs Joseph's go. Report
whether a bigger picture closes the gap, and what it would add to a run's
time.

### 3. Overnight batch for the paper

On Joseph's go, after 1 and 2. Figure 1 and the tables are due 15 Jan
2027, the site and video on 10 Feb, the proposal on 24 Feb.

## Background for the paper

- The draft's references: [2] is Cauligi 2023 (computer images only).
  [8] is Atha 2024 (a real night field test). Lantern's fix settings rely
  on [8]; the draft barely uses it, and its sec. 4.7 credits [2] with
  real night images that are actually in [8].
- The draft's "stop budget" argument for fixes (sec. 4.2) is out of
  date. It assumed each fix means stopping 5 minutes and left that open
  (its item 11). Settled 5 Dec: no stop; photos are taken while driving
  the half circle. A fix's real cost is the extra driving: each half
  circle adds about as much distance as the 79 m between fixes. In the
  test run, fix half circles took 38 of the Scouts' 106 hours.
- Neither paper drives a rover through a full trip. Lantern's
  contribution is whole trips and whole campaigns.
- Still waiting on other teams: how big a deposit is and how wide the ice
  sensor sees, which set when a check counts as confirmed. Rocks are left
  out of the ground; the draft asks for them.
- Numbers with no source yet are ranked in `docs/audit.md`.

## Working with Joseph

- Very short replies, plain words, no internal names. Answer his question
  first.
- Read the source before you answer or recommend; he has caught answers
  built from guesses.
- Don't start work he hasn't asked for.
