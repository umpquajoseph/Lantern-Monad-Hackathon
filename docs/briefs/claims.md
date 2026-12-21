# Brief: test a discarded session's bug claims against the run records (handle `claims`)

## The request, verbatim

Joseph, 20 Dec:

> the previous leader allegedly found like 4 bugs that made rovers get lost only a few meters in tho. you sure the sortie audit is right? again it was a horrible leader and was super dumb just want to make sure we're not missing anything

> thats dangerous it might pollute your context. i cant find its session tho. be careful. maybe have a sonnet worker do it

> opus actually

## The leader's reading (mine, not his)

Lantern simulates Scouts driving sorties into a shadowed lunar crater and
fixing their position with a camera on mapped craters (the ShadowNav
method), for the navigation section of a RASC-AL 2027 paper. Its newest
batch, `paper4`, is 108 one-Scout sorties; 91 Scouts were lost.

A session that led this project for a few hours on 20 Dec was discarded
whole: its code change is reverted and its mail removed. Before that, one
of its workers wrote a report claiming several bugs in `paper4`. Nobody
trusted has checked those claims. They may be right, wrong, or right for
the wrong reason. Your job is to find out which, from the run records
alone, so that a real bug is not lost with the bad work and a false one is
not believed. Working means: for each claim, a verdict the requester can
rely on, with the count you made yourself.

## Read first

1. `CLAUDE.md`, then the "Start here" note at the top of `ops/HANDOFF.md`
   and the three entries it names.
2. `docs/spec.md` (the workflow) and `docs/handoffs.md` (the run record
   and what each outcome means).
3. The discarded report, for its list of claims only:
   in `C:\ops`, `git show 2414e598~1:docs/reports/sortiecheck-paper4.md`.

## The task

1. From the discarded report, write down each claim as one bare, testable
   sentence with its number (for example "the true Scout leaves the
   simulated ground in N of 108 runs"). Take the claim and the number.
   Leave its explanation and its classing behind.
2. Test each claim yourself against `paper4`:
   `C:\Monad-Hackathon-Project\data\runs\batches\paper4.json` and the run
   folders `data\runs\paper4-*` (record, pose log, pictures in `look\`),
   and against the code on `lantern-rebuild` where a claim is about what
   the code does. Write your own scripts. Do not run, copy or read the
   discarded scripts or pictures (`data\_discarded-20dec`), and do not
   take any of its counts as given.
3. For each claim give: **confirmed**, **wrong**, or **could not test**,
   your own count beside its count, and the names of three runs that show
   it. Open at least one picture per confirmed claim, downscaled, and say
   what it shows.
4. For each confirmed claim, class it by this line: **bug** (the sim does
   what the workflow or its sources do not say, or the impossible),
   **finding** (the sim follows them and the result is bad), or
   **reporting fault** (the run is sound but a count, label or picture
   misdescribes it). Say whether it changes any Scout between home and not
   home, or any number the paper would quote.
5. One question of the requester's to answer directly: do Scouts get lost
   within the first few hundred metres, and if so, is a bug the cause or
   is it drift outrunning the fixes? Give, per drift level, the distance
   driven when the position error first passes 10 m and 20 m, and what
   the Scout was doing there in three example runs.

## Limits

- Diagnose only. Change no sim code, settings or checks. Run no sorties
  and no batch: read records only. Never touch `main`.
- Do not write to `paper4.json` or the `paper4-*` folders.
- Another worker, `batch4`, is auditing the same batch for routes and
  loss causes. Do not coordinate with it or read its mail: the two reads
  are meant to be independent.
- Never call the Agent tool.
- Mark anything you did not check yourself UNVERIFIED.
- Evidence in `C:\Monad-Hackathon-Project\data\runs\claims-evidence\`.

## Deliver

A report by mail to `leader`: three plain sentences first (are there real
bugs in `paper4`, and do any change its results); then one table, a row
per claim: the claim, its count, your count, verdict, class, effect on
the paper's numbers; then the answer to item 5. Full detail in
`C:\ops\docs\reports\claims-paper4.md`.
