<!-- Written by docs/paper/build_area3.py with area3-navigation-draft.docx. Edit that script, not this file. -->

> Reference draft for area 3, written with AI assistance on 16 Nov 2026 and revised on 24 Dec 2026 around Lantern's results. Under the team brief, no AI-written sentence enters the proposal: rewrite it in your own words and log this use in the team AI log. Highlighted text depends on an open item; the small number is that item in the future-work list on the final pages, which are not part of the draft.

# 4. Navigation and Autonomy in Permanent Shadow

Orbital neutron data locate polar hydrogen at a resolution of 10 to 20 km, whereas planning extraction requires resource maps finer than 100 m, confirmed by measurements on the ground [1]. The Scouts must therefore cover several kilometres of the floor of a permanently shadowed region (PSR) on each battery charge and tie every measurement to a known position. ShadowNav, developed at JPL, finds a rover's position in darkness by matching lamp-lit crater rims to an orbital map [2, 8]. Its authors tested it along fixed paths and left two questions open: whether it stays stable over long distances with its own estimate in the loop, and how it recovers from errors above 10 m [8].

We built a simulator, Lantern, to answer the first question for a complete sortie. At 2% odometry drift the published method brought none of 27 Scouts home. PROSPECT changes how the Scout uses the same images, and brought 20 of 27 home. With a camera facing to each side as well, 13 of 27 returned at 4% drift, where the forward camera alone returned 1. Around this method we build a workflow for a campaign from a single dock: (1) position fixes matched against the whole crater map, (2) a crater map refined over repeated sorties and shared between Scouts, (3) a resource map in which a second Scout confirms each find before it is drilled, and (4) the number of mapped craters as a criterion for selecting the target crater.

## 4.1 A Sortie

VIPER's wheels were designed to turn at 10 cm/s, but because each drive segment is planned by operators on Earth, its average speed over a mission day is about 0.8 cm/s [14, 20]. The Scouts instead operate in sorties, round trips from the charging dock on the crater rim into the PSR and back. A baseline sortie, consisting of a 1.5 km descent, a 4 km survey with drilling at two sites, and the return, covers about 7 km in 22 h. This is an average of <mark>8.8 cm/s</mark><sup>1</sup>, roughly eleven times VIPER's rate, and requires the Scouts to plan and execute their own drives. We baseline a top speed of <mark>15 cm/s</mark><sup>2</sup>.

A Scout leaves the dock and drives a planned route, avoiding hazards detected by its lidar. At fixed distances it takes a position fix on a landmark crater. Along the way it logs every crater rim missing from the map and reads its neutron spectrometer every 5 m. It turns back after 5.5 km, or earlier if its energy falls to the amount needed to reach the dock with a 25% reserve. At the dock, crater sightings from all Scouts are merged into the shared map, and each candidate deposit is assigned to a different Scout, which searches for it before surveying new ground. Only confirmed deposits are drilled.

Odometry, the Scout's running estimate of its position from its wheels, cameras and inertial sensors, drifts by about 2% of the distance travelled [2], or about 140 m over a sortie. Wheels alone can drift by 10% or more [18]. Heading comes from <mark>a star tracker and inertial measurement unit</mark><sup>5</sup>, which crater matching does not provide [2]. A lamp mounted below the stereo cameras casts a shadow beyond the near rim of each crater ahead, and the detected rims are matched to the orbital map. Each sortie starts from the dock, whose position is <mark>registered to the orbital map</mark><sup>15</sup>; any error in that registration is shared by every sortie and by every Scout. When a fix is due, the Scout drives a half circle 10 m outside a crater 7.5 to 20 m across, the size range ShadowNav detects reliably [8], and images it every 10 m <mark>without stopping</mark><sup>11</sup>. If no rim is detected, it completes the circle once, then fixes at the next landmark on its route.

We set the distance between fixes from ShadowNav's published accuracy. The error is modelled as *e*(*d*) = *e*<sub>fix</sub> + 0.02*d*, where *d* is the distance driven since the last fix and *e*<sub>fix</sub> the <mark>95th-percentile error after a fix</mark><sup>10</sup> [2]. A 10 m limit then requires a fix every 348 m, or every 80 m on the traverse where craters missing from the map caused false matches; <mark>a 5 m limit</mark><sup>4</sup> requires one every 108 m. This model assumes that every fix succeeds. Section 4.2 shows that at 2% drift this fails once a Scout steers by its own estimate, so we tested all three distances over whole sorties. With our method, driving the fixes took 37% of the distance driven at 80 m, 40% at 108 m and 19% at 348 m, and 22, 23 and 18 of 36 Scouts returned. The first two differ little in practice: the Scout must wait for the next landmark on its route, so a sortie started 28 and 26 half circles on average.

