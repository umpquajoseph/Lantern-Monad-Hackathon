# Interfaces between Lantern's parts

Read this before writing a function another part calls. A change here is
made in the same commit as the code, with a mail to the other side.

## Frames and units

- **World frame:** south polar stereographic metres (x, y), the terrain's
  own frame. Heights in metres.
- **Heading:** radians, counter-clockwise from +x. The Scout's heading is
  exact (star tracker and inertial unit, docs/spec.md step 3).
- **Rover frame:** x forward, y left, z up, origin on the ground under the
  mast.
- **Pose:** `(x, y, heading)`. A *true* pose is where the Scout is. A
  *believed* pose is its own estimate.

## The ground: `sim/ground.py`

`Ground.load(name)` loads a run ground built by `sim/site_ground.py`
(`DATA/terrain/run_ground/<name>.npz`). It gives the true height grid
(`height`, 1 m, rows north), `z(x, y)`, the true craters `craters`
(N, 3) `[x, y, d]` and their `depth`, the footprint tilt `tilt` and the
crater-interior mask `interior`. `Ground.path` is the npz, for
`sim/terrain_display.py build_for_ground`.

Development ground, shared by everyone: `dev-s89_134e-w00001`
(site s89_134e, world seed 1, dock at (22117.5, -21057.5)).

Crater-density grounds: `<ground>-c<density>`, the same box and seed built
at a set density of craters >= 10 m per km² (`sim/site_ground.py
--density`, made on first use by `sim/batch.py --density`). The ground's
meta holds `crater_n_ge10_per_km2_set`, and `World` rebuilds the world at
that density; the run record's `world_draws.crater_n_ge10_per_km2` is the
density. The other draws of the seed (drift, dock error, deposit count)
are unchanged; deposit positions are not, as they are drawn after the
craters.

## Navigation: what the sortie calls

The sortie (`sim/sortie.py`) holds the truth and drives the Scout. All
position knowledge goes through one object with this interface. Two
implementations exist: `sim/camera/` (`CameraNav`, the real one) and
`sim/nav_standin.py` (`StandinNav`, which draws fixes from ShadowNav's
published errors; for building the sortie and harness only, never for a
number in the paper).

```python
nav = CameraNav(ground: Ground, settings: Settings, rng: np.random.Generator)

nav.start(est_xy, sigma_m, crater_map)
    # A sortie begins. Belief starts around est_xy (world frame) with isotropic
    # 1-sigma sigma_m. crater_map: (M, 3) [x, y, d], the map this Scout carries
    # this sortie, in world frame, with its errors. Rows are map ids.

nav.move(dx, dy)
    # Dead reckoning: the displacement odometry measured, world frame (heading
    # is exact, so this is distance_measured * (cos h, sin h)). The belief
    # moves by it and spreads by settings.drift_frac per metre.

nav.fix_image(pose_true, landmark) -> dict
    # One fix exposure. Renders the lamp-lit view at the TRUE pose, detects
    # rims, updates the belief against the front arc of crater_map row
    # `landmark` only (the fix's planned landmark, A24 sec. III-E2), and
    # logs sightings. landmark None scores every mapped crater in view.
    # Returns:
    #   rims:       int, rim points detected
    #   used:       bool, the belief was corrected by this image
    #   matched:    list[int], crater_map rows the update paired rims with
    #   sightings:  list[dict], as sighting_image
    #   thumb:      uint8 (h, w, 3) or None, the frame with detected rims drawn,
    #               at most 640 px wide, for the record
    #   seconds:    float, wall time of this call

nav.sighting_image(pose_true) -> dict
    # One drive frame (every Settings.sighting_spacing_m). Renders, detects
    # rims, does NOT correct the belief. Returns rims, sightings, thumb
    # (may be None), seconds. A sighting is one rim that matches no
    # crater_map crater:
    #   {x, y, d, sigma_xy, sigma_d, n_points}  in the believed world frame

nav.estimate() -> (x, y, r95)
    # Belief mean and its 95th-percentile radial bound, metres.
```

The camera faces where the body faces. During a fix the Scout crabs round
the half circle with its body turned to the landmark (the wheels steer
freely, docs/spec.md "Kept simple"), so `pose_true` heading points at the
landmark.

## The run record

Written by `sim/record.py`, under `DATA/runs/<run_id>/`:

- `record.json`: settings, world draws, scouts, sorties, events, finds,
  crater map. Event types and fields are listed in `sim/record.py`.
  `world_draws.drift_dir_deg` maps each sortie id to the direction of its
  odometry bias (A24 Eqs. 4-6), degrees from +x, drawn from the world seed
  in the order sorties start. Each sortie summary holds `slip` (the true
  drift rate, odometry bias per metre driven), `drift_dir_deg` and
  `drift_sum_m` (odometry minus truth summed over the sortie, x and y).
- `poses_<sortie_id>.npy`: float32 rows, columns in `record.json`
  `pose_columns`.
- `frames/<sortie_id>/<k>.jpg`: each fix image's thumb, numbered by the
  `frame` field of its `fix_image` event.

- `readings_<sortie_id>.npy`: float32 rows, columns in `reading_columns`.
- `view/ground.jpg`, `view/view.json`: written by `sim/webprep.py` for
  Mission Control (ground image and extent, true craters, crater map at
  the start, ice, dock). `sim.sortie` and `sim.campaign` write them.

Each sortie summary's `outcome` is one of: `home` (back within
`dock_find_m` of the true dock), `lost` (back at the believed dock, further
than that from the true one), `stuck` (no route, or no way over the last
stretch to the believed dock; a `stuck` event says why), `flat` (the
battery emptied on the way; a `flat` event holds where the Scout stopped
and its distance from the true dock), or `off_ground` (the true Scout
reached the edge of the simulated ground, where the sortie ends; an
`off_ground` event holds where). A Scout ending `lost`, `stuck`, `flat` or
`off_ground` flies no later sortie.

`truth.json` and `look/<sortie_id>_truth.txt`, written by `sim/truth.py`
after every run: what truly happened in each sortie (position error and
where it first passed 10 m and `dock_find_m`, fix images with the
landmark truly in reach, how often the truth lay inside the 95% bound)
and a `bugs` list. A run with a bug is not to be used.

`sim/campaign.py` adds dock events (`dock`, `crater_added`,
`find_assigned`) with `sortie` set to the sortie just home, and the
sortie summaries carry `blocks` (lane range surveyed per block).

Three readers, one record: `sim/look.py` (pictures), `sim/rules.py` (the
rule check, written to `look/<sortie>_rules.txt`) and Mission Control's
run viewer (`web/run.html`, served by `python web/serve.py 8071`, which
maps `/runs/` to `DATA/runs`).
