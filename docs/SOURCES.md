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
- **Bluethmann 2024**, "VIPER Rover Overview and Mobility and Hardware", LSIC, NTRS 20240013903. VIPER's 15° slope requirement. `VIPER-mobility-LSIC-2024.pdf`.
- **Rezich et al. 2025**, "Investigating the Geotechnical Properties of the Lunar South Pole with NASA VIPER's Mobility System", PSJ 6:169, doi:10.3847/PSJ/add13f. No copy yet.
- **Fong**, VIPER slides, 24 Apr 2025 and 29 Apr 2026, NTRS 20250004148 and 20260002876. `VIPER-Fong-2025-04-24.pdf`, `VIPER-Fong-2026-04-29.pdf`.
- **Ennico-Smith et al. 2023**, "VIPER Mission Traverse Planning", NTRS 20230004239, and **Shirley and Balaban 2022**, VIPER planning slides, NTRS 20220008301. `VIPER-Ennico-Smith-2023-traverse-planning.pdf`, `VIPER-Shirley-Balaban-2022-planning.pdf`.
- **Shirley et al. 2022**, "VIPER Traverse Planning", LPSC 53, abstract 2874. A science station: at least 3800 m², 224-335 m driven, length scales 5-1000 m, repeats 100 m apart. `VIPER-Shirley-LPSC-2022-2874-traverse-planning.pdf`.
- **Colaprete 2020**, "VIPER Overview", NASA Planetary Advisory Committee, 17 Aug 2020. Slide 6: kriging of a simulated traverse; slide 8: >10% areal density over 3800 m², 225 m driven at a 1.7 m sampling width. `VIPER-Colaprete-2020-PAC-overview.pdf`.

## Terrain (see `docs/terrain/position.md`)

- **Barker et al. 2021**, "Improved LOLA elevation maps for south pole landing sites", PSS 203, 105119. The LOLA 5 m maps and their error model. `Barker-2021-improved-LOLA-south-pole.pdf`.
- **Barker et al. 2023**, "A New View of the Lunar South Pole from LOLA", PSJ. LOLA polar products and the permanent-shadow map. `Barker-2023-new-view-LOLA-south-pole.pdf`.
- **Hemmi et al. 2025**, "LROC NAC-derived Meter-scale Topography of the Moon's South Polar Landing Sites", PSJ 6:264. 1 m DTMs used as the real-ground check. `Hemmi-2025-south-pole-1m-DTMs.pdf`.
- **Rosenburg et al. 2011**, "Global surface slopes and roughness of the Moon from LOLA", JGR 116, E02001. `Rosenburg-2011-LOLA-slopes-roughness.pdf`.
- **Minton et al. 2019**, "The equilibrium size-frequency distribution of small craters...", Icarus, arXiv:1902.07746. Crater density. `Minton-2019-small-crater-equilibrium.pdf`.
- **Mazarico et al. 2025**, "The distribution of 20-900 m craters in the lunar polar regions", LPSC, NTRS 20250002410. ShadowCam crater counts. `Mazarico-2025-polar-crater-distribution.pdf`.
- **Robbins et al. 2014**, "The variability of crater identification among expert and community crater analysts", Icarus, doi:10.1016/j.icarus.2014.02.022, arXiv:1404.1334. How far experts' marks of one crater scatter. p. 23 of the arXiv copy: "the standard deviation in the ensemble positions averages about 5±2%·D" on LROC NAC images, craters 18 pixels and up; on LROC WAC images about 10±3% for craters about 7 pixels across, in position and diameter. Fig. 8 has the curves. The source for the error of one mapped crater against its neighbours. `Robbins-2014-crater-identification-variability.pdf`.
- **Ali-Dib et al. 2020**, "Automated crater shape retrieval using weakly-supervised deep learning", arXiv:1906.08826. An automatic detector on lunar elevation maps: centre scatter 10.5% of the radius in longitude and 7.5% in latitude, radius 7%. `Ali-Dib-2020-crater-shape-retrieval.pdf`.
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