A forward lidar maps <mark>rocks</mark><sup>19</sup>, crater interiors and steep slopes ahead of the Scout. It guides driving and can also find position (Section 4.2). The mass, power, volume and data rates of the navigation sensors are given in the <mark>system budget</mark><sup>17</sup>. Although the battery holds 7.9 kWh, the dock's 3 h recharge at 1.5 kW supplies 4.5 kWh, which limits the average load to <mark>about 205 W</mark><sup>3</sup>. Contact with Earth may be lost for up to 11 days, about eight sortie cycles, during which the Scouts and dock store about 30 GB of data <mark>until it can be sent</mark><sup>18</sup>, and each Scout follows rules fixed before launch.

## 4.2 Keeping Position over a Whole Sortie

ShadowNav scores each image against one planned landmark and takes that landmark's mapped position as exact [8]. On a path that keeps the camera on the landmark, as in its authors' tests, this works: in 30 simulated replays of 7 km at 2% drift, our implementation never exceeded 20 m of error after a fix. A Scout has no such path. It places its half circle and aims its camera from its own estimate, so an error in position becomes an error in where it looks. In tests of a single half circle, a Scout that began 3 m off ended 1.3 m off, but one that began 10 m off ended 9.4 m off, and only 14% of the rim points it detected belonged to its landmark. The rest were matched to that landmark all the same. In complete sorties at 2% drift, all 27 Scouts passed 10 m of error, only 3 ever returned below 5 m, and none came home. A lost Scout does not know that it is lost: the filter's own 95% bound had a median of 8 m, while the error at the end had a median of 126 m.

PROSPECT's Scouts match every image against the whole crater map instead. NASA's LunarNav also matches craters to a whole map, but in daylight and without correcting it [23]. Each detected rim is compared with every mapped crater near the Scout, not only the planned landmark. Each mapped crater carries its own position error, which is corrected as the crater is seen again, so the Scout's position and its map improve together. Each rim may also belong to a crater the map lacks, or be a false detection; the Scout keeps up to 120 alternative matchings open until later images settle them. Images taken between fixes are used in the same way. This is simultaneous localization and mapping (SLAM) started from an orbital map rather than an empty one. Its parts are established in robotics [21, 22]; we have found no earlier use of it with lamp-lit crater rims, though ShadowNav's authors plan to study a related estimator [8]. It needs no added sensor, and <mark>its load on a flight computer has yet to be measured</mark><sup>17</sup>.

Figure 1 and Table 1 compare the methods over the same 108 sorties, on the same ground and with the same drift. The published method brought 18 Scouts home and map-wide matching 63. At 1% drift the published method still returned 18 of 27, including 16 of 18 on ground with at least 336 craters per km<sup>2</sup>. From 2% drift it returned none, whatever the crater density or the distance between fixes. Map-wide matching returned 27 of 27 at 1% drift, 20 at 2%, 15 at 3% and 1 at 4%. Of its 19 losses at 2% and 3%, 14 were on the sparsest ground and 4 of the others had fixes 348 m apart. Every Scout the published method returned, map-wide matching returned too. At 2% drift, 86% of fix images showed the planned landmark with map-wide matching, against 26% with the published method. The gain comes mostly from not getting lost: 43 of 108 Scouts never passed 10 m of error, against 14. 20 of the 65 that did still came home, but only 5 of the 50 that passed 20 m.

![Figure 1](figures/section4_fig1.png)

Figure 1. Simulated 7 km sorties, 27 per method at each drift rate. (a) True position error at 2% drift: each Scout (thin) and the median (thick), without side images. A Scout within 20 m of the dock is assumed to find it. (b) Scouts home with the 25% reserve, by method, with the number of Scouts above each bar.

