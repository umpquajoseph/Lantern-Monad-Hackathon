# Lantern spec

This is the top-level spec. It replaces `docs/campaign-spec.md`, and where
any other document disagrees, this one wins.

Lantern simulates the rover workflow proposed in section 4 of the team's
paper (`docs/paper/area3-navigation-draft.docx`). Its scope is the paper's:
anything the paper does not propose is not modelled. A part is modelled in
detail only if a number in the paper depends on it.

## The workflow

One dock and 1 to 5 identical Scouts. Each Scout drives where it believes
it is, so its position error changes what its camera and lidar see.

1. **Leave the dock.** The Scout starts from the dock's position on the
   orbital map. That position carries a registration error, shared by
   every Scout and every sortie.
2. **Drive.** Routes are planned on the shared crater map, with what the
   lidar has recently seen near the Scout laid over it: every route, the
   links between survey lanes and the half circles of fixes. The lidar keeps
   the Scout off ground steeper than 15° and out of crater interiors. A
   hazard it has seen, or ground it refused, is held until the Scout has
   driven the give-up distance below beyond it, so a route is not planned
   back through it before the route is given up. When the planner finds no
   path from where the Scout is, the Scout turns in place and scans all
   round, then plans once more. With still no path, it drops the held
   hazards and refusals those scans did not see again, and plans a last
   time before it gives up: held hazards age with driving, so a Scout
   they close in would otherwise never be let out.
   Headway is measured along the route as planned, to the furthest point
   reached. A route on which the Scout gains no headway over a named
   distance of driving, or over a named number of fixes in a row (both
   marked `assumed`), is given up. A survey resumes at the lane after the
   furthest lane reached. A route to a block or home is planned again once
   from the map, then given up.
3. **Dead reckoning.** Between fixes, wheel odometry gives distance with 2%
   drift. A star tracker and inertial unit give heading, taken as exact.
   The true drift is ShadowNav's (A24 "Motion Model", Eqs. 4-6): each
   step's odometry is the true step plus a bias of the drift rate times
   the step, in one direction drawn per sortie, plus zero-mean noise of
   variance the bias's size per axis. The error grows with distance
   driven, about 10 m after 500 m at 2% (C23 sec. 1, draft 4.1), and does
   not cancel on the way home. The Scout plans and filters with 2%.
4. **Position fixes.** The paper's Table 1 spacing is the most a Scout
   drives between fixes. Any stretch of route that passes a mapped
   landmark crater 7.5 to 20 m across, 10 m outside its rim, is a fix:
   the camera takes an image every 10 m along it without stopping.
   Lantern renders each lamp-lit view, detects the crater rims in it,
   and updates ShadowNav's particle filter against the landmark. The
   filter corrects only on these images. Routes, survey lanes included,
   are planned to pass landmarks where that costs little. If the
   distance since the last fix reaches the spacing with no landmark
   passed, the Scout leaves its route for the cheapest landmark ahead on
   it, one the route still closes on from where the Scout is. It drives a
   half circle 10 m outside the rim, then rejoins the route at the point
   nearest where the half circle ends, no earlier than where the route
   passes the landmark, so the fix leaves it further along its route.
   With no landmark ahead in reach, it takes the cheapest landmark behind
   it and returns to the route where it left, but not again until it has
   gone on the spacing along its route; until then it drives on and fixes
   late at the first landmark in reach. A landmark is taken for a half
   circle only when its whole circle is clear of ground the map holds
   no-go (other craters, steep ground), since a fix that sees no rim
   completes it. If no rim is seen, it completes the circle once. If that sees none either, it fixes at the next
   landmark. A landmark whose drive back from the Scout is itself the
   spacing or more is skipped. How much of a landmark a pass must see to
   count is a named parameter marked `assumed`.
5. **Crater sightings.** The camera runs throughout the sortie and logs
   every rim the map lacks, with its estimated position and size.
6. **Ice readings.** The neutron spectrometer reads every 5 m. Each reading
   stores the Scout's estimated position and 95th-percentile position
   bound. A reading over the threshold is a candidate find.
7. **Turn home.** The sortie the paper proposes is a 1.5 km descent, a
   4 km survey and the return, about 7 km. The Scout turns home once it has
   driven 5.5 km since leaving the dock, by its odometer, or earlier when its
   battery holds just the energy to reach the dock plus a 25% reserve. A
   Scout whose battery empties stops where it is. A sortie also ends where
   the true Scout would come within 20 m of the edge of the simulated
   ground (outcome `edge`), since the sim holds no ground beyond.
8. **Map refinement.** At the dock, crater sightings from all Scouts are
   merged. A crater joins the shared map when two independent sightings
   agree. Later sorties plan and navigate on the improved map.
