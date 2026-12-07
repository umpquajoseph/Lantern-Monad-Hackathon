"""Build the revised area 3 draft as .docx, in the original PDF's layout."""
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Inches, RGBColor

OUT = sys.argv[1]
SERIF, SANS = "Times New Roman", "Arial"

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
for m in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
    setattr(sec, m, Inches(1))

st = doc.styles["Normal"]
st.font.name, st.font.size = SERIF, Pt(11)
st.element.rPr.rFonts.set(qn("w:eastAsia"), SERIF)
st.paragraph_format.space_after = Pt(6)
st.paragraph_format.line_spacing = 1.08

# Inline markup: ==text==^N highlight (+ superscript open-item number),
# {i:..} italic, {sub:..} subscript, {sup:..} superscript.
TOK = re.compile(r"==(.+?)==(?:\^(\d+))?|\{(i|sub|sup):(.+?)\}|\^(\d+)")


def runs(p, text, font=SERIF, size=11, bold=False):
    pos = 0
    def add(t, **kw):
        r = p.add_run(t)
        r.font.name, r.font.size, r.bold = font, Pt(size), bold
        r._element.rPr.rFonts.set(qn("w:eastAsia"), font)
        if kw.get("hl"):
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        r.italic = kw.get("i", False)
        r.font.subscript = kw.get("sub", False)
        r.font.superscript = kw.get("sup", False)
        return r
    for m in TOK.finditer(text):
        if m.start() > pos:
            add(text[pos:m.start()])
        if m.group(1) is not None:
            inner = m.group(1)
            # italics/subscripts inside a highlight
            for part in re.split(r"(\{(?:i|sub):.+?\})", inner):
                mm = re.match(r"\{(i|sub):(.+?)\}", part)
                if mm:
                    add(mm.group(2), hl=True, **{mm.group(1): True})
                elif part:
                    add(part, hl=True)
            if m.group(2):
                add(m.group(2), sup=True)
        elif m.group(3):
            add(m.group(4), **{m.group(3): True})
        else:
            add(m.group(5), sup=True)
        pos = m.end()
    if pos < len(text):
        add(text[pos:])
    return p


def para(text, align=WD_ALIGN_PARAGRAPH.JUSTIFY, **kw):
    p = doc.add_paragraph()
    p.alignment = align
    return runs(p, text, **kw)


def heading(text, size):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10 if size < 14 else 4)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    runs(p, text, size=size, bold=True)
    return p


def box(p, style="single", color="808080"):
    pPr = p._p.get_or_add_pPr()
    b = OxmlElement("w:pBdr")
    for side in ("top", "left", "bottom", "right"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), style)
        e.set(qn("w:sz"), "6")
        e.set(qn("w:space"), "6")
        e.set(qn("w:color"), color)
        b.append(e)
    pPr.append(b)
    p.paragraph_format.left_indent = Inches(0.1)
    p.paragraph_format.right_indent = Inches(0.1)