|  | 1% drift | 2% drift | 3% drift | 4% drift |
| --- | --- | --- | --- | --- |
| 106 craters per km<sup>2</sup> | 2 → 9 → 9 | 0 → 3 → 4 | 0 → 1 → 1 | 0 → 0 → 0 |
| 336 craters per km<sup>2</sup> | 7 → 9 → 9 | 0 → 8 → 9 | 0 → 6 → 6 | 0 → 0 → 5 |
| 1,540 craters per km<sup>2</sup> | 9 → 9 → 9 | 0 → 9 → 9 | 0 → 8 → 9 | 0 → 1 → 8 |
| Fix every 80 m | 6 → 9 → 9 | 0 → 7 → 8 | 0 → 6 → 6 | 0 → 0 → 6 |
| Fix every 108 m | 6 → 9 → 9 | 0 → 8 → 8 | 0 → 6 → 6 | 0 → 0 → 3 |
| Fix every 348 m | 6 → 9 → 9 | 0 → 5 → 6 | 0 → 3 → 4 | 0 → 1 → 4 |

Table 1. Scouts home with the reserve out of 9, published method → map-wide matching → map-wide matching with side images. The upper rows pool the three fix distances, the lower rows the three crater densities (craters 10 m and larger).

| New crater fields | Position found with | Drift | Scouts home |
| --- | --- | --- | --- |
| Three fields | Forward camera | 2% | 22 of 24 |
| The same three | Forward camera | 3% | 12 of 24 |
| Six other fields | Forward camera | 3% | 10 of 24 |
| The same six | Forward camera and lidar | 3% | 22 of 24 |

Table 2. Separate sorties on crater fields not used in Table 1, all with map-wide matching, at 336 and 1,540 craters per km<sup>2</sup> and fixes every 80 or 108 m (Sections 4.2 and 4.5).

The published method does not fail because of the map error we assume. We place mapped craters with an error of 1.3 m (one standard deviation, per axis), from the scatter between experts who marked craters of similar size in pixels [15]. Even with an exact map, the published method brought none of 6 Scouts home at 2% drift.

At 4% drift the forward camera often misses its target: only 35% of fix images showed the planned landmark. We therefore tested a second change. At each image position of a fix the Scout also takes one image <mark>50° to each side</mark><sup>32</sup> and matches all three against the crater map. Together they show 160° of ground instead of 60°. The gain is at 4% drift: 13 of 27 Scouts returned, against 1 with the forward image alone. 12 were gained and none lost, in all three crater fields, and all 13 were on ground with at least 336 craters per km<sup>2</sup>. At 2% and 3% drift 38 of 54 returned against 35, with 5 gained and 2 lost, which is too small a difference to claim. Over all drift rates 78 of 108 returned against 63, mostly because of the 4% sorties.

The simulation charges no time, energy or wheel slip for the side images, so their cost must be added. The median sortie lasts 13 h before drilling and has 276 image positions. One camera pair could turn on the mast, as VIPER's navigation cameras do [16]; at <mark>an assumed 5° per second</mark><sup>32</sup> this lengthens the sortie to 16 h. If each image needs the 1 min stop planned in [8], three images in turn lengthen it to 27 h, beyond the 22 h sortie, while three cameras exposing together need 18 h. <mark>We therefore propose two fixed side cameras, each a stereo pair with its own lamp, at a cost in mass and power</mark><sup>32</sup>.

The Scout's lidar can find position as well. It needs no lamp and sees 120° of ground, against the forward camera's 60°. We matched the crater rims in its scans to the crater map just as we do those in the images, scanning every 10 m. On six new crater fields at 3% drift, with at least 336 craters per km<sup>2</sup>, 22 of 24 Scouts returned, against 10 with the forward camera alone. We assumed a lidar with beams 0.33° apart, as in JPL's study of finding craters by lidar [19], and a range of 40 m. <mark>Its mass, power and computing load are not yet counted</mark><sup>17</sup>.

## 4.3 A Crater Map Refined over Repeated Sorties

The orbital elevation models available for PSRs resolve 0.5 to 5 m per pixel [2], so many craters the Scouts detect are absent from the map. These gaps matter. On the sparsest ground, we examined four wrong matches in detail. In each, the Scout had taken a real crater 7.9 or 9.4 m across, just under the 10 m our orbital map resolves, for the mapped landmark beside it. Such craters are ones a Scout can add to the map. Reusing newly observed landmarks on later traverses is the basis of the teach-and-repeat navigation demonstrated for planetary rovers <mark>[5]</mark><sup>13</sup>, and PROSPECT's operations suit it: each Scout makes about 16 sorties a month from one dock, along a shared descent corridor and adjacent survey lines.

