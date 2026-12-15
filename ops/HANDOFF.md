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