def cell_text(cell, text, font=SERIF, size=11, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_after = Pt(0)
    runs(p, text, font=font, size=size, bold=bold)


def borders(table, inside=True):
    tbl = table._tbl
    tblPr = tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side in ("top", "bottom") + (("insideH",) if inside else ()):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:color"), "BFBFBF")
        b.append(e)
    tblPr.append(b)


# ------------------------------------------------------------------ note box
p = doc.add_paragraph()
runs(p, "Reference draft for area 3, written with AI assistance on 16 Nov 2026 and revised on 6 Dec 2026 "
        "around the rover workflow. Under the team brief, no AI-written sentence enters the proposal: "
        "rewrite it in your own words and log this use in the team AI log. Highlighted text depends on an "
        "open item; the small number is that item in the future-work list on the final pages, which are "
        "not part of the draft.", font=SANS, size=9)
box(p)
p.paragraph_format.space_after = Pt(14)

# ------------------------------------------------------------------ section 4
heading("4. Navigation and Autonomy in Permanent Shadow", 15)
para("Orbital neutron data locate polar hydrogen at a resolution of 10 to 20 km, whereas planning extraction "
     "requires resource maps finer than 100 m, confirmed by measurements on the ground [1]. The Scouts must "
     "therefore cover several kilometres of the floor of a permanently shadowed region (PSR) on each battery "
     "charge and tie every measurement to a known position. PROSPECT uses an existing crater-based "
     "localization method [2, 8] and builds around it a workflow for a campaign run from a single dock: "
     "(1) a crater map refined over repeated sorties and shared between Scouts, (2) a resource map in which a "
     "second Scout confirms each find before it is drilled, and (3) the number of mapped craters as a "
     "criterion for selecting the target crater. The team's simulator, Lantern, tests this workflow over "
     "complete sorties and campaigns.")
para("Each sortie follows the same sequence. A Scout leaves the dock and drives a planned route, avoiding "
     "hazards detected by its lidar. At fixed distances it takes a position fix on a landmark crater. Along the "
     "way it logs every crater rim missing from the map and reads its neutron spectrometer every 5 m, logging "
     "strong readings as candidate deposits. It turns back when its energy falls to the amount needed to reach "
     "the dock with a 25% reserve. At the dock, crater sightings from all Scouts are merged into the shared map, "
     "and each candidate deposit is assigned to a different Scout, which searches for it on a later sortie. "
     "A sortie carries out its assigned searches and drilling before it surveys new ground. "
     "Only confirmed deposits are drilled. Sections 4.1 to 4.4 describe each step.")

heading("4.1 A Sortie", 12)
para("VIPER's wheels were designed to turn at 10 cm/s, but because each drive segment is planned by operators "
     "on Earth, its average speed over a mission day is about 0.8 cm/s ==[ref]==^8. The Scouts instead operate "
     "in sorties, round trips from the charging dock on the crater rim into the PSR and back. A baseline "
     "sortie, consisting of a 1.5 km descent, a 4 km survey with drilling at two sites, and the return, covers "
     "about 7 km in 22 h. This is an average of ==8.8 cm/s==^1, roughly eleven times VIPER's rate, and requires "
     "the Scouts to plan and execute their own drives. We baseline a top speed of ==15 cm/s==^2.")
para("Relative localization from odometry drifts by about 2% of the distance travelled [2], or about 140 m "
     "over a sortie. Heading comes from ==a star tracker and inertial measurement unit==^5, which crater "
     "matching does not provide [2]. The Scouts bound this drift with ShadowNav, developed at JPL [2, 8]. A "
     "lamp mounted below the stereo cameras casts a shadow beyond the near rim of each crater ahead, and a "
     "particle filter matches the detected rims to craters in an orbital elevation map, giving an absolute "
     "position fix. Each sortie starts from the dock, whose position is ==registered to the orbital map==^15; "
     "any error in that registration is shared by every sortie and by every Scout.")
para("Fixes are scheduled by distance driven. When one is due, the Scout drives a half circle 10 m outside a "
     "landmark crater chosen when the route is planned, 7.5 to 20 m across, the size range ShadowNav detects "
     "reliably [8]. It images the crater every 10 m along the half circle [8] without stopping. If no rim is "
     "detected, the Scout completes the circle once, then fixes at the next landmark on its route.")
para("We model the error between fixes as {i:e}({i:d}) = {i:e}{sub:fix} + 0.02{i:d}, where {i:d} is the "
     "distance driven since the last fix, and set limits on the 95th-percentile radial error, applied along "
     "the whole sortie as the conservative case. We take the 95th percentile of the error after a fix as the "
     "mean plus 1.645 standard deviations across ShadowNav's 25 runs per traverse [2]. Table 1 gives the "
     "resulting maximum spacing between fixes. ShadowNav's largest errors arose on a traverse where craters "
     "missing from the orbital map produced false matches, in which detected rims were paired with the wrong "
     "mapped crater [2]. On that traverse the filter's reported uncertainty averaged 1.84 m against an average "
     "error of 3.84 m, so the Scouts schedule fixes by distance driven rather than by the filter's own "
     "estimate. With a 10 m limit, the traverse with false matches requires a fix every 80 m, about 88 per "
     "sortie, and the best traverse a fix every 358 m, about 20 per sortie^10.")

# Table 1
rows = [
    ("ShadowNav traverse [2]", "Final error, mean ± s.d.", "95th percentile, {i:e}{sub:fix}", "5 m limit", "10 m limit"),
    ("3 (best)", "1.68 ± 0.70 m", "2.8 m", "108 m", "358 m"),
    ("2", "1.75 ± 0.78 m", "3.0 m", "98 m", "348 m"),
    ("1 (false matches)", "3.84 ± 2.78 m", "8.4 m", "not achievable", "80 m"),
]
t = doc.add_table(rows=4, cols=5)
t.alignment = WD_TABLE_ALIGNMENT.CENTER
widths = [Inches(1.6), Inches(1.45), Inches(1.25), Inches(1.0), Inches(0.9)]
for i, row in enumerate(rows):
    for j, txt in enumerate(row):
        c = t.cell(i, j)
        c.width = widths[j]
        cell_text(c, txt, bold=(i == 0), align=WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER)
borders(t)
cap = para("Table 1. Maximum distance between position fixes for two ==drill-site error limits==^4.",
           align=WD_ALIGN_PARAGRAPH.CENTER)
cap.paragraph_format.space_before = Pt(4)

para("A fix costs the extra distance of its half circle rather than time spent stationary, so the spacing "
     "between fixes sets how much of a sortie remains for survey^11. The completeness of the crater map, which "
     "sets the false-match rate, may therefore determine whether a sortie can be completed at all. The three "
     "elements below address it.")
para("A forward lidar maps ==rocks==^19, crater interiors and steep slopes ahead of the Scout, and the Scout "
     "plans its route around them. Each Scout also carries wheel odometry and the stereo camera pair with its "
     "lamp. Their mass, power, volume and data rates are given in the ==system budget==^17. Although the "
     "battery holds 7.9 kWh, the dock's 3 h recharge at 1.5 kW supplies 4.5 kWh, which limits the average "
     "load to ==about 205 W==^3. Contact with Earth may be lost for up to 11 days, about eight sortie cycles, "
     "during which the Scouts and dock store about 30 GB of data ==until it can be sent==^18. Each Scout "
     "follows rules fixed before launch, such as turning back when its energy falls to the amount needed to "
     "reach the dock with a 25% reserve. The method requires darkness, a lamp, a star tracker and an orbital "
     "map with enough craters, and so applies to night-time operation elsewhere on the Moon wherever such "
     "maps exist.")

heading("4.2 A Crater Map Refined over Repeated Sorties", 12)
para("The orbital elevation models available for PSRs resolve 0.5 to 5 m per pixel [2], so many craters the "
     "Scouts detect are absent from the map. Adding newly observed landmarks to a map and reusing them on "
     "later traverses is the basis of simultaneous localization and mapping (SLAM), and of the "
     "teach-and-repeat navigation demonstrated for planetary rovers ==[5]==^13. PROSPECT's operations suit "
     "this approach: each Scout makes about 16 sorties a month from one dock, along a shared descent corridor "
     "and adjacent survey lines, so most ground is seen many times. The camera runs throughout each sortie, "
     "and each Scout logs the estimated position and size of every rim it cannot match. At the dock, these "
     "detections are compared across sorties and between Scouts, and a crater enters the shared map once "
     "==two independent sightings agree==^12. A crater added in this way inherits the position error of the "
     "Scouts that observed it, and its size must be estimated from a partial rim, which ShadowNav has not "
     "demonstrated; Lantern includes both effects. Refinement follows the workshop recommendation that "
     "resource maps be developed and then refined throughout the campaign [1], and it reduces the "
     "false-match rate, and with it the number of fixes per sortie, as the campaign proceeds (Figure 1b).")

heading("4.3 A Resource Map That Records Position Confidence", 12)
para("Terrestrial mining classifies resources by the confidence of the evidence behind them, and a lunar "
     "adaptation of this practice has been proposed ==[6]==^13. For a lunar deposit, confidence also depends "
     "on how well its position is known. Each Scout therefore reads its neutron spectrometer every 5 m and "
     "stores every reading with its estimated position and 95th-percentile position bound. When a reading "
     "exceeds ==the threshold for a candidate deposit==^14, a different Scout searches the surrounding area on "
     "a later sortie, out to a radius set by both Scouts' position bounds. The first matching reading confirms "
     "the deposit, and a search that finds none rejects it. One robot finding a resource and another "
     "returning to it was also used in [3]. The size of the search area measures whether ShadowNav's accuracy "
     "is sufficient for the campaign. Because both Scouts navigate from the same dock, an error in its "
     "registration is common to both and is not revealed by the check, so it must be bounded separately. The "
     "resource map distinguishes single readings, confirmed deposits and drilled deposits, and drilling is "
     "reserved for confirmed deposits, so that each drill sample provides ground truth for a deposit already "
     "located twice [1].")

heading("4.4 Localizability in Site Selection", 12)
para("Section 4.1 suggests that a crater floor with few mapped craters may not be surveyable within a sortie. "
     "Localizability maps derived from orbital imagery have been used in rover path planning ==[7]==^13; we "
     "apply the same measure to the choice of target PSR. Crater density at each candidate is ==counted from "
     "orbital imagery==^16, and Lantern gives the minimum density at which each fix spacing meets the "
     "drill-site limit (Figure 1a).")

heading("4.5 Lantern: Simulating the Workflow", 12)
para("ShadowNav has been evaluated on rendered images along three simulated traverses [2] and on night-time "
     "stereo images recorded along field traverses of up to about 1 km [8]. Neither study drives a rover "
     "through a sortie. Lantern runs the workflow above in closed loop. Each Scout drives where its own "
     "estimate places it, so its position error changes what its camera and lidar see, and its battery "
     "decides when it turns home.")
para("The ground is built as current lunar rover simulators build it [10]: the LOLA elevation map of each "
     "site [4], with fractal roughness added below its resolution [4] and craters at measured lunar "
     "densities [11]. We checked the result against a 1 m elevation model of a south-pole site [9] on the "
     "share of ground steeper than 15°. The sites are three PSRs near the south pole, small enough to reach "
     "on a sortie. ==[Rocks are currently left out of the ground and of the lidar's detections.]==^23")
para("At each step, Lantern renders the lamp-lit view from the Scout's 1.6 m mast with ShadowNav's camera "
     "geometry [8] and lunar soil reflectance [12]. It detects crater rims in the view and updates the "
     "particle filter as in [2]. A simulated forward lidar scans the ground ahead and rates it for hazards by "
     "the method of a Mars rover navigation system [13]. Routes are planned on the orbital map and the "
     "lidar's hazard map under VIPER's 15° slope limit [14]. To save computation, the camera is used only "
     "for position fixes and crater sightings; hazards are left to the lidar.")
para("Lantern runs batches of seeded campaigns with one to five Scouts at each fix spacing in Table 1, with "
     "and without map refinement. It reports the probability of returning with the reserve, the "
     "95th-percentile position error at finds and drill sites, fixes per sortie, the share of finds "
     "confirmed, and the growth of the shared crater map.")
fig = para("Figure 1. (a) Probability of returning with the reserve, and 95th-percentile drill-site error, "
           "against crater density for each fix spacing. (b) False-match rate and fixes per sortie against "
           "sortie number, with and without map refinement. ==Results in preparation.==^7",
           align=WD_ALIGN_PARAGRAPH.CENTER)
box(fig, style="dashed", color="A0A0A0")
fig.paragraph_format.space_before = Pt(6)
fig.paragraph_format.space_after = Pt(10)

heading("4.6 Technology Readiness and Risk", 12)
para("ShadowNav has been tested in simulation [2] and on real night-time stereo images from a field test [8], "
     "which we assess as TRL 3, with [8] ==possibly supporting TRL 4==^9. Map refinement and deposit checks "
     "are operating procedures built on it and are at TRL 2, and adding craters from partial rims is less "
     "mature than ShadowNav's matching. The principal risks are a crater floor with too few mapped craters, "
     "errors entering the refined map, a dock registration error shared by all Scouts, and lamp and computer "
     "loads beyond the energy budget. They are addressed respectively by crater density as a site-selection "
     "criterion, by admitting craters to the map only after independent sightings agree, by the choice of "
     "registration method, and by Lantern's energy accounting.")

# ------------------------------------------------------------------ references
heading("References", 12)
refs = [
    "[1] Morris, G., and Sowers, G., “Lunar Polar Prospecting Workshop: Findings and Recommendations,” "
    "Space Resources Roundtable and Lunar Exploration Analysis Group, Colorado School of Mines, Golden, CO, Aug. 2018.",
    "[2] Cauligi, A., Swan, R. M., Ono, H., Daftry, S., Elliott, J., Matthies, L., and Atha, D., “ShadowNav: "
    "Crater-Based Localization for Nighttime and Permanently Shadowed Region Lunar Navigation,” arXiv:2301.04630, 2023.",
    "[3] Martinez Rocamora, B., Jr., Kilic, C., Tatsch, C., Pereira, G. A. S., and Gross, J. N., “Multi-Robot "
    "Cooperation for Lunar In-Situ Resource Utilization,” Frontiers in Robotics and AI, Vol. 10, 2023, Paper 1149080.",
    "[4] Barker, M. K., et al., “Improved LOLA Elevation Maps for South Pole Landing Sites,” Planetary and "
    "Space Science, Vol. 203, 2021, Paper 105119.^9",
    "[5] Furgale, P., and Barfoot, T. D., “Visual Teach and Repeat for Long-Range Rover Autonomy,” Journal of "
    "Field Robotics, 2010.^13",
    "[6] Espejel, C., “LORS-101,” International Astronautical Congress, IAC-20, 2020.^13",
    "[7] Sasaki, T., et al., arXiv:2008.07157, 2020.^13",
    "[8] Atha, D., et al., “ShadowNav: Autonomous Global Localization for Lunar Navigation in Darkness,” "
    "arXiv:2405.01673, 2024.^9",
    "[9] Hemmi, R., et al., “LROC NAC-derived Meter-scale Topography of the Moon's South Polar Landing Sites,” "
    "Planetary Science Journal, Vol. 6, 2025, Paper 264.^26",
    "[10] Allan, M., et al., “Planetary Rover Simulation for Lunar Exploration Missions,” IEEE Aerospace "
    "Conference, 2019.^26",
    "[11] Minton, D. A., et al., “The Equilibrium Size-Frequency Distribution of Small Craters Reveals the "
    "Effects of Distal Ejecta on Lunar Landscape Morphology,” Icarus, 2019.^26",
    "[12] Xu, X., et al., “Photometric Correction of Chang'E-1 IIM Data with Hapke Model,” Remote Sensing, "
    "Vol. 12, No. 22, 2020, Paper 3676.^26",
    "[13] Goldberg, S. B., Maimone, M. W., and Matthies, L., “Stereo Vision and Rover Navigation Software for "
    "Planetary Exploration,” IEEE Aerospace Conference, 2002.",
    "[14] Bluethmann, W., “VIPER Rover Overview and Mobility and Hardware,” Lunar Surface Innovation "
    "Consortium, NTRS 20240013903, 2024.",
]
for r in refs:
    p = para(r, align=WD_ALIGN_PARAGRAPH.LEFT, size=10)
    p.paragraph_format.left_indent = Inches(0.3)
    p.paragraph_format.first_line_indent = Inches(-0.3)
    p.paragraph_format.space_after = Pt(3)

# ------------------------------------------------------------------ future work
doc.add_page_break()
p = doc.add_paragraph()
runs(p, "Future work (not part of the draft)", font=SANS, size=14, bold=True)
p = doc.add_paragraph()
runs(p, "Each item is numbered as it appears in the draft. Items 1 to 6 are team decisions; the rest are tasks. "
        "Lantern's batch runs supply the section's numbers, and the blockchain stays out.", font=SANS, size=9.5)

GROUPS = [
    ("Decisions for the team", True, [
        ("1", "The team baseline of 7.4 cm/s covers only 5.9 km in 22 h, short of the 7 km sortie, which needs "
              "8.8 cm/s. Reconcile the two.", "4.1", "Kellen, area 2"),
        ("2", "Agree the top speed. The draft proposes 15 cm/s.", "4.1", "Area 4"),
        ("3", "Reconcile the 270 W average load the battery allows with the 205 W a 3 h, 1.5 kW recharge allows.",
         "4.1", "Area 5"),
        ("4", "Set the drill-site position limit from deposit size and spectrometer footprint. It selects the "
              "5 m or 10 m column of Table 1.", "4.1", "Area 1"),
        ("5", "Add the star tracker and inertial unit to the team baseline.", "4.1", "Kellen, area 6"),
        ("6", "The workshop report [1] advises against the word “prospecting” (Finding 1) and says complex "
              "rovers should serve only as final verification (Finding 6). Decide whether the proposal answers "
              "this, given the project's name and rover-led design.", "All", "Kellen"),
    ]),
    ("You", False, [
        ("7", "Run the Lantern batch: each fix spacing in Table 1, with and without map refinement, one to five "
              "Scouts. Produce Figure 1a and 1b.", "4.5"),
        ("8", "Find a primary source for VIPER's 10 cm/s wheel speed and 0.8 cm/s average speed.", "4.1"),
        ("9", "Read Atha et al. 2024 [8] in full before citing it or any TRL above 3. Complete authors and titles "
              "of [4] and [8].", "4.6"),
        ("10", "The 95th-percentile values in Table 1 (2.8, 3.0, 8.4 m) assume normally distributed final errors; "
               "check them against the distributions in [2, Fig. 13]. The linear 2% drift term is a simple bound, "
               "not a fitted model. ShadowNav's reported uncertainty is the square root of the largest covariance "
               "eigenvalue, not radial error; keep the two apart.", "4.1"),
        ("11", "Settled: a fix needs no stop, since images are taken while driving the half circle. Quote the "
               "driving a fix adds from the Lantern batch.", "4.1"),
        ("12", "Define the rule for adding a crater to the map (sightings, sorties, distance) and how its size is "
               "estimated from a partial rim.", "4.2"),
        ("13", "Read and complete [5] Furgale and Barfoot (teach-and-repeat), [6] Espejel, LORS-101 (lunar "
               "resource classification), and [7] Sasaki et al. (localizability maps). Search once more for "
               "crater-map refinement in PSRs; the 16 Nov searches found none.", "4.2–4.4"),
        ("14", "Set the reading threshold for a candidate deposit, and the deposit size it implies.", "4.3"),
        ("15", "Choose how the dock is registered to the orbital map (for example orbital imaging of the dock, or "
               "fixes on the rim) and its accuracy.", "4.1"),
    ]),
    ("Calvin", False, [
        ("16", "Count craters at two or three candidate PSRs from orbital imagery (ShadowCam images PSRs at about "
               "1.7 m per pixel; check), for Figure 1a.", "4.4"),
        ("17", "Choose units and fill in mass, power, volume and data rate for the cameras and lamp, lidar, star "
               "tracker, inertial unit and flight computer, plus the size of a crater-map update per sortie.", "4.1"),
        ("18", "Link budget from Scout through beacons and tower to Earth, and the time to send a 30 GB backlog.",
         "4.1"),
        ("19", "Establish the lidar's rock detection range from the 1.6 m mast.", "4.1"),
    ]),
    ("Lantern", False, [
        ("20", "Done: map refinement logs unmatched rims per sortie and merges them at the dock under the rule "
               "from item 12.", "4.2"),
        ("21", "Done: the other Scout searches the area around a reported find, sized by both position bounds, "
               "on a later sortie.", "4.3"),
        ("22", "Run on terrain not selected for gentle slopes and on regions long enough for a 7 km sortie.", "4.5"),
        ("23", "Compute slope at the map's native 5 m spacing, or label 0.25 m slopes as interpolated. Turn rocks "
               "on.", "4.5"),
        ("24", "Set the camera height to the Scout's 1.6 m mast with the lamp below it.", "4.5"),
        ("25", "For the video and prototype, show the rovers as Scouts and remove the chain, Monad and hackathon "
               "interface.", "4.5"),
        ("26", "Read and complete [9] to [12] before citing them.", "4.5"),
    ]),
]
for title, has_with, items in GROUPS:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.keep_with_next = True
    runs(p, title, font=SANS, size=11, bold=True)
    ncol = 4 if has_with else 3
    t = doc.add_table(rows=1 + len(items), cols=ncol)
    w = [Inches(0.35), Inches(4.7), Inches(0.65), Inches(0.8)] if has_with else [Inches(0.35), Inches(5.35), Inches(0.8)]
    hdr = ("#", "Item", "Section", "With")[:ncol]
    for j, h in enumerate(hdr):
        t.cell(0, j).width = w[j]
        cell_text(t.cell(0, j), h, font=SANS, size=9, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
    for i, it in enumerate(items, start=1):
        for j, txt in enumerate(it):
            t.cell(i, j).width = w[j]
            cell_text(t.cell(i, j), txt, font=SANS, size=9, align=WD_ALIGN_PARAGRAPH.LEFT)
    borders(t)
    for row in t.rows[:-1]:
        for c in row.cells:
            for cp in c.paragraphs:
                cp.paragraph_format.keep_with_next = True

p = doc.add_paragraph()
p.paragraph_format.space_before = Pt(8)
runs(p, "Also: log this draft in the team AI log. Lantern's code was largely written with AI agents, which the "
        "disclosure must state if Lantern appears in the proposal or video.", font=SANS, size=9.5)

doc.core_properties.title = "PROSPECT Area 3 Draft: Navigation and Autonomy in Permanent Shadow"
doc.save(OUT)
print("saved", OUT)
