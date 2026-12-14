# Where things stand

Lantern is being rebuilt on `lantern-rebuild` against `docs/spec.md`, one
sortie at a time until the paper runs.

- **Leader** (`lantern-rebuild`): the sortie (drive, dead reckoning,
  lidar check, ice readings, battery, turn home), the run record, the
  harness that makes every run visible (`sim/look.py` pictures,
  `sim/rules.py` rule check), and Mission Control's run reader.
- **camera** (`lantern-camera`, brief `docs/briefs/camera.md`): rendering,
  rim detection, the particle filter and sightings, behind the interface
  in `docs/handoffs.md`.

Until the camera fix lands, the sortie runs on `sim/nav_standin.py`,
which is never used for a paper number.

Next after both: one sortie on the camera fix, read through the harness;
then two Scouts over two sorties for the dock merge and the second
Scout's check; then the paper runs, on Joseph's go.
