# Assumptions in the camera runs

This lists every number in the sim that can change a camera run's results
and that the code marks as assumed or gives no source for. It was built by
reading every named setting in `sim/settings.py` and every constant at the
top of the sim's code files, along with the comment the code gives for each.
A number counts as sourced here when the code cites a source for it. The
cited pages were not re-read against the papers in this pass.

## Assumed, and they change results

### The lidar

No source gives this rover a lidar; the brief names stereo cameras only.
The lidar builds the hazard map every Scout plans and drives on, so all of
the following decide where Scouts go and where they get stuck.

- The lidar sits on the mast, 0.25 m to the right of the camera.
- It sees 120 degrees across, in steps of half a degree.
- It has 40 beams, aimed from 2 to 35 degrees below level.
- It measures from 1 m out to 30 m, with 2 cm of random error.
- It judges hazards from 2 to 25 m ahead and 15 m to each side, on a 0.5 m grid.
- Ground 0.35 m lower than the ring 3 m around it counts as inside a crater.
- A dip can be judged only with at least two complete mirrored pairs of cells in that ring.
- It detects no rocks, and the ground has none.
- A cell needs at least 3 returns before it is judged. The code gives no source or label for this number.

Two lidar numbers come from GESTALT, the rover navigation software in
Goldberg 2002. One is the minimum share of a cell that must hold data. The
other is that a cell is forgotten after 2,000 scans. How each is applied
here is the code's own reading, marked assumed.

### Driving

- The rover moves in 2 m steps.
- It turns at most 20 degrees per step while driving, which is a turn about 5.7 m across. This is the limit that makes the position checks loop.
- It steers toward a point 6 m ahead on its local plan, and tries headings 2.5 degrees apart.
- It turns in place only when its target is more than 110 degrees off its heading.
- It turns in place 30 degrees when no heading is clear, and 60 degrees when it is stuck.
- It turns in place at 5 degrees per second. This sets the time and energy turning costs.
- Crossing crater ground costs 1 plus 4 times the crater's share of a cell.
- A 2 m planning cell is closed once 1% of it is too steep.
- It steers for the route point four points ahead, about 16 m.
- Its local route search stops after 3,000 cells.
- It stays 15 m inside the edge of its map.
- When its own map closes every way out, it drives back over the last 50 m of its own track. The check for this looks at a box 30 m on each side.
- It has reached a route point once its estimate is within 1 m of it.
- It skips a route point after 40 steps without getting 0.5 m closer.
- A goal on no-go ground counts as reached from 2 m away.
- A Scout whose battery runs flat after it has stayed within 10 m of one spot for an hour is recorded as stuck, not as out of energy.
- The rover's footprint is square, so its length equals the brief's 1.55 m width.
- The rover's half width, 0.83 m, is taken from the sim's own 3D model.

### Position checks

The method comes from ShadowNav and is sourced. The Scout drives a half
circle round a crater 7.5 to 20 m across and stops every 10 m for a
one-minute exposure. Checks are spaced about 79 m apart. That spacing comes
from the draft's Table 1: a 10 m limit at the drill site, the poor-case
error in ShadowNav's 2023 paper, and 2% drift. The rules for choosing when
and where to check are assumed:

- The landmark crater must lie within 40 m of the route.
- A check may start up to 40 m before it falls due.
- Checks are at least 20 m apart. This is also the shortest spacing allowed.
- The photo stops are 10 m outside the crater's rim. ShadowNav gives 7 to 13 m, so this sits inside its range.
- After the half circle, the route on to the goal may be at most 1.5 times the straight line, plus 10 m.
- At most 10 checks are planned on one leg of the route.

### Navigation error

- The odometer adds random distance error of 0.5% of each step, on top of the sourced 1 to 4% drift.
- It adds random heading error of 0.0005 radians per step.
- The direction of the drift's bias is assumed.
- The starting map's crater positions are off by 2 m, one standard deviation on each axis, and their sizes by 2 m. The code says no source gives this error.
- The orbital map's pixel is 2 m. This lies inside the 0.5 to 5 m that ShadowNav's 2023 paper gives.
- Up to a fifth of the craters the orbital map should show are missing from it, between 0 and 20% per world.
- The dock's true position is off by 0.5 to 5 m, and the Scouts believe their 95% error there is 6 m.
- The filter compares each rim point with the 6 nearest mapped craters.

### What the camera sees

The rig's resolution, field of view and stereo baseline come from ShadowNav.
So do the lamp 0.2 m below the camera and the stereo depth error and gaps
at each range. The 1.6 m mast comes from the brief. The following are
assumed:

- The image is rendered at 640 by 480 pixels, not the rig's 5,120 by 3,840.
- The camera points 15 degrees below level.
- The lamp points along the camera. It is at full brightness within 15 degrees of its axis and gives no light beyond 32 degrees.
- Exposure is set so flat ground 5 m ahead renders at 55% grey.
- The sensor holds 6,000 electrons at full white and has 2 electrons of read noise.
- Gaps in the stereo depth fall on single pixels independently.
- A shadow edge counts as a rim only when the ground just beyond it is 25 grey levels darker and 0.15 m farther away.
- Edge pieces shorter than 25 pixels are dropped, and at most 80 rim points are kept per frame.
- Rims are used only between 3 and 20 m away.
- The ground just beyond a rim is searched from 0.2 to 2.5 m past it, and needs at least 5 stereo points.
- Broken pieces of one rim are joined across gaps of up to 5 pixels.
- ShadowNav's 2024 contour test runs first and its 2023 far-side test second. Neither paper runs both, so the order is assumed.
- All the fine surface texture the camera sees is assumed. The code says no source measures this site at centimetre scale.

### The ground

- Each run's ground holds only craters 7.5 to 20 m across, on top of the LOLA relief. That is the range ShadowNav detects reliably, used here as the range of craters that exist. Craters smaller than 7.5 m appear only as surface roughness.
- Craters are placed at random positions, evenly spread.
- Each crater's depth ratio varies by 10% around ShadowNav's measured ratios.
- A rim stands 20% of the crater's depth above the surrounding ground.
- Thrown-out material around a crater reaches 3 crater radii.
- The LOLA map is smoothed by one pixel before it is sampled finer.
- The roughness covers only features smaller than 10 m.
- No crater rim comes within 10 m of the dock.
- There are no rocks. The code states this as a limit, not as a finding.

### Shared map and cross-checks

- A new crater is added to the shared map after 2 sightings.
- Two sightings are the same crater when their centres are within 3 m and their sizes within 30%.
- A sighting needs 12 rim points, and its circle fit may be off by at most 0.5 m on average.
- A sighting's position error is taken as 1 m, and its size error as 20%.
- A crater pass ends after 3 steps with no matched rim, or after 25 steps.
- A map crater more than 3 m from the real one counts as a bad entry. This affects only the scoring.
- A rim point is labelled as matching a crater when it is within 1 m of that crater's edge. This affects only the labels.

### Ice

- Each site has 3 to 12 hidden deposits, each 3 to 12 m in radius.
- Each deposit fades out like a bell curve and equals the 1 wt% find threshold at its radius. The code gives no source or label for this shape.
- Deposits are spread at random over shadowed floor that is under 15 degrees and within 3 km driving of the dock.
- A reading is taken every 5 m while driving, with no stop.
- The sensor reads the ground within 1 m of the rover.
- Survey lanes are 20 m apart, planned in 200 m pieces, and lie within 3 km of the descent's end.
- A search reads on a 4 m grid, over a circle whose radius is both Scouts' combined 95% errors plus the sensor's reach.
- A find is checked only when the two Scouts' combined error is 6 m or less.
- A reading within 25 m of a known find adds to that find.
- A Scout runs at most 4 searches per sortie.

The sensor's noise comes from VIPER's neutron spectrometer. The 0.13 wt%
hydrogen background comes from LEND orbital data. The 5.6 wt% top
concentration comes from LCROSS through the brief. The 1 wt% find threshold
comes from the brief, which itself calls it assumed.

### Power

The average power over a sortie, 205 W, comes from the draft. How that
power splits between activities is assumed: 150 W extra while driving,
60 W always on, and 300 W extra while drilling, all scaled to meet the
205 W average. Each drill takes 1 hour.

### The campaign

- The camera, the lamp and the neutron sensor each fail on 1% of sorties.
- A Scout is out of service for 24 hours after a part is swapped.
- There is one loss of contact with Earth per month. Its length, up to 11 days, comes from the brief.

## Assumed, but camera runs do not read them

The following serve only the older "sampled" mode, where position error is
drawn from ShadowNav's tables. The camera sortie replaces the code that
reads them. This was found from which parts of the code the camera sortie
replaces, not by tracing every call.

- The false-match model: its base rate and its rate per missing crater.
- The fix range of 20 m and the 2-crater minimum.
- The error-bound model, the 30 m navigation limit and the 20-rim window.
- The starting share of missing craters, the drift-direction mode and the heading drift.
- The one-hour check interval.

The camera's own stereo obstacle detector is never called in a camera run;
the lidar alone finds hazards.

## Display, speed and logging only

Every other assumed number sets how frames are drawn in Mission Control,
how fast the code runs, or how much is logged, and does not change results.
Examples are the chase camera, the colours, the mesh tiling and the record
spacing.

## Conflicts found while reading

- The roughness spectral slope is labelled assumed in `sim/terrain.py`, while the roughness setting in `sim/settings.py` cites Barker 2021 for it.
- The filter's starting uncertainty of 1 m follows ShadowNav 2023 section 1, while the same paper's section 6B ran with 3 m. The code notes this.