9. **Checks and drilling.** Each candidate find is assigned to a different
   Scout. A sortie carries out its assigned checks and drilling before it
   surveys new ground. The checking Scout searches out to a radius set by
   both Scouts' bounds combined, and the radius is never capped. The first
   strong reading confirms the find. A search of the whole radius with no
   strong reading rejects it. A search the battery rule ends early leaves
   the find open. Only confirmed finds are drilled.

## Rules on trial

Approved in chat on 18 Dec 2026 as things being tested, not yet part of
the workflow above. Each is a change to step 4's choice of landmark, made
with only what the Scout's orbital map holds. The paper reports each as a
design choice, with how many landmarks it removes at each crater density.

- **Clear circle.** A crater is a landmark only when the circle the Scout
  drives round it is clear of other mapped craters and no-go ground. On
  crowded ground a blocked circle sent the Scout wandering about 200 m a
  fix.
- **High side: tested, not adopted.** The Scout would drive its half
  circle on the side from which its map shows the near rim hiding enough
  of the bowl for the camera's leading-edge range jump, and a crater with
  no such side would not be a landmark. On the Scout's map it removed 0 to
  3 landmarks a world and moved no half circle: a planar slope leaves
  every sight line over a rim unchanged, and the 5 m map is close to
  planar at crater scale. On the true ground the uphill landmark it was
  meant for still hid 5 to 6.5 m of its bowl from the mast.

Approved in chat on 21 Dec 2026 as an innovation to test, off by default:

- **Every crater in view** (`fix_scoring=all_craters`,
  `sim/camera/joint.py`). A24 scores an image against its one planned
  landmark and takes that landmark's mapped position as exact. Here every
  camera frame, drive frames included, is scored against every mapped
  crater near the Scout, and the Scout's position and the crater map are
  corrected together.
  - *In view:* a rim piece is compared with each crater whose near side
    could lie there given the current uncertainty. Pieces beyond 15 m, or
    unlikely to be a real rim by their size and range, are left out
    (odds fitted on world seed 1, checked on seed 2:
    `bench/camera/rim_pieces.py`).
  - *Map error:* a crater enters at its mapped position with the map's own
    error. Repeated looks sharpen it; several craters average theirs.
  - *Craters the map lacks:* each piece may also be an unmapped crater,
    which then serves as a landmark, or a false rim, which moves nothing.
    Several readings are kept open until later frames settle them.
  - *Drift:* the filter infers the wheel drift from the fixes and forgets
    it over 200 m of driving (assumed). A24's fixed drift direction is not
    relied on.
  - *Fix spacing:* unchanged. Drive frames correct the position but do not
    count as fixes, so the Scout drives the same half circles as before.
- **Wide look** (`fix_wide_deg`, needs every crater in view). At each
  image spot of a fix the Scout also turns the camera to either side and
  scores those frames too. With 50° either side the three frames show 160°
  where one shows 60°, so a Scout whose belief points the camera beside its
  landmark still sees it, and more craters tie each fix to the map. The
  angle is `assumed`. The turn costs no energy or time in the simulation.

Not yet approved, off by default. It changes how step 5 estimates a crater,
not what the workflow does with it:

- **Crater sightings from the filter** (`sighting_source=filter`, needs
  every crater in view). By default each frame's rims are fitted on their
  own. Here the Scout reports the unmapped craters its filter placed over
  the whole drive, once per crater, at the end of the sortie. A crater is
  reported when its centre is known to within 3 m at 95% (the distance
  within which two sightings agree, `assumed`). The merge rule of step 8 is
  unchanged.

Approved in chat on 22 Dec 2026 as a test, off by default:

- **Fixes in time** (`fix_due_at=image`). By step 4 the Scout sets off for
  a landmark once it has driven the spacing, so the drive out to it comes
  on top. Here it leaves its route at the last point from which that drive
  still brings the first image by the spacing. If no landmark can be
  reached by then, it leaves where the first image comes soonest, and that
  fix is late.
- **A second Scout checks a reported crater** (`corroborate`, needs crater
  sightings from the filter). Step 8 already asks for two independent
  sightings; here the second one is sought, as step 9 seeks a second
  reading of an ice find.
  - *Report:* a Scout that comes home reports each crater the map lacks
    whose centre it knows to within 6 m at 95%, matched in two rim pieces
    or more (both `assumed`).
  - *Check:* the dock hands the report to a different Scout. Where that
    Scout's route comes near, it drives a half circle 10 m outside the
    reported rim, facing the crater, on the side its map shows clearer. At
    least 70% of that half circle must be off no-go ground (`assumed`).
    The Scout checks only while its own 95% position bound is within the
    6 m of a report. Its position filter is not told of the report, so its
    own sighting stays independent.
  - *Agreement:* the crater joins the map when the two sightings agree
    within their combined 95% bounds and their weighted mean is known to
    3 m at 95%. A crater the second Scout drove round (at least 70% of
    the half circle) and did not see is dropped.
  - *Cost:* at most 120 m of extra driving a check and 350 m a sortie
    (both `assumed`), only on the way out and in the survey, and only when
    the check ends before a fix falls due. The Scout still turns home at
    the sortie's length, so checks take from the survey and do not
    lengthen the sortie.

