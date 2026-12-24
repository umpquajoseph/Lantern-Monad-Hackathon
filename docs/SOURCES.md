# Sources

Every source Lantern draws on. Copies sit in `docs/sources/`, with a text
copy beside some of them. The constants that use each source carry its tag
in `sim/settings.py`.

**The ice deposits and every reading are simulated, not data.**

## Mission and navigation

- **PROSPECT Team Brief**, RASC-AL 2027 Theme 3, 13 Oct 2026. The team's internal mission brief, not a NASA publication. `PROSPECT-Team-Brief-RASC-AL-2027-Theme-3-1.pdf`. Tag `brief p.N`.
- **Area 3 draft**, the paper section Lantern feeds. Current: `docs/paper/area3-navigation-draft.docx`. The superseded 16 Nov draft: `area3-navigation-draft.pdf`. Tag `draft`.
- **Cauligi et al. 2023**, "ShadowNav: Crater-Based Localization for Nighttime and Permanently Shadowed Region Lunar Navigation", JPL, arXiv:2301.04630. The crater-matching method on rendered images. `ShadowNav-Cauligi-2023.pdf`. Tag `C23`.
- **Atha et al. 2024**, "ShadowNav: Autonomous Global Localization for Lunar Navigation in Darkness", JPL, arXiv:2405.01673. Field tests with a stereo rig and lamp. `ShadowNav-Atha-2024.pdf`. Tag `A24`.
- **Goldberg, Maimone and Matthies 2002**, "Stereo Vision and Rover Navigation Software for Planetary Exploration", IEEE Aerospace. The MER rovers' terrain rating. `GESTALT-Goldberg-2002.pdf`.
- **Colaprete et al.**, VIPER Project Implementation Plan, NTRS 20210015009. VIPER's payload, including the neutron spectrometer. `VIPER-Colaprete-PIP-NTRS-20210015009.pdf`.
- **Andrews 2020**, VIPER mission overview slides, NTRS 20205000864. `VIPER-Andrews-2020-overview-NTRS-20205000864.pdf`.
- **Livengood et al.**, LEND polar hydrogen, NTRS 20180004020. Orbital neutron data at the poles. `LEND-polar-hydrogen-NTRS-20180004020.pdf`.
- **Colaprete et al. 2010**, "Detection of Water in the LCROSS Ejecta Plume", Science 330, 463. Cited through brief p.12. Tag `LCROSS`.
- **Bluethmann 2024**, "VIPER Rover Overview and Mobility and Hardware", LSIC, NTRS 20240013903. VIPER's 15° slope requirement; drive top speed 20 cm/s, nominal 10 cm/s (p. 4). `VIPER-mobility-LSIC-2024.pdf`.
- **Rezich et al. 2025**, "Investigating the Geotechnical Properties of the Lunar South Pole with NASA VIPER's Mobility System", PSJ 6:169, doi:10.3847/PSJ/add13f. No copy yet.
- **Fong**, VIPER slides, 24 Apr 2025 and 29 Apr 2026, NTRS 20250004148 and 20260002876. Top speed 20 cm/s and 0.8 cm/s "Speed Made Good" (2025, p. 4); 10 cm/s while prospecting, an instrument limit (2025, p. 22). `VIPER-Fong-2025-04-24.pdf`, `VIPER-Fong-2026-04-29.pdf`.
- **Ennico-Smith et al. 2023**, "VIPER Mission Traverse Planning", NTRS 20230004239, and **Shirley and Balaban 2022**, VIPER planning slides, NTRS 20220008301. `VIPER-Ennico-Smith-2023-traverse-planning.pdf`, `VIPER-Shirley-Balaban-2022-planning.pdf`.
- **Shirley et al. 2022**, "VIPER Traverse Planning", LPSC 53, abstract 2874. A science station: at least 3800 m², 224-335 m driven, length scales 5-1000 m, repeats 100 m apart. `VIPER-Shirley-LPSC-2022-2874-traverse-planning.pdf`.
- **Colaprete 2020**, "VIPER Overview", NASA Planetary Advisory Committee, 17 Aug 2020. Slide 6: kriging of a simulated traverse; slide 8: >10% areal density over 3800 m², 225 m driven at a 1.7 m sampling width. `VIPER-Colaprete-2020-PAC-overview.pdf`.