Each Scout logs the estimated position and size of every rim it cannot match. At the dock, these detections are compared across sorties and between Scouts, and a crater enters the shared map once <mark>two independent sightings agree</mark><sup>12</sup>. A crater added in this way inherits the position error of the Scouts that observed it, and its size must be estimated from a partial rim. This follows the workshop recommendation that resource maps be refined throughout the campaign [1]. The shared map will help Scouts navigate only if they go out of their way to confirm each other's craters, or if the same area is swept many times. In our simulated campaigns a second Scout confirmed only craters close to its own route, and five craters joined the map in 74 sorties, too few to help. Longer detours, which would take Scouts off their fastest route, were <mark>not tested</mark><sup>28</sup>.

## 4.4 A Resource Map That Records Position Confidence

Before a deposit is drilled, a second Scout must find it again, so the resource map has to record how well each reading's position is known. Each Scout stores its estimated position with every spectrometer reading, along with the radius within which it is 95% sure of that position. When a reading exceeds <mark>the threshold for a candidate deposit</mark><sup>14</sup>, a second Scout searches the area on a later sortie, over a distance set by both Scouts' radii. A matching reading confirms the deposit, which can then be drilled for ground truth [1]. If the search finds nothing, the deposit is rejected. Mining on Earth also classifies resources by the strength of the evidence, and a lunar version has been proposed <mark>[6]</mark><sup>13</sup>. The use of one robot to find a resource and another to return to it has been studied in [3].

Only readings from Scouts that return to the dock enter the map. In our simulated sorties with map-wide matching, Scouts that returned had logged 45 candidate deposits, and 95% of these were within 9 m of their true location. Their 95% radius contained their true position for 96% of the sortie (median). For Scouts that missed the dock the figure was 18%, so their readings cannot be placed on the map. A second Scout will not detect an error in the dock's own position, because every Scout starts from the same dock and all readings shift by the same amount. The dock's position must therefore be <mark>measured separately</mark><sup>15</sup>.

## 4.5 Navigation Limits for Site Selection and Mobility

This section turns the results of Section 4.2 into two requirements, one for choosing the target PSR and one for the Scout's odometry. The target PSR must have at least 336 mapped craters per km<sup>2</sup> (10 m and larger), and odometry drift must be 2% or less, or 3% if the lidar also finds position. At this crater density, with fixes planned every 108 m or less, map-wide matching worked at up to 3% drift on the crater fields of Table 1: 35 of 36 Scouts returned. Under the same conditions the published method returned 11, all at 1% drift. On three new crater fields map-wide matching held only to 2%: 22 of 24 Scouts returned at 2% drift and 12 of 24 at 3%. With the lidar also finding position, 3% held on new fields too (Section 4.2).

The two requirements depend on each other. At a site with only 106 craters per km<sup>2</sup>, all 9 Scouts returned at 1% drift but only 4 of 18 at 2% and 3%, so a sparse site would need drift close to 1%. At 4% drift the Scouts needed side images. With them, 13 of 18 returned at the denser sites and none of 9 at the sparse one. Fixes spaced 348 m apart were less reliable: at the denser sites, at 2% and 3% drift, 8 of 12 Scouts returned, against 23 of 24 with closer fixes.

To apply the first requirement, <mark>craters will be counted in orbital images of each candidate PSR</mark><sup>16</sup>. Similar maps of where a rover can locate itself have been used to plan rover paths [7], and here they would be used to choose the site. The method could also be used at night elsewhere on the Moon, wherever the map holds enough craters.

## 4.6 Lantern: Simulating the Workflow

Lantern is the simulator that produced the results above. In ShadowNav's own tests the camera's path was set in advance, on rendered images along three simulated traverses [2] and on simulated and night-time field images [8]. In Lantern the Scout steers by its own position estimate, as it would on the Moon, so an error in the estimate changes where it drives and what its camera sees next. This is how the Scouts in Section 4.2 became lost.

The ground is built as current lunar rover simulators build it [10], from the LOLA elevation map of the site [4] with fractal roughness added below the map's resolution [4] and craters added at densities reported for the Moon [11]. At each fix, Lantern renders the lamp-lit view from the Scout's 1.6 m mast, using ShadowNav's camera geometry [8] and the reflectance of lunar soil [12], and detects crater rims in the image. A simulated lidar finds hazards ahead [13], and routes stay within VIPER's 15° slope limit [14]. Odometry drift follows ShadowNav's model [8].