Not yet approved, off by default:

- **A fit that settles** (`joint_fit_settled`, needs every crater in view).
  A correction to the arithmetic, not a new behaviour. The filter fits each
  rim to each nearby crater in steps. By default it stops after four and
  reads the misfit off its last straight-line approximation. For a crater
  far from where the Scout believes it is, that can be far too small, and a
  wrong crater is then trusted. Here the steps run until they settle and
  the misfit is computed at that point. It is a switch only so that earlier
  runs repeat.
- **The lidar finds position too** (`lidar_nav`, needs every crater in
  view, `sim/camera/lidar_rims.py`). The Scout already carries a forward
  lidar for hazards. Here crater rims in its scans correct the position as
  rims in camera frames do. The lamp and stereo limit the camera to rims
  within 15 m and 30° of straight ahead. The lidar needs no light and sees
  60° to either side.
  - *Scan:* the geometry of JPL's lidar study (Matthies 2022, Table II):
    0.333° between beams, 1.5 m up, tilted 23° down. Beams are traced over
    the true ground with its fine texture, so a rim hides what lies behind
    it. Range noise is 3 cm (`assumed`).
  - *Rim:* where the range along one bearing jumps past a near edge, the
    edge is marked, the cue A24 takes from stereo. Joined marks within 20 m
    are a rim piece. Its odds of being a real crater and its errors were
    fitted on world seed 1 and checked on seeds 2 and 3
    (`bench/camera/lidar_pieces.py`).
  - *Rocks:* the ground has none, so a separate check puts rocks in the
    lidar's view (`lidar_nav_rocks`, up to 0.6 m across). At the display's
    assumed count and at ten times it, about 0.5% of the ground covered,
    pieces given odds of 0.8 or more are still real 89 to 98% of the time.
    In the Chang'E-5 region about 90% of the ground has under 1% rock cover
    (Wu 2018, doi 10.1029/2018JE005820). No figure for a shadowed polar
    crater was found.
  - *When:* every 10 m of driving, on the way to a landmark too, and at each
    fix image.
  - *Unchanged:* the fix spacing, the half circles and the route. A scan
    while driving corrects the position but does not count as a fix.
  - *All-round* (`lidar_nav_hfov_deg=360`): a lidar that turns through the
    full circle, mounted clear of the body. This is different hardware from
    the forward lidar.

## What Lantern produces

- **Figure 1a.** Probability of returning with the reserve, and
  95th-percentile drill-site error, against crater density for each fix
  spacing. It gives the lowest crater density at which each spacing keeps
  the Scouts from getting lost.
- **Figure 1b.** False-match rate and fixes per sortie against sortie
  number, with and without map refinement.
- **Section 4.5 numbers.** Probability of returning with the reserve,
  95th-percentile position error at finds and drill sites, fixes per
  sortie, share of finds confirmed, and growth of the shared crater map.

Runs are seeded batches that sweep fix spacing, crater density, 1 to 5
Scouts, and map refinement on or off.

## Built in full

- **Camera fixes:** rendering, rim detection and the particle filter. Both
  figures come from them.
- **Terrain**, as approved in `docs/terrain/position.md`.
- **Position drift** between fixes.
- **The shared crater map** and its merge rule.

## Kept simple

- **Driving:** straight segments at top speed. The wheels steer freely, as
  VIPER's do.
- **Energy:** a constant draw for each activity.
- **Lidar:** a slope and crater check on the true ground ahead.
- **Ice:** simple deposits and readings.

Where the paper is silent but the sim needs a value, `sim/settings.py`
holds one value marked `assumed`. This covers the survey pattern, deposit
size, the reading threshold, the dock's registration error, and when two
sightings agree.

## Cut

These are not in the paper, so they are not modelled:

- part faults and swaps
- communication gaps and data storage
- a sortie clock, and the time spent drilling
- caps on checks or drills per sortie
- stuck-rover and retrace rules
- rocks, which the paper leaves out for now (its open item 23)

## Seeing a run

Every run writes images an agent can open: a path plot of each sortie,
showing the true and believed tracks, fixes and finds, and the camera
frames of each fix. Mission Control replays the run for people.