- **Morris and Sowers 2018**, "Lunar Polar Prospecting Workshop: Findings and Recommendations", Space Resources Roundtable and LEAG. Neutron data at 10-20 km against the <100 m required (p. 3); ground truth, and resource maps refined through the campaign (p. 4). `Morris-Sowers-2018-lunar-polar-prospecting-workshop.pdf`.
- **Martinez Rocamora et al. 2023**, "Multi-Robot Cooperation for Lunar In-Situ Resource Utilization", Frontiers in Robotics and AI 10, 1149080. Simulated Scouts map volatiles, then Excavators and Haulers go to them (p. 6). 55 MB, kept outside the repo: `D:\Lantern-archive\Martinez-Rocamora-2023-multi-robot-ISRU.pdf`.
- **Sasaki et al. 2020**, "Where to Map? Iterative Rover-Copter Path Planning for Mars Exploration", IEEE RA-L 5(2), 2123, arXiv:2008.07157. Plans a rover's path over a map of how well it can locate itself (pp. 1-2). `Sasaki-2020-where-to-map.pdf`.
- **Daftry et al. 2023**, "LunarNav: Crater-based Localization for Long-range Autonomous Lunar Rover Navigation", IEEE Aerospace, arXiv:2301.01350. Matches craters seen by the rover to an orbital crater database with a particle filter; mostly daytime (p. 13). Says SLAM methods apply (p. 2). `Daftry-2023-LunarNav.pdf`.
- **Durrant-Whyte and Bailey 2006**, "Simultaneous Localization and Mapping: Part I", IEEE Robotics and Automation Magazine 13(2), 99. The primary survey of SLAM. `Durrant-Whyte-Bailey-2006-SLAM-part-I.pdf`.
- **Montemerlo and Thrun 2003**, "Simultaneous Localization and Mapping with Unknown Data Association Using FastSLAM", ICRA, 1985. Each particle keeps its own matching, and later sightings remove the wrong ones (p. 1). `Montemerlo-Thrun-2003-FastSLAM-data-association.pdf`.
- **Furgale and Barfoot 2010**, "Visual Teach and Repeat for Long-Range Rover Autonomy", J. Field Robotics 27(5), 534, doi:10.1002/rob.20342. A map built while driving a route is reused to repeat it; tested in the Canadian High Arctic. Abstract only; the paper is behind a paywall, no copy.
- **Espejel 2020**, "Lunar Ore Reserves Standards 101 (LORS-101)", IAC-20-E3.2.16. A lunar classification of resources built on Earth's mining standards. Abstract only; the archive holds no paper. `Espejel-2020-LORS-101-abstract.txt`.
- **NASA**, "Technology Readiness Levels", nasa.gov, fetched 24 Dec 2026. `NASA-TRL-page-2026-12-24.txt`.

## Odometry drift on real rovers

Page numbers are those of the PDF copy.