We compared Lantern with published data in two ways. On the ground covered by a 1 m elevation model of a south-pole site [9], 15% to 21% of the terrain is steeper than 15°, and Lantern's version of the same ground gives 18% before craters are added. We also ran our copy of the published method on a 621 m traverse with an exact map and 2% drift. Its mean error was 3.7 m, and its authors report 2.1 to 4.2 m on three similar traverses [8, Table 2].

The results have several limits. All sorties are in one PSR. Those in Table 1 use three crater fields and one sortie for each combination of conditions, so a difference of one or two Scouts in a cell of Table 1 means little<sup>29</sup>. The odds that a detected rim is real were fitted on rendered craters in one of the three fields, and have not been checked on lunar images<sup>30</sup>, although each field returned the same number of Scouts with map-wide matching (21 of 36). Drift points in one direction for a whole sortie, as in ShadowNav's model, and heading is exact, whereas real wheel slip changes with slope. <mark>Rocks are left out</mark><sup>23</sup>, and so is the time for drilling. Side images were tried only at 50°, and we cannot yet say whether the wider view helps or simply having three images<sup>32</sup>.

The Scouts are also too confident in their position. Averaged over all Scouts using map-wide matching, the 95% radius contained the true position for only 79% of the sortie at 2% drift and 61% at 3%, mostly because the radius stays small when a Scout is lost. Side images raised these to 85% and 66%. Each Scout also assumes 2% drift whatever the true value, which may explain some of the losses at 4%<sup>31</sup>.

## 4.7 Technology Readiness and Risk

NASA rates the maturity of a technology on a scale of technology readiness levels (TRL), from 1, where research is beginning, to 9, where the technology has flown successfully. At TRL 2 a practical use has been proposed with little experimental proof, at TRL 3 a proof of concept is built and studied, and at TRL 4 components are tested together [17].

ShadowNav has been tested in simulation [2] and on real night-time stereo images from a field test [8], which we assess as TRL 3, with [8] <mark>possibly supporting TRL 4</mark><sup>9</sup>. Map-wide matching, with or without side images, has run only in simulation, on rendered images, and we assess it <mark>at TRL 2</mark><sup>9</sup>, as we do map refinement and deposit checks. <mark>The next step is to run it on night-time images of real craters, which the team's Earth mock-up could collect</mark><sup>30</sup>. The principal risks are odometry drift above the rate the method tolerates, a crater floor with too few mapped craters, a Scout whose bound is wrong, a dock registration error shared by all Scouts, and lamp and computer loads beyond the energy budget. They are addressed respectively by a drift requirement on the odometry, by crater density as a site-selection criterion, by confirming every find with a second Scout, by the choice of registration method, and by the energy budget.

## 4.8 Summary and Next Steps

A Scout using the published method loses its position when it steers by its own estimate. At 2% odometry drift, none of 27 simulated Scouts returned. Matching every image against the whole crater map brought 20 of 27 back with the same camera, so we adopt it as PROSPECT's navigation method. In simulation it works within three limits: at least 336 mapped craters per km<sup>2</sup>, odometry drift of 2% or less, and a fix planned every 108 m or less. At 2% drift, 22 of 24 Scouts returned on new crater fields. If the lidar also finds position, the drift limit rises to 3%. Side cameras are the option if drift may reach 4%, where they raised the number returning from 1 to 13 of 27. Deposits logged by returning Scouts were placed within 9 m in 95% of cases, which gives a second Scout a small area to search before drilling.

Three actions follow for the team. The first is to <mark>count mapped craters</mark><sup>16</sup> at each candidate PSR and set a drift limit of 2% for the odometry, or 3% if the lidar also finds position. The second is to test map-wide matching on <mark>night-time images of real craters</mark><sup>30</sup> and time it on a <mark>flight-class computer</mark><sup>17</sup>. The third is to repeat the sorties in <mark>other PSRs, with drift that changes direction</mark><sup>29</sup>, and to choose between fixed and turning side cameras once the <mark>exposure time of each image</mark><sup>11</sup> is known.

## References

[1] Morris, G., and Sowers, G., “Lunar Polar Prospecting Workshop: Findings and Recommendations,” Space Resources Roundtable and Lunar Exploration Analysis Group, Colorado School of Mines, Golden, CO, Aug. 2018.

