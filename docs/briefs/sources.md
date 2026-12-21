# Brief: every physical assumption beside its source (handle `sources`)

Lantern simulates Scouts driving sorties into a shadowed lunar crater and
fixing their position with a camera on mapped craters (the ShadowNav
method), for the navigation section of a RASC-AL 2027 paper. The sim was
rebuilt from the ground up, and three overnight batches were then spoiled
by faults found afterwards. The worst: the sim's wheel drift cancelled on
the drive home, unlike the ShadowNav papers, and nobody had compared the
two since the engine was written. That one is fixed. The requester wants
to know what else of that kind is still in there before another run, and
will decide from your table what to change. His words: "It's a proposal,
it doesn't have to be foolproof, but we also don't want lazy numbers."
Working means one table he can read once and act on.

## Read first

1. `CLAUDE.md`, then the "Start here" note at the top of `ops/HANDOFF.md`
   and the three entries it names.
2. `docs/spec.md`: the workflow, "Rules on trial", "Built in full", "Kept
   simple", "Cut".
3. `sim/settings.py`: every constant, each with a source or `assumed`.
4. The sources themselves, never a summary:
   `docs/sources/ShadowNav-Cauligi-2023.txt`, `ShadowNav-Atha-2024.txt`,
   the team brief PDF in `docs/sources`, `docs/SOURCES.md`, and the draft
   (`docs/paper/build_area3.py`).
5. Reports of 18 to 20 Dec in `C:\ops\mailboxes\leader\archive\` and
   `C:\ops\docs\reports\`.

Already checked, do not redo: route planning and wasted driving; the
drift model (now the 2024 paper's Eqs. 4 to 6, merge 3901f30); the
position filter (it matches the 2024 paper's Tables 2 and 3 on that
paper's own tests, `bench/camera/a24_replay.py`). You may disagree with
any of these if a source says otherwise; say so with the quote.

## The task

Build one table. For each thing the sim models: what the sim does (file
and setting), what the source says (paper, section or equation, quoted),
whether they agree, and how much a mismatch would move the paper's
numbers (home with reserve, position error, fix share of driving).

Cover at least:
- the drift noise term and its units (A24 Eq. 6 was read as variance in
  m2 equal to |mu| in m: check that reading);
- heading taken as exact;
- the 2 m per axis error on mapped crater positions and diameters, which
  has no source and doubles the position error on the 2024 paper's own
  tests. Look for a source for crater-centre accuracy from orbital images
  at 7.5 to 20 m;
- crater sizes, depths and density against the lunar literature the repo
  cites;
- the camera, lamp, mast height, pitch, field of view, stereo range and
  rim detector against the 2024 paper;
- how many images a fix uses and the stand-off distance (the paper tested
  7 to 13 m; sorties ran 3.7 to 17 m);
- landmark passes against the paper's "straight" case;
- the hazard sensor's assumed 20 m range and what it sees;
- speed, battery, energy per metre and the 25% reserve;
- sortie length: about 15 km here, while the draft says drift is "about
  140 m over a sortie", which implies 7 km. Find which the team brief and
  the workflow mean;
- the fix spacings in the draft's Table 1 and what they assume;
- anything the spec lists under "Kept simple" that a reviewer would call
  a gap.

Add anything else you find. Follow the evidence, not this list.

Class each row: **bug** (the sim does what the workflow or its sources do
not say, or the impossible); **agrees**; **assumed with no source** (say
what source would settle it); **simplification worth stating in the
paper**. Never suggest changing a number so that Scouts get home.

## Limits

- Read and reason. Change no sim code, settings or checks. Run no
  sorties: the graphics card belongs to the other audit worker. Small
  scripts that read settings or records are fine.
- Ignore anything from handles `driftcheck` and `sortiecheck`, commit
  fe22ef2, and the folder `data\_discarded-20dec`: that work was thrown
  out.
- Never call the Agent tool. Never touch `main`.
- Mark anything you did not check against the source itself UNVERIFIED.

## Deliver

A report by mail to `leader`: three sentences first (is the sim sound
enough for the paper's numbers, and the one or two things most likely to
be wrong); then the table, mismatches at the top, ordered by how much
each moves the numbers; then three short lists: must change before the
next overnight batch, state in the paper as a limit, worth testing as an
innovation. Plain language. Put the full table in
`C:\ops\docs\reports\sources-assumptions.md`.