- **Singh et al. 2026**, "BEVIO: Efficient Bird's-Eye-View based Sparse-Update Visual-Inertial Odometry for Lunar Day-Night Navigation", JPL and NTNU, arXiv:2606.00709 (preprint). A half-scale lunar rover in the desert, driving at night by its own LEDs with cameras and an inertial unit. RMS position error over each 10 m of driving (Table II, p. 7): 0.12 to 0.34 m on two night drives, 0.17 to 0.32 m on two day drives. Drives were 80 to 130 m (Table I, p. 5), against GPS. `Singh-2026-BEVIO-day-night-odometry.pdf`.
- **Soussan et al. 2025**, "LuVo: Lunar Visual Odometry using Homography-based Image Feature Matching", ICRA 2025, NTRS 20240014422. VIPER's goal is under 3 m of error per 224 m driven, 1.3% (p. 1). VIPER turns its cameras and lights off while driving and takes images every 5 to 8 m (p. 1). 10% translation noise stands for wheel slip on the Moon (p. 5). Tested on simulated images only. `Soussan-2025-LuVo-VIPER-visual-odometry.pdf`.
- **Maimone, Patel et al. 2022**, "Visual Odometry Thinking While Driving for the Curiosity Mars Rover's Three-Year Test Campaign", IEEE Aerospace. Curiosity with visual odometry: better than 2% of the distance driven, images about 1 m apart (p. 2). `Maimone-2022-Curiosity-visual-odometry.pdf`.
- **Rankin et al. 2020**, "Driving Curiosity: Mars Rover Mobility Trends During the First Seven Years", IEEE Aerospace. Average rover slip 6.24%, average wheel slip 8.44%, maximum 98.7% (Table 4, p. 4). `Rankin-2020-Curiosity-mobility.pdf`.
- **Verma et al. 2024**, "Enabling Long & Precise Drives for The Perseverance Mars Rover via Onboard Global Localization", IEEE Aerospace. Visual odometry can in principle hold error growth to 2% per 100 m; Perseverance is set to assume 5% while it works and 50% where it fails (p. 3). `Verma-2024-Perseverance-global-localization.pdf`.
- **Maimone, Cheng and Matthies 2007**, "Two Years of Visual Odometry on the Mars Exploration Rovers", J. Field Robotics 24. Wheels and inertial unit alone met a goal of 10% over 100 m on easy ground, but not on steep or sandy ground (p. 2). Visual odometry on Earth test rovers: under 2.5% over 24 m and under 1.5% over 29 m (p. 8). `Maimone-2007-visual-odometry-MER.pdf`.
- **Li et al. 2005**, localization and mapping of the 2003 Mars Exploration Rovers. Onboard position against a survey built from the rovers' images: Spirit 2% off to sol 100; Opportunity 20.5% off inside Eagle Crater, from slip in loose soil on the crater wall (p. 6). `Li-2005-MER-rover-localization.pdf`.
- **Helmick et al. 2005**, "Slip Compensation for a Mars Rover", JPL. Wheel odometry is "not better than 10% of distance traveled" in normal conditions; visual odometry was within 2.5% (p. 1). `Helmick-2005-slip-compensation.pdf`.
- **Smith and Mastin 1973**, "Lunar Roving Vehicle Navigation System Performance Review", NASA TN D-7469. Wheel odometers and a gyro on the Moon, on routes that returned to their start. Apollo 15: maximum position error under 300 m in 10.3 km, 350 m in 12.5 km and 250 m in 5.1 km (Table 3, p. 24). `Smith-Mastin-1973-LRV-navigation-TN-D-7469.pdf`.

## Terrain (see `docs/terrain/position.md`)