[2] Cauligi, A., Swan, R. M., Ono, H., Daftry, S., Elliott, J., Matthies, L., and Atha, D., “ShadowNav: Crater-Based Localization for Nighttime and Permanently Shadowed Region Lunar Navigation,” IEEE Aerospace Conference, 2023, arXiv:2301.04630.

[3] Martinez Rocamora, B., Jr., Kilic, C., Tatsch, C., Pereira, G. A. S., and Gross, J. N., “Multi-Robot Cooperation for Lunar In-Situ Resource Utilization,” Frontiers in Robotics and AI, Vol. 10, 2023, Paper 1149080.

[4] Barker, M. K., Mazarico, E., Neumann, G. A., Smith, D. E., Zuber, M. T., and Head, J. W., “Improved LOLA Elevation Maps for South Pole Landing Sites: Error Estimates and Their Impact on Illumination Conditions,” Planetary and Space Science, Vol. 203, 2021, Paper 105119.

[5] Furgale, P., and Barfoot, T. D., “Visual Teach and Repeat for Long-Range Rover Autonomy,” Journal of Field Robotics, Vol. 27, No. 5, 2010, pp. 534–560. doi:10.1002/rob.20342.<sup>13</sup>

[6] Espejel, C., “Lunar Ore Reserves Standards 101 (LORS-101), a First Code for the Reporting of Lunar Exploration Results, Lunar Resources, and Lunar Reserves,” 71st International Astronautical Congress, Paper IAC-20-E3.2.16, 2020.<sup>13</sup>

[7] Sasaki, T., Otsu, K., Thakker, R., Haesaert, S., and Agha-mohammadi, A., “Where to Map? Iterative Rover-Copter Path Planning for Mars Exploration,” IEEE Robotics and Automation Letters, Vol. 5, No. 2, 2020, pp. 2123–2130. doi:10.1109/LRA.2020.2970650.

[8] Atha, D., Swan, R. M., Cauligi, A., Bettens, A., Goh, E., Kogan, D., Matthies, L., and Ono, M., “ShadowNav: Autonomous Global Localization for Lunar Navigation in Darkness,” IEEE Transactions on Field Robotics, Vol. 1, 2024, pp. 213–230. doi:10.1109/TFR.2024.3462391.

[9] Hemmi, R., Inoue, H., Kikuchi, H., Sato, H., Miyamoto, H., Otake, H., and Yamamoto, M., “LROC NAC-derived Meter-scale Topography of the Moon's South Polar Landing Sites: Digital Terrain Models and Their Quality Assessments,” Planetary Science Journal, Vol. 6, No. 11, 2025, Paper 264. doi:10.3847/PSJ/ae10a4.

[10] Allan, M., Wong, U., Furlong, P. M., Rogg, A., McMichael, S., Welsh, T., Chen, I., Peters, S., Gerkey, B., Quigley, M., Shirley, M., Deans, M., Cannon, H., and Fong, T., “Planetary Rover Simulation for Lunar Exploration Missions,” IEEE Aerospace Conference, 2019. doi:10.1109/AERO.2019.8741780.

[11] Minton, D. A., Fassett, C. I., Hirabayashi, M., Howl, B. A., and Richardson, J. E., “The Equilibrium Size-Frequency Distribution of Small Craters Reveals the Effects of Distal Ejecta on Lunar Landscape Morphology,” Icarus, Vol. 326, 2019, pp. 63–87. doi:10.1016/j.icarus.2019.02.021.

[12] Xu, X., Liu, J., Liu, D., Liu, B., and Shu, R., “Photometric Correction of Chang'E-1 Interference Imaging Spectrometer's (IIM) Limited Observing Geometries Data with Hapke Model,” Remote Sensing, Vol. 12, No. 22, 2020, Paper 3676. doi:10.3390/rs12223676.

[13] Goldberg, S. B., Maimone, M. W., and Matthies, L., “Stereo Vision and Rover Navigation Software for Planetary Exploration,” IEEE Aerospace Conference, 2002.

[14] Bluethmann, W., “VIPER Rover Overview and Mobility and Hardware,” Lunar Surface Innovation Consortium, NTRS 20240013903, 2024.

