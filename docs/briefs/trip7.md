# Brief: the paper's 7 km sortie, two bugs, two counts, then the gate (handle `batch4`)

## The request, verbatim

Joseph, 20 Dec, on the sortie running 15 km in the sim against 7 km in
the paper:

> All right. I don't understand 7 versus 15 kilometers. Seems like semantics, like I was frustrated about. What's going on? What does the paper say? What should we say for the paper?

The leader's answer that he agreed to:

> The paper says a trip is 7 km; the sim drives 15 km because it has no time limit. Drift grows with distance, so the sim tests a trip twice as hard as the one you propose, and almost every rover gets lost. I would keep the paper's 7 km and make the sim match.

and, from the longer answer before it: "Make the sim match: 1.5 km down, 4 km of survey, then home."

Joseph:

> Sure. Just let me know when the overnight run is ready, and I'll say go.

Standing, from 18 and 20 Dec:

> see theres a line between bug fixing and innovating and forcing runs. i feel like workers are doing the worst, which is not bug fixing or innovating but forcing runs

> It's a proposal, it doesn't have to be foolproof, but we also don't want lazy numbers.

## The leader's reading (mine, not his)

You audited batch `paper4` and know its records. This is the build that
follows, so the next overnight batch gives numbers the paper can use.
Working means: a sortie is the paper's sortie, the two bugs you and the
other auditor confirmed cannot happen, the counts say what they claim,
and nine sorties show it. The leader then tells him the batch is ready.

Sources for the sortie: team brief p. 6, "22 h sortie: 1.5 km descent,
4 km survey, 2 drill sites, return"; draft sec. 4.1, "A baseline sortie,
consisting of a 1.5 km descent, a 4 km survey with drilling at two sites,
and the return, covers about 7 km in 22 h."

## The work

1. **Sortie length.** A Scout turns home when it has driven the brief's
   descent plus survey, 5.5 km since leaving the dock, or when the battery
   rule says so, whichever comes first. Named settings citing the brief.
   If the code's structure makes another reading of "1.5 km down, 4 km of
   survey, then home" more faithful, use it and say why in the report. Do
   not model drilling or a clock. Update `docs/spec.md` step 7 and its
   "Cut" line in the same commit.
2. **Bug: the true Scout leaves the simulated ground** (29 of 108 runs).
   The sim cannot say what lies past its edge. Stop it happening; your
   proposal 1 is a fair start. Add the test to the rule check.
3. **Bug: sealed in by held lidar hazards on open ground** (2 runs; your
   `b4-trap-w3-c1540-d1-f80`). Find the root cause first. Fix it so the
   reproduction no longer traps and the dense gate sorties still pass.
4. **Counts and labels.** (a) An outcome matches its definition in
   `docs/handoffs.md`: settle `lost` against `stuck` for a Scout that gave
   up short of its believed dock, and write the definition down. (b)
   "Fixes per sortie" counts only fixes that took an image. (c) A batch
   run's path picture shows the true and believed tracks, as the spec's
   "Seeing a run" asks.
5. **Gate.** The nine sorties of `docs/briefs/loopfix.md` section 3, on
   your final commit, ids `gate7-*`. Open all nine path pictures,
   downscaled. Report per sortie: outcome, distance driven, time taken,
   rule check, path check flags. Also confirm on all nine: no true
   position off the ground, every outcome fits its definition.

## Limits

- Items 1 to 4 are a workflow change he approved (1) and bug or
  reporting fixes (2 to 4). Anything else you want to change is a
  proposal for the report. Build none of your workflow proposals
  (divergence detection, recovery).
- Never change a setting, limit or check so that a Scout gets home.
  A lost Scout is not a gate failure.
- Changing `docs/handoffs.md` goes in the same commit as the code.
- Up to four single sorties at once. No batch. Never touch `main`.
  Never call the Agent tool. Commit and push your branch early.
- Do not write to `paper4.json` or the `paper4-*` folders.

## Deliver

A report by mail to `leader`: three plain sentences first (ready for the
batch or not, and why); the gate table; what you changed from this brief
and why; how long one sortie now takes, so the batch can be timed.
