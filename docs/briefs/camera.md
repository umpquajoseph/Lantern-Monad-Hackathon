# Brief: the camera fix (handle `camera`)

Branch `lantern-camera`, folder `C:\Monad-Hackathon-Project\.claude\worktrees\camera`.
Leader: `leader`. Mail rules: `ops/PROTOCOL.md`.

## What it is for

Lantern tests the paper's workflow (docs/spec.md) in closed loop: a Scout
drives where it believes it is, and only camera fixes on lunar craters keep
that belief honest. Your part is the camera fix itself, built so the paper
can say Lantern *runs ShadowNav*, not an imitation of its error. Everything
the paper claims about fix spacing, false matches and map refinement rests
on it. Read docs/spec.md, then section 4 of the draft
(`docs/sources/area3-navigation-draft.txt` is the older text; the current
one is `docs/paper/build_area3.py`, 4.1 and 4.5).

## What to build

A package `sim/camera/` with `CameraNav`, the interface in
`docs/handoffs.md` ("Navigation: what the sortie calls"). Inside it:

1. **Render** the lamp-lit stereo view at a true pose, from the run ground
   (`sim/ground.py`) plus the camera texture of docs/terrain/position.md
   row 12 (`sim/terrain_display.py build_for_ground`). Camera and lamp
   geometry from `sim/settings.py` (A24 sec. IV). Reflectance: Hapke with
   the old-highland parameters already in `DisplayParams`.
2. **Detect crater rims** as ShadowNav does: Atha et al. 2024
   (`docs/sources/ShadowNav-Atha-2024.pdf`), image enhancement, stereo,
   discontinuities, contours, rims in the rover frame.
3. **The particle filter** of Cauligi et al. 2023 and A24 (Algorithm 2,
   Q-score, Algorithm 1), matching rims to the mapped craters in view.
   Craters missing from the map must be able to cause false matches, as in
   C23's traverse 1.
4. **Sightings**: rims that match no mapped crater become sightings with
   an estimated centre and a diameter from the partial rim, and their
   uncertainty. The paper notes ShadowNav never sized a crater from a
   partial rim; say how you do it and how well it works.

Write all of it fresh from the two papers. Do not read or copy the old
`sim/scene.py`, `sim/vision.py`, `sim/nav.py` or `sim/campaign_camera.py`
from other branches. Constants go in a new `CameraModel` dataclass at the
end of `sim/settings.py`, each with its source (section, table or page) or
marked `assumed`. Edit nothing else in `sim/settings.py`, and nothing
outside `sim/camera/` and `bench/camera/` except that dataclass; mail the
leader if you need a change elsewhere.

## Speed

A sortie takes about 700 drive frames (one every 10 m) and several hundred
fix frames. The last build spent 0.4 to 0.53 s a frame and a batch took
13 hours. The GPU is an RTX 4060 (8 GB) with CuPy 14 and Numba; 16 CPU
cores. Make each frame as fast as you can without changing what it
detects. In particular choose the render resolution: A24's camera is
5,120 x 3,840; show on sample frames what a lower resolution does to the
rims detected out to the range that matters, and pick the lowest that
loses nothing material. Report seconds per frame, split into render,
stereo, rims and filter.

## How you check it, and what your report must show

Agents before you called their work good and it was not. The leader will
open your pictures and rerun your commands before accepting anything. Your
report quotes numbers you printed and describes pictures you opened.

1. **Frames.** A contact sheet of fix frames on the development ground
   (`dev-s89_134e-w00001`), each with the detected rims drawn and the true
   and mapped crater rims projected in different colours. Include frames
   with no crater in view, and frames of an unmapped crater.
2. **Against ShadowNav's published numbers.** Rebuild C23's three
   traverse cases as closely as the sources allow (length, crater density,
   map with and without missing craters, 25 runs each) and print your
   final error mean and s.d. beside C23's: 1.68 +/- 0.70, 1.75 +/- 0.78,
   3.84 +/- 2.78 m (draft Table 1). Also compare rim detection with A24's
   own detection results. Do not tune toward these numbers; report the gap
   and what you think causes it.
3. **The filter on a map.** For a few fixes, a top-down picture: true
   pose, belief before and after (particles), the mapped and true craters,
   the rims as placed by the belief.
4. **Sightings.** For unmapped craters in view, the sighting's centre and
   diameter against the truth, as a table over many frames.
5. **Timing** as above.

Put scripts that make these in `bench/camera/` and their outputs in
`bench/camera/out/` (pictures downscaled so they open quickly).

## Where to stop

When `CameraNav` meets the interface and items 1 to 5 are in a report
mail, stop and wait for the leader. The leader wires it into the sortie.
Questions go in one `question` mail to `leader`. Commit and push to
`lantern-camera` early and often.