[15] Robbins, S. J., Antonenko, I., Kirchoff, M. R., Chapman, C. R., Fassett, C. I., Herrick, R. R., Singer, K., Zanetti, M., Lehan, C., Huang, D., and Gay, P. L., “The Variability of Crater Identification among Expert and Community Crater Analysts,” Icarus, Vol. 234, 2014, pp. 109–131. doi:10.1016/j.icarus.2014.02.022.

[16] Colaprete, A., “Volatiles Investigating Polar Exploration Rover,” Project Implementation Plan, NASA, NTRS 20210015009, 2021.

[17] NASA, “Technology Readiness Levels,” https://www.nasa.gov/directorates/somd/space-communications-navigation-program/technology-readiness-levels/, accessed 24 Dec 2026.

[18] Helmick, D. M., Cheng, Y., Clouse, D. S., Bajracharya, M., Matthies, L. H., and Roumeliotis, S. I., “Slip Compensation for a Mars Rover,” IEEE/RSJ International Conference on Intelligent Robots and Systems, 2005, pp. 2806–2813. doi:10.1109/IROS.2005.1545178.

[19] Matthies, L., Daftry, S., Tepsuporn, S., Cheng, Y., Atha, D., Swan, R. M., Ravichandar, S., and Ono, M., “Lunar Rover Localization Using Craters as Landmarks,” IEEE Aerospace Conference, 2022, arXiv:2203.10073.

[20] Fong, T., “VIPER Rover Design and Mission Operations,” Lunar Autonomy Mobility Pathfinder Workshop, NTRS 20250004148, 2025.

[21] Durrant-Whyte, H., and Bailey, T., “Simultaneous Localization and Mapping: Part I,” IEEE Robotics and Automation Magazine, Vol. 13, No. 2, 2006, pp. 99–110. doi:10.1109/MRA.2006.1638022.

[22] Montemerlo, M., and Thrun, S., “Simultaneous Localization and Mapping with Unknown Data Association Using FastSLAM,” IEEE International Conference on Robotics and Automation, 2003, pp. 1985–1991. doi:10.1109/ROBOT.2003.1241885.

[23] Daftry, S., Chen, Z., Cheng, Y., Tepsuporn, S., Khattak, S., Matthies, L., Coltin, B., Naal, U., Ma, L. M., and Deans, M., “LunarNav: Crater-based Localization for Long-range Autonomous Lunar Rover Navigation,” IEEE Aerospace Conference, 2023, arXiv:2301.01350.

## Future work (not part of the draft)

Each item is numbered as it appears in the draft. Items 1 to 6 and 32 are team decisions; the rest are tasks. Lantern's batch runs supply the section's numbers, and the blockchain stays out.

### Decisions for the team

| # | Item | Section | With |
| --- | --- | --- | --- |
| 1 | The team baseline of 7.4 cm/s covers only 5.9 km in 22 h, short of the 7 km sortie, which needs 8.8 cm/s. Reconcile the two. | 4.1 | Kellen, area 2 |
| 2 | Agree the top speed. The draft proposes 15 cm/s. | 4.1 | Area 4 |
| 3 | Reconcile the 270 W average load the battery allows with the 205 W a 3 h, 1.5 kW recharge allows. | 4.1 | Area 5 |
| 4 | Set the drill-site position limit from deposit size and spectrometer footprint. It selects the 5 m or 10 m limit behind the distance between fixes. Table 1 favours 108 m or less. | 4.1 | Area 1 |
| 5 | Add the star tracker and inertial unit to the team baseline. | 4.1 | Kellen, area 6 |
| 6 | The workshop report [1] advises against the word “prospecting” (Finding 1) and says complex rovers should serve only as final verification (Finding 6). Decide whether the proposal answers this, given the project's name and rover-led design. | All | Kellen |
| 32 | Choose how the side images are taken: two fixed side camera pairs with lamps, or one pair on a turning mast. Give the mass, power and turn rate, and settle item 11 first, since the 1 min stop decides it. Lantern then needs runs at other side angles, and with three forward images for comparison. | 4.2, 4.6 | Areas 5, 6 |

### You