- **Barker et al. 2021**, "Improved LOLA elevation maps for south pole landing sites", PSS 203, 105119. The LOLA 5 m maps and their error model. `Barker-2021-improved-LOLA-south-pole.pdf`.
- **Barker et al. 2023**, "A New View of the Lunar South Pole from LOLA", PSJ. LOLA polar products and the permanent-shadow map. `Barker-2023-new-view-LOLA-south-pole.pdf`.
- **Hemmi et al. 2025**, "LROC NAC-derived Meter-scale Topography of the Moon's South Polar Landing Sites", PSJ 6:264. 1 m DTMs used as the real-ground check. `Hemmi-2025-south-pole-1m-DTMs.pdf`.
- **Rosenburg et al. 2011**, "Global surface slopes and roughness of the Moon from LOLA", JGR 116, E02001. `Rosenburg-2011-LOLA-slopes-roughness.pdf`.
- **Minton et al. 2019**, "The equilibrium size-frequency distribution of small craters...", Icarus, arXiv:1902.07746. Crater density. `Minton-2019-small-crater-equilibrium.pdf`.
- **Mazarico et al. 2025**, "The distribution of 20-900 m craters in the lunar polar regions", LPSC, NTRS 20250002410. ShadowCam crater counts. `Mazarico-2025-polar-crater-distribution.pdf`.
- **Robbins et al. 2014**, "The variability of crater identification among expert and community crater analysts", Icarus, doi:10.1016/j.icarus.2014.02.022, arXiv:1404.1334. How far experts' marks of one crater scatter. p. 23 of the arXiv copy: "the standard deviation in the ensemble positions averages about 5±2%·D" on LROC NAC images, craters 18 pixels and up; on LROC WAC images about 10±3% for craters about 7 pixels across, in position and diameter. Fig. 8 has the curves. The source for the error of one mapped crater against its neighbours. `Robbins-2014-crater-identification-variability.pdf`.
- **Ali-Dib et al. 2020**, "Automated crater shape retrieval using weakly-supervised deep learning", arXiv:1906.08826. An automatic detector on lunar elevation maps: centre scatter 10.5% of the radius in longitude and 7.5% in latitude, radius 7%. `Ali-Dib-2020-crater-shape-retrieval.pdf`.
- **Matthies et al. 2022**, "Lunar Rover Localization Using Craters as Landmarks", JPL, IEEE Aerospace, arXiv:2203.10073. Finding craters in simulated lidar scans: 0.333° between beams, 1.5 m up, tilted 23° (Table II). `Matthies-2022-craters-as-landmarks.pdf`.
- **Collins et al. 2026**, "Photogrammetric Processing of Regional ShadowCam and LROC NAC Controlled Mosaics", Remote Sensing 18, 525, doi:10.3390/rs18030525. How well overlapping ShadowCam images line up: 1st and 99th percentile residuals average 0.68 pixel over 17 mosaics (Fig. 11b). Uncontrolled images are off by about 55 m at the 95th percentile (sec. 4.2). `Collins-2026-ShadowCam-NAC-controlled-mosaics.pdf`.
- **You et al. 2026**, "Controlled Multi-source Mapping of Lunar South Polar Regions via Combined Bundle Adjustment", ISPRS Archives XLIX-B2-2026, 93. ShadowCam images against each other after adjustment: 2.5 m in x and 1.7 m in y RMSE (Table 1); about 5 m absolute. NAC gives no useful signal inside a PSR (sec. 1). `You-2026-ShadowCam-NAC-bundle-adjustment.pdf`.
- **ShadowCam factsheet** (KPLO). `ShadowCam-factsheet.pdf`.
- **Allan et al. 2019**, "Planetary Rover Simulation for Lunar Exploration Missions", IEEE Aerospace. Precedent. `Allan-2019-planetary-rover-simulation.pdf`.
- **Richard et al. 2024**, "OmniLRS", ICRA 2024, arXiv:2309.08997. Precedent. `Richard-2024-OmniLRS.pdf`.
- **Rowell et al. c. 2012**, "PANGU". Precedent. `Rowell-c2012-PANGU.pdf`.
- **DLES Terrain Crafting**, NASA JSC 2024 abstract, NTRS 20240008019. Precedent. `DLES-terrain-crafting-abstract-2024.pdf`.
- **Xu et al. 2020**, "Photometric Correction of Chang'E-1 IIM Data with Hapke Model", Remote Sensing 12(22), 3676. The Hapke parameters ShadowNav renders with. `Xu-2020-Hapke-CE1-IIM.pdf`.

## Data

- **PGDA product 81**: LOLA 5 m mosaic, 87-90 S (height, slope, returns). Cite Barker et al. 2021. https://pgda.gsfc.nasa.gov/products/81
- **PGDA product 90**: permanent-shadow map and the 10 m mosaic, 83-90 S. Cite Barker et al. 2023. https://pgda.gsfc.nasa.gov/products/90
- **PGDA product 69**: average sun and Earth visibility. Cite Mazarico et al. 2011, Icarus 211, 1066. https://pgda.gsfc.nasa.gov/products/69
- **IAU Gazetteer of Planetary Nomenclature**. https://planetarynames.wr.usgs.gov/

## Mission Control

- **NASA 3D Resources**, https://github.com/nasa/NASA-3D-Resources. The Opportunity model stands in for the Scouts.
- **Three.js 0.170.0**, the browser 3D scene.
