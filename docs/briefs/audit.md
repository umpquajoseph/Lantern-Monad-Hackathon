# Brief: audit (can the sim's numbers be defended in the paper?)

Handle `audit`. Branch `lantern-audit`. Folder
`C:\Monad-Hackathon-Project\.claude\worktrees\audit`. Read `CLAUDE.md`,
`docs/campaign-spec.md` and `ops/PROTOCOL.md` first. You report to `leader`
by mail. You change no code and run no sim (another worker owns the
machine's one sim slot). You may read the run files under
`C:\Monad-Hackathon-Project\data\campaigns\`.

## What this is for

The product owner, in his words: "every time i talk to an agent, i find an
obvious mistake that agents didnt catch and learn about an unfounded,
arbitrary constraint on the sim." He must decide whether the sim's numbers
can go in a RASC-AL paper (Figure 1 and the fleet and site tables are due
15 Jan 2027). He needs one short list of what he must decide, not another
long inventory.

## Your target

Falsify this claim: "A reviewer who reads the paper's method section and
`sim/settings.py` will find every number either sourced correctly or
honestly stated as assumed, and no assumption decides the headline
results." Find where it is false.

## Tasks

1. **Re-read every citation.** For each number in `sim/settings.py` and in
   the code files that cites a source, open the cited page in
   `docs/sources/` (the PDF or its text copy) and mark it `confirmed`,
   `wrong` (say what the source gives) or `not found`. Never rely on a
   comment or a summary.
2. **Rank the assumptions.** `docs/assumptions.md` lists the assumed
   numbers and about 100 constants written into code files. Its list was
   never checked against call paths. For each, decide from the code whether
   a camera run reads it, and whether it can plausibly move a number in
   `docs/paper-findings.md`. Say how you know.
3. **Settle or frame the named problems:**
   - The lidar: the draft (sec. 4.6) and the team brief (p. 5) give the Scout
     a forward lidar, but every lidar number is assumed. It builds the hazard map.
   - Each run's ground adds only craters 7.5 to 20 m across on top of LOLA.
     That is ShadowNav's reliable detection range used as the range of
     craters that exist.
   - The shape of an ice deposit has no source and no label.
   - `sim/terrain.py` calls the roughness spectral slope assumed while
     `sim/settings.py` cites Barker 2021 for it.
   - The filter starts at 1 m of uncertainty (ShadowNav 2023 sec. 1) while
     the same paper's sec. 6B ran at 3 m.
   For each: what the sources say, what the paper's own area 3 draft
   (`docs/sources/area3-navigation-draft.txt`) proposes, and the options.
4. **Look for the next obvious mistake.** From the step files of
   `proof-2x2-fix` and `check-2026-11-28`, find behaviour a person watching
   the replay would call wrong. Skip the loops during position checks (the
   `drive` worker has them). Plot what you find and look at the plot.

## Deliverable

`docs/audit.md` on `lantern-audit`, and a `report` mail. The file opens
with **Decisions for the product owner**: at most ten items, most damaging
first. Each item is the problem in one plain sentence, what the source
says, two or three options, your recommendation, and what it costs. Below
that: the citation table, then the ranked assumptions. Everything not in
the top ten gets one of three labels: `state as assumed in the paper`,
`fix without asking` (with the source), or `not read by a camera run`.

Write for a reader who has not seen the code. No internal names without a
plain description.

## Limits

- No edits outside `docs/audit.md`. Do not edit `docs/assumptions.md`.
- Commit and push `lantern-audit` early. Never merge. Never call `Agent`.
- Commit messages describe the document and name nobody.
- Questions go in one `question` mail to `leader`.