| # | Item | Section |
| --- | --- | --- |
| 7 | Done: the numbers come from the three 108-sortie batches: published method, map-wide matching, and map-wide matching with side images. To redraw them, run docs/paper/results.py, then this script. | 4, 4.1–4.5 |
| 8 | Done: VIPER's nominal drive speed is 10 cm/s [14] and its average, which NASA calls speed made good, is 0.8 cm/s [20]. Its top speed is 20 cm/s in both. | 4.1 |
| 9 | Read Atha et al. 2024 [8] in full before citing any TRL above 3. Agree the TRL of map-wide matching. | 4.7 |
| 10 | The 95th-percentile errors after a fix (2.8, 3.0 and 8.4 m on traverses 3, 2 and 1) are the mean plus 1.645 standard deviations of [2, Table 2]. They assume normally distributed final errors; check them against the distributions in [2, Fig. 13]. The linear 2% drift term is a simple bound, not a fitted model. ShadowNav's reported uncertainty is the square root of the largest covariance eigenvalue, not radial error; keep the two apart. | 4.1 |
| 11 | Settled earlier that a fix needs no stop. Look again: [8, sec. V-D] plans a 1 min stop for each image, for long exposures, and tests no image taken while moving. Lantern charges no time for images. The median sortie takes 288 forward images: at one minute each, 4.8 h of the 22 h. | 4.1 |
| 12 | Define the rule for adding a crater to the map (sightings, sorties, distance) and how its size is estimated from a partial rim. | 4.3 |
| 13 | Read [5] Furgale and Barfoot in full, from a library: only its abstract has been read. [6] Espejel has no paper in the congress archive, only an abstract; a 2019 version is sold by AusIMM. | 4.3, 4.4 |
| 14 | Set the reading threshold for a candidate deposit, and the deposit size it implies. | 4.4 |
| 15 | Choose how the dock is registered to the orbital map (for example orbital imaging of the dock, or fixes on the rim) and its accuracy. | 4.1 |

### Calvin

| # | Item | Section |
| --- | --- | --- |
| 16 | Count craters at two or three candidate PSRs from orbital imagery (ShadowCam images PSRs at about 1.7 m per pixel; check), to compare with Table 1. | 4.5 |
| 17 | Choose units and fill in mass, power, volume and data rate for the cameras and lamp, lidar, star tracker, inertial unit and flight computer, plus the size of a crater-map update per sortie. Time map-wide matching on a flight-class processor. To find position, the lidar needs beams 0.33° apart, a range of 40 m (assumed) and a scan every 10 m. | 4.1, 4.2 |
| 18 | Link budget from Scout through beacons and tower to Earth, and the time to send a 30 GB backlog. | 4.1 |
| 19 | Establish the lidar's rock detection range from the 1.6 m mast. | 4.1 |

### Lantern

| # | Item | Section |
| --- | --- | --- |
| 20 | Done: map refinement logs unmatched rims per sortie and merges them at the dock under the rule from item 12. | 4.3 |
| 21 | Done: the other Scout searches the area around a reported find, sized by both position bounds, on a later sortie. | 4.4 |
| 22 | Regions long enough for a 7 km sortie: done. Still to do: terrain not selected for gentle slopes. | 4.6 |
| 23 | Compute slope at the map's native 5 m spacing, or label 0.25 m slopes as interpolated. Turn rocks on. | 4.6 |
| 24 | Done: the camera is at the Scout's 1.6 m mast with the lamp 0.2 m below it. | 4.6 |
| 25 | For the video and prototype, show the rovers as Scouts and remove the chain, Monad and hackathon interface. | 4.6 |
| 26 | Done: [9] to [12], [15] and [18] are complete, and the claims that cite them were checked against copies. | 4.1, 4.2, 4.6 |
| 27 | Done: sources for SLAM [21] and for keeping several matchings open [22], and LunarNav [23] read in full. It matches craters to an orbital map, mostly in daylight, and does not correct the map. Searches on 24 Dec found no earlier work that refines a crater map inside a PSR. | 4.2, 4.3 |
| 28 | Test the shared map with longer detours to confirm craters. With short detours too few craters joined it to help. | 4.3 |
| 29 | Repeat each condition with other drift directions and random draws, on the other two PSRs, and with drift that wanders. Give a confidence range for each share. | 4.6 |
| 30 | Check the odds that a detected rim is real against night-time images of real craters. | 4.6, 4.7 |
| 31 | Decide what drift the filter should assume. It assumes 2% [2]; the runs drift at 1% to 4%. Widen its 95% bound until it holds the true position 95% of the time. | 4.6 |

Also: log this draft in the team AI log. Lantern's code was largely written with AI agents, which the disclosure must state if Lantern appears in the proposal or video.
