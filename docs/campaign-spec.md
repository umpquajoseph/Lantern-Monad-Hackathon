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

## The workflow (approved in chat on 5 Dec 2026)

This is the workflow the paper proposes and Lantern runs. Where it and
an older note disagree, this section wins.

**Navigation, each Scout**
- Between fixes: wheel odometry for distance, a star tracker and inertial
  unit for heading. Heading is taken as exact; the star tracker is not
  simulated (VIPER's flew with arcsecond accuracy, VIPER LSIC 2024).
- Hazards: the lidar, everywhere. Rocks, crater interiors, steep slopes.
- Position fixes: due by distance driven, at the draft's Table 1 spacing.
  The Scout drives a half circle 10 m outside a landmark crater (7.5 to
  20 m across) chosen when the route is planned, and takes images every
  10 m along it while driving. No stops: an exposure of ground 20 m out
  takes about 0.04 s (sim/settings.py fix_exposure_stop_s).
- The filter corrects only on a fix's images, against its landmark.

**Camera**
- On the real Scout the camera is always on. It logs every crater rim it
  sees that the map lacks.
- Lantern renders a frame only when a real crater lies within 25 m and in
  view, to save compute. Every crater an always-on camera would see is
  still seen. Stated limit: false crater sightings from empty frames are
  not modelled.
- The camera is not used for hazards in Lantern, for the same compute
  reason. The paper says the camera could do this.

**The campaign: 1 to 5 Scouts, one dock on the crater rim**
1. Map. Sorties leave the dock, survey and return. A Scout turns back
   when its battery reaches what it needs to get home plus the 25%
   reserve. At the dock, crater sightings from all Scouts are merged; a
   crater joins the shared map when two independent sightings agree.
   Later sorties navigate on the better map.
2. Discover. The ice sensor reads every 5 m. Each reading carries the
   Scout's estimated position and its 95th-percentile error. A strong
   reading becomes a candidate find.
3. Corroborate. A different Scout, on a later sortie, searches around
   the find, out to a radius set by both Scouts' errors combined. A
   matching reading confirms it; none rejects it.
4. Drill only confirmed finds.
5. Site choice. Target craters are ranked partly by how many mapped
   craters they hold, since fixes need landmarks.

**What is new against ShadowNav.** ShadowNav is a positioning method,
tested on one rover over about 1 km past two or three landmarks on a
fixed map (Atha et al. 2024). The paper adds a crater map that improves
each sortie and is shared between Scouts, a second Scout confirming a
find before drilling, crater count as a site criterion, and the method
under real operations: 7 km sorties, battery limits, several Scouts.
Lantern tests all of it at scale.
