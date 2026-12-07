# Lantern spec

17 Nov 2026. Approved in chat on 17 Nov 2026. This replaces every earlier
version of this file. The 16 Nov versions (`d2be7f9`, `9fa39e4`, `f1aed12`)
are history only: do not build from them. Formats live in
`docs/handoffs.md`, "Campaign simulator". Constants live in
`sim/settings.py`, each with its source or marked `assumed`.

## Intent, in the product owner's words

"upgrade hackathon's lantern to what our paper proposes, which is a
fundamental workflow for these rovers to map, corroborate, and discover
resources. It's not entirely specific to PROSPECT because im sure we'll
change our paper over time, but its a good start"

## What stays

The hackathon's Lantern: Mission Control as the main page, its views and its
look. The chain, Monad and agency parts go.

## What changes: the rovers run the paper's workflow

1. **Map.** Rovers leave a base, find their way, and add what they see to a
   shared map. Each later trip navigates on a better map.
2. **Discover.** A rover's sensor flags a possible resource. The rover logs
   it with where it thinks it is and how unsure that position is.
3. **Corroborate.** A second rover goes to that spot and checks it. The find
   is confirmed or rejected.

## Not tied to one mission

The workflow is kept apart from the mission's numbers. PROSPECT is the first
set of numbers: 1 to 5 Scouts, one dock, battery limits, an ice sensor and a
drill. When the paper changes, the numbers change and the workflow stays.

## Two decisions (approved 17 Nov 2026)

- **Rovers navigate by their live camera.** Each step renders the lamp-lit
  view, detects crater rims and updates the particle filter. Nothing is drawn
  from a table of published errors.
- **Lantern produces the paper's numbers** from many seeded runs. This
  overrides the 16 Nov area 3 draft, which says Lantern "is not a source
  of performance figures" (sec. 4.6) and that it "is never a source of
  numbers" (future-work preamble). The product owner has said the sim's
  results go in the paper; read those two lines as out of date.

## Done when

1. One run plays end to end in Mission Control: the map grows, a rover
   discovers a find, and a second rover checks it, whatever the verdict.
2. A batch of runs gives the numbers the paper quotes, each traceable to the
   runs it came from.

If the workflow cannot complete under honest settings, that is a result for
the paper. Report it. Do not hide it by tuning.

## What the simulation is for (product owner, 17 Nov 2026)

"this is not about forcing rovers to come home but developing a wholistic
and realistic simulation according to our papers proposed workflow, and if
workers cant come home, then fine shadownav isnt accurate enough."

So a change is right when it makes the simulation more faithful to the
paper's workflow or to the real Moon: a bug fixed, a value given a source.
A change is wrong when its purpose is a better outcome. Model only what
the paper proposes: an aid the paper does not propose is not added to
rescue Scouts.

## The workflow (approved in chat on 6 Dec 2026)

This is the workflow the paper proposes and Lantern runs. It replaces the
5 Dec version. Each rule says what a Scout does and when, so the code can
be checked against it line by line. Anything a Scout does that no rule
here covers is a gap to bring to Joseph, not a choice to make.

**On a sortie**
1. The Scout leaves the dock. Its starting position is the dock's
   registered position on the orbital map.
2. It drives a route planned on the shared crater map. The lidar stops it
   or sends it around rocks, crater interiors and steep slopes, everywhere.
3. Between fixes: wheel odometry for distance, a star tracker and inertial
   unit for heading. Heading is taken as exact; the star tracker is not
   simulated (VIPER's flew with arcsecond accuracy, VIPER LSIC 2024).
4. Position fixes are due by distance driven, at the draft's Table 1
   spacing. The Scout drives a half circle 10 m outside a landmark crater
   (7.5 to 20 m across) chosen when the route is planned, and takes images
   every 10 m along it while driving. No stops: an exposure of ground 20 m
   out takes about 0.04 s (sim/settings.py fix_exposure_stop_s). The
   filter corrects only on a fix's images, against its landmark.
   A fix that sees no rim: the Scout drives the rest of the circle once.
   If that sees none either, it fixes at the next landmark on its route.
5. The camera is always on. It logs every crater rim it sees that the map
   lacks.
6. The ice sensor reads every 5 m. Each reading carries the Scout's
   estimated position and its 95th-percentile error. A strong reading
   becomes a candidate find.
7. The Scout turns home when its battery holds what it needs to reach the
   dock plus the 25% reserve.

**At the dock**
8. Crater sightings from all Scouts are merged. A crater joins the shared
   map when two independent sightings agree. Later sorties navigate on
   the better map.
9. Each open find is assigned to a different Scout, for a later sortie.

**Checking and drilling**
10. The checking Scout searches around the find, out to a radius set by
    both Scouts' errors combined. The first strong reading inside that
    radius confirms the find, and the search ends there. A search that
    covers the whole radius with no strong reading rejects it. A search
    the battery rule ends early leaves the find open for a later sortie.
    The radius
    is never capped: how large it grows is a result, the measure of
    whether ShadowNav's fixes hold position well enough.
11. Only confirmed finds are drilled.

**Site choice**
12. Target craters are ranked partly by how many mapped craters they
    hold, since fixes need landmarks.

**Behaviours the rules leave open, kept as they stand (6 Dec 2026)**
- A Scout also turns home when the 22 h sortie limit would be passed
  (brief p.6), not only on battery.
- A camera or lamp fault sends the Scout home; a spectrometer fault stops
  its readings and drops its checks. Each fails with an assumed 1% chance
  per sortie; a swap costs 24 h at the dock.
- The survey is east-west lanes 20 m apart, nearest first, 4 km of survey
  per sortie (brief p.6).
- A sortie takes at most 4 checks, nearest the floor entry first.
- A strong reading within 25 m of a known find counts as that find.
- The checking Scout drills a confirmed find on the same sortie, at the
  two readings' positions averaged by their bounds: at most 2 drills per
  sortie (brief p.6), 1 h each.
- When a fix is due and no landmark lies near the route, the fix is taken
  late at the next one. The route does not bend to find one.
- A landmark is used only if at least half its observation points are on
  open ground in the Scout's map.
- A waypoint the lidar keeps the Scout from reaching (about 40 steps with
  no progress) is given up; a boxed-in Scout retraces its own track.
- A Scout finds the dock when the dock lies within its own error bound
  plus how far it sees the lit dock; its error then resets.
- Two crater sightings agree within 3 m and 30% in size; sightings that
  share one fix count as one.
- A spent survey allowance or the clock drops the remaining checks; their
  finds stay open.

**Camera, in Lantern**
- Lantern renders a frame only when a real crater lies within 25 m and in
  view, to save compute. Every crater an always-on camera would see is
  still seen. Stated limit: false crater sightings from empty frames are
  not modelled.
- The real camera could also detect hazards. Lantern leaves hazards to the
  lidar alone, for compute time. The paper states this as a limit.

**What is new against ShadowNav.** ShadowNav is a positioning method,
tested on one rover over about 1 km past two or three landmarks on a
fixed map (Atha et al. 2024). The paper adds a crater map that improves
each sortie and is shared between Scouts, a second Scout confirming a
find before drilling, crater count as a site criterion, and the method
under real operations: 7 km sorties, battery limits, several Scouts.
Lantern tests all of it in closed loop: each Scout drives where its own
estimate says it is, so its errors change what its camera and lidar see,
and its battery decides when it turns home.
