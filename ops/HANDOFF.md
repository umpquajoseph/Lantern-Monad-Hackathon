# Where things stand

Lantern is being rebuilt on `lantern-rebuild` against `docs/spec.md`.

- **Leader** (`lantern-rebuild`): the sortie (steps 1-7), the campaign
  from one dock (steps 8-9: crater merge, checks by a second Scout,
  drilling), the run record, and the harness: `sim/look.py` pictures,
  `sim/rules.py` rule check, Mission Control's run viewer `web/run.html`.
- **camera** (`lantern-camera`, brief `docs/briefs/camera.md`): rendering,
  rim detection, the particle filter and sightings, behind the interface
  in `docs/handoffs.md`.

Until the camera fix lands, runs use `sim/nav_standin.py`, which is never
used for a paper number. Two Scouts x two sorties on the stand-in: all
home, every rule passes but two steps on 15.4 deg ground in 60 km.

Open findings for the paper's owner: fixes take 52-57% of distance
driven; lanes 20 m apart (assumed) pass within reach of about 60% of
deposits of 7-12 m radius.

Next: wire the camera fix (`--nav camera`), one sortie through the
harness, then two Scouts x two sorties; then the paper runs, on Joseph's go.

## Blocked on a decision (15 Dec)

The camera filter (A24's update, as published) becomes overconfident once
it locks onto wrong craters: in the two-Scout camera campaign
(dev-camp-camera) two of three sorties ended lost, 90 m and 37 m off, with
the 95% bound near 10 m. Cause found by the camera worker: A24's update
discards each image's absolute match score. One fix was tried, Augmented
MCL behind a switch (lantern-camera d94f16e, off by default): worse, no
Scout home. Work stopped there.

Options for the paper's owner: (a) report A24 as published, losses
included; (b) one more attempt: skip the update when an image's best score
shows no good match, so dead reckoning widens the bound instead; (c) look
at the terrain roughness that makes most false rim points.

Also open: fix spacing barely changes fixes per sortie (105 at 79.3 m,
108 at 44.3 m), because each fix's own driving uses most of the budget;
Figure 1a's spacing sweep may show little.
