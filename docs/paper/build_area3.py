"""Build the revised area 3 draft as .docx, in the original PDF's layout.

    python docs/paper/results.py                                              # numbers and Figure 1 from the batches
    python docs/paper/build_area3.py docs/paper/area3-navigation-draft.docx  # writes the .docx and a .md reading copy beside it
"""
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Inches, RGBColor

OUT = sys.argv[1]
HERE = Path(__file__).parent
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


def fix_widths(table, widths):
    """Set the column widths in the table grid too: Word reads the cells, LibreOffice the grid."""
    table.autofit = False
    for col, w in zip(table.columns, widths):
        col.width = w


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


# ------------------------------------------------------------------ results
# Lantern's numbers come from docs/paper/results.py. Until every batch is complete each one prints as
# a highlighted [pending] with open item 7.
R = json.loads((HERE / "results.json").read_text())
DONE = R["complete"]


def num(fmt, *path):
    """The result at path (method, group, key), or a marked gap while the batches run."""
    if not DONE:
        return "==[pending]==^7"
    v = R
    for k in path:
        v = v[k]
    return fmt.format(**v) if isinstance(v, dict) else fmt.format(v)


def total(method, dens, spacing, drift, key="home"):
    """A count summed over Table 1's cells."""
    return sum(R[method][f"c{c}-f{f}-d{d}"][key] for c in dens for f in spacing for d in drift)


def new(key):
    """Scouts home out of those flown on new crater fields, from results.json."""
    return "{home} of {n}".format(**R["new_fields"][key])


def both(which):
    """Scouts home at 3% drift on new crater fields, the lidar and side-camera sorties together."""
    a, b = R["new_fields"][f"lidar-{which}"], R["new_fields"][f"side-{which}"]
    return f"{a['home'] + b['home']} of {a['n'] + b['n']}"


ADDED = "the lidar, or side cameras and routes planned past craters,"

# The passages that read the results; rewrite them when the numbers change their meaning.
RESULT_TEXT = LIMITS_TEXT = SIDE_TEXT = COST_TEXT = LIDAR_TEXT = SHARED_TEXT = MISS_TEXT = CLOSING_TEXT = VIEW_TEXT = "==[Written when the batches are complete.]==^7"
if DONE:
    P, J, W, GAIN = R["published"], R["joint"], R["side"], R["side_vs_joint"]
    ALL_F, NEAR = (80, 108, 348), (80, 108)
    lost = 54 - total("joint", (106, 336, 1540), ALL_F, (2, 3))
    lost_sparse = 18 - total("joint", (106,), ALL_F, (2, 3))
    lost_far = 12 - total("joint", (336, 1540), (348,), (2, 3))
    RESULT_TEXT = (
        f"At 1% drift the published method returned {P['d1']['home']} of 27, including "
        f"{total('published', (336, 1540), ALL_F, (1,))} of 18 on ground with at least 336 craters per km{{sup:2}}. "
        "From 2% drift it returned none, whatever the crater density or the distance between fixes. Map-wide "
        f"matching returned {J['d1']['home']} of 27 at 1% drift, {J['d2']['home']} at 2%, {J['d3']['home']} at 3% and "
        f"{J['d4']['home']} at 4%. Of its {lost} losses at 2% and 3%, {lost_sparse} were on the sparsest ground and "
        f"{lost_far} of the others had fixes 348 m apart. Every Scout the published method returned, map-wide matching "
        "returned too. At 2% drift, 86% of fix images showed the planned landmark with map-wide matching, against "
        f"26% with the published method. Fewer Scouts got lost: {108 - J['all']['past10']} of 108 never passed 10 m of "
        f"error, against {108 - P['all']['past10']}. Of the {J['all']['past10']} that did, {J['all']['back5']} got back "
        f"below 5 m, against {P['all']['back5']} of {P['all']['past10']}. Past 20 m, {J['all']['past20_home']} of "
        f"{J['all']['past20']} came home, against none of {P['all']['past20']}.")
    # 86% and 26%: images_showing_landmark_pct at 2% drift, docs/paper/figures/paper6-base-vs-paper6-all_numbers.csv
    LIMITS_TEXT = (
        "The target PSR must have at least 336 mapped craters per km{sup:2} (10 m and larger), and odometry drift must be 2% "
        "or less, or 3% with the additions of Section 4.2. At this crater density, with fixes planned every 108 m or "
        f"less, {total('joint', (336, 1540), NEAR, (1, 2, 3))} of 36 Scouts returned at up to 3% drift on the crater fields "
        f"of Table 1, against {total('published', (336, 1540), NEAR, (1, 2, 3))} with the published method. On new crater "
        "fields map-wide matching held at 2% drift, and at 3% with either addition (Table 2).")
    # Beams: Matthies 2022 [19], Table II. The 40 m range is assumed (lidar_nav_range_m in sim/settings.py).
    LIDAR_TEXT = (
        "The lidar needs no lamp and sees 120° of ground. With rims from one scan every 10 m added to the forward "
        f"camera's, {new('lidar-on')} Scouts returned at 3% drift on six new crater fields, against "
        f"{R['new_fields']['lidar-off']['home']} without. We assumed beams 0.33° apart, as in JPL's study of finding craters by "
        "lidar [19], and a range of 40 m.")
    VIEW_TEXT = (
        f"On three new crater fields map-wide matching brought {new('camera-d2')} Scouts home at 2% drift and "
        f"{new('camera-d3')} at 3% (Table 2). More drift calls for a wider view, and the method takes one without change: "
        "rims from side images or lidar scans are matched in the same way.")
    C = R["shared_map"]
    SHARED_TEXT = (
        "The shared map will help Scouts navigate only if they go out of their way to confirm each other's craters, or if "
        "the same area is swept many times. In our simulated campaigns a second Scout confirmed only craters close to its "
        f"own route, and {'five' if C['added'] == 5 else C['added']} craters joined the map in {C['sorties']} sorties, too few to help. Longer detours, "
        "which would take Scouts off their fastest route, were ==not tested==^28.")
    MISS_TEXT = (
        "The two requirements depend on each other. At a site with only 106 craters per km{sup:2}, all 9 Scouts returned at "
        f"1% drift but only {total('joint', (106,), ALL_F, (2, 3))} of 18 at 2% and 3%, so a sparse site would need drift "
        f"close to 1%. At 4% drift the Scouts needed side images. With them, {total('side', (336, 1540), ALL_F, (4,))} of 18 "
        "returned at the denser sites and "
        f"{'none' if total('side', (106,), ALL_F, (4,)) == 0 else total('side', (106,), ALL_F, (4,))} of 9 at the sparse one. "
        "Fixes spaced 348 m apart were less reliable: at the denser sites, at 2% and 3% drift, "
        f"{total('joint', (336, 1540), (348,), (2, 3))} of 12 Scouts returned, against "
        f"{total('joint', (336, 1540), NEAR, (2, 3))} of 24 with closer fixes.")
    CLOSING_TEXT = (
        "A Scout using the published method loses its position when it steers by its own estimate. At 2% odometry drift, none of "
        f"{P['d2']['n']} simulated Scouts returned. Matching every image against the whole crater map brought "
        f"{J['d2']['home']} of {J['d2']['n']} back with the same camera, so we adopt it as PROSPECT's navigation method. In "
        "simulation it works within three limits: at least 336 mapped craters per km{sup:2}, odometry drift of 2% or less, and a fix planned "
        f"every 108 m or less. At 2% drift, {new('camera-d2')} Scouts returned on new crater fields. Adding {ADDED} "
        f"raises the drift limit to 3%, where {both('on')} returned. At 4% drift side cameras raised the number returning from "
        f"{J['d4']['home']} to {W['d4']['home']} of {W['d4']['n']}. Deposits logged by returning Scouts were placed within "
        f"{J['finds_home']['p95']:.0f} m in 95% of cases, which gives a second Scout a small area to search before drilling.")
    mid = [sum(x[f"d{d}"]["home"] for d in (2, 3)) for x in (J, W)]
    SIDE_TEXT = (
        f"At 4% drift, where only 35% of forward fix images showed the planned landmark, {W['d4']['home']} of 27 Scouts "
        f"returned, against {J['d4']['home']} without side images. "
        f"At 2% and 3% side images made little difference, {mid[1]} of 54 against {mid[0]}. Taking them along the whole drive, "
        "with the routes out and home planned from crater to crater, "
        f"brought {new('side-on')} Scouts home at 3% drift on six new crater fields, against "
        f"{R['new_fields']['side-off']['home']} without.")
    # 35%: images_showing_landmark_pct at 4% drift, paper6-base-vs-paper6-all_numbers.csv
    COST_TEXT = (
        "The simulation charges no time, energy or wheel slip for the side images. The "
        f"median sortie lasts {W['all']['hours_median']:.0f} h before drilling and has {W['all']['images_median']:.0f} image "
        "positions. One camera pair could turn on the mast, as VIPER's navigation cameras do [16]; at ==an assumed 5° per "
        f"second==^32 this lengthens the sortie to {W['all']['hours_turn']:.0f} h. If each image needs the 1 min "
        f"stop planned in [8], three images in turn lengthen it to {W['all']['hours_3min']:.0f} h, beyond the 22 h sortie, "
        f"while three cameras exposing together need {W['all']['hours_1min']:.0f} h, or "
        f"{R['new_fields']['side-on']['hours_1min']:.0f} h with side images along the whole drive. ==We therefore propose two fixed side "
        "cameras, each a stereo pair with its own lamp, at a cost in mass and power==^32. "
        "==The lidar's mass, power and computing load are not yet counted==^17.")
    assert GAIN["d4"]["lost"] == 0 and total("side", (336, 1540), ALL_F, (4,)) == W["d4"]["home"]
    assert W["all"]["hours_3min"] > 22 > W["all"]["hours_1min"]
    assert total("published", (336, 1540), NEAR, (2, 3)) == 0 and J["c106-d1"]["home"] == 9 and J["d4"]["home"] <= 1
    assert sum(P[f"d{d}"]["home"] for d in (2, 3, 4)) == 0
    assert P["all"]["past20_home"] == 0
    assert 3 * R["cells"] + sum(v["n"] for v in R["new_fields"].values()) + R["shared_map"]["sorties"] > 500
    assert R["new_fields"]["side-on"]["hours_1min"] < 22


STOP_TEXT = (f"The median sortie takes {R['joint']['all']['images_median']:.0f} forward images: at one minute each, "
             f"{R['joint']['all']['images_median'] / 60:.1f} h of the 22 h." if DONE else "==[pending]==^7")


def homes(method, group, of=False):
    return num("{home} of {n}" if of else "{home}", method, group)


# ------------------------------------------------------------------ note box
p = doc.add_paragraph()
runs(p, "Reference draft for area 3, written with AI assistance on 16 Nov 2026 and revised on 24 Dec 2026 "
        "around Lantern's results. Under the team brief, no AI-written sentence enters the proposal: "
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
     "charge and tie every measurement to a known position. ShadowNav, developed at JPL, finds a rover's "
     "position in darkness by matching lamp-lit crater rims to an orbital map [2, 8]. Its authors tested it "
     "along fixed paths and left open how it behaves when the rover steers by its own estimate, and how it "
     "recovers from errors above 10 m [8].")
para("Our simulator, Lantern, answers both in over 500 sorties steered from rendered lamp-lit images. "
     "At 2% odometry drift the published method brought "
     f"{'none of 27' if DONE else homes('published', 'd2', True)} Scouts home. PROSPECT matches every image against the "
     f"whole crater map, and brought {homes('joint', 'd2')} home. Of the {num('{past10}', 'joint', 'd2')} that "
     f"passed 10 m of error, {num('{back5}', 'joint', 'd2')} got back below 5 m, against "
     f"{num('{back5} of {past10}', 'published', 'd2')} with the published method. Adding {ADDED} brought {both('on')} home "
     f"at 3% drift on new crater fields, against {both('off')} without. Around this method we build a campaign from one "
     "dock: (1) a crater map refined over sorties and shared between Scouts, (2) a resource map in which a second Scout "
     "confirms each find before drilling, and (3) mapped crater counts to select the target crater.")

heading("4.1 A Sortie", 12)
para("VIPER's wheels were designed to turn at 10 cm/s, but because each drive segment is planned by operators "
     "on Earth, its average speed over a mission day is about 0.8 cm/s [14, 20]. The Scouts instead operate "
     "in sorties, round trips from the charging dock on the crater rim into the PSR and back. A baseline "
     "sortie, consisting of a 1.5 km descent, a 4 km survey with drilling at two sites, and the return, covers "
     "about 7 km in 22 h. This is an average of ==8.8 cm/s==^1, roughly eleven times VIPER's rate, and requires "
     "the Scouts to plan and execute their own drives. We baseline a top speed of ==15 cm/s==^2.")
para("A Scout leaves the dock and drives a planned route, avoiding hazards detected by its lidar. At fixed "
     "distances it takes a position fix on a landmark crater. Along the way it logs every crater rim missing "
     "from the map and reads its neutron spectrometer every 5 m. It turns back after 5.5 km, or earlier if its "
     "energy falls to the amount needed to reach the dock with a 25% reserve. At the dock, crater sightings "
     "from all Scouts are merged into the shared map, and each candidate deposit is assigned to a different "
     "Scout, which searches for it before surveying new ground. Only confirmed deposits are drilled.")
para("Odometry, the Scout's running estimate of its position from its wheels, cameras and inertial sensors, drifts by "
     "about 2% of the distance travelled [2], or about 140 m over a sortie. Wheels alone can drift by 10% or more [18]. Heading "
     "comes from ==a star tracker and inertial measurement unit==^5, which crater matching does not provide "
     "[2]. A lamp mounted below the stereo cameras casts a shadow beyond the near rim of each crater ahead, "
     "and the detected rims are matched to the orbital map. Each sortie starts from the dock, whose position "
     "is ==registered to the orbital map==^15; any error in that registration is shared by every sortie and by "
     "every Scout. When a fix is due, the Scout drives a half circle 10 m outside a crater 7.5 to 20 m across, "
     "the size range ShadowNav detects reliably [8], and images it every 10 m ==without stopping==^11. If no "
     "rim is detected, it completes the circle once, then fixes at the next landmark on its route.")
para("We set the distance between fixes from ShadowNav's published accuracy. The error is modelled as "
     "{i:e}({i:d}) = {i:e}{sub:fix} + 0.02{i:d}, where {i:d} is the distance driven since the last fix and "
     "{i:e}{sub:fix} the ==95th-percentile error after a fix==^10 [2]. A 10 m limit then requires a fix every "
     "348 m, or every 80 m on the traverse where craters missing from the map caused false matches; "
     "==a 5 m limit==^4 requires one every 108 m. This model assumes that every fix succeeds. Section 4.2 shows "
     "that at 2% drift this fails once a Scout steers by its own estimate, so we tested all three distances over whole "
     "sorties. With our method, driving the fixes took "
     f"{num('{:.0%}', 'joint', 'f80', 'circle_share')} of the distance driven at 80 m, "
     f"{num('{:.0%}', 'joint', 'f108', 'circle_share')} at 108 m and "
     f"{num('{:.0%}', 'joint', 'f348', 'circle_share')} at 348 m, and "
     f"{homes('joint', 'f80')}, {homes('joint', 'f108')} and {homes('joint', 'f348')} of 36 Scouts returned. The first two "
     "differ little in practice: the Scout must wait for the next landmark on its route, so a sortie started 28 and 26 half circles on average.")
para("A forward lidar maps ==rocks==^19, crater interiors and steep slopes ahead of the Scout. It guides driving and "
     "can also find position (Section 4.2). The mass, power, "
     "volume and data rates of the navigation sensors are given in the ==system budget==^17. Although the "
     "battery holds 7.9 kWh, the dock's 3 h recharge at 1.5 kW supplies 4.5 kWh, which limits the average "
     "load to ==about 205 W==^3. Contact with Earth may be lost for up to 11 days, about eight sortie cycles, "
     "during which the Scouts and dock store about 30 GB of data ==until it can be sent==^18, and each Scout "
     "follows rules fixed before launch.")

heading("4.2 Keeping Position over a Whole Sortie", 12)
para("ShadowNav scores each image against one planned landmark and takes that landmark's mapped position as "
     "exact [8]. On a path that keeps the camera on the landmark, as in its authors' tests, this works: in 30 "
     "simulated replays of 7 km at 2% drift, our implementation never exceeded 20 m of error after a fix. A Scout has no such "
     "path. It places its half circle and aims its camera from its own estimate, so an error in position "
     "becomes an error in where it looks. In tests of a single half circle, a Scout that began 3 m off ended "
     "1.3 m off, but one that began 10 m off ended 9.4 m off, and only 14% of the rim points it detected "
     "belonged to its landmark. The rest were matched to that landmark all the same. In complete sorties at 2% "
     f"drift, {num('all {past10}', 'published', 'd2')} Scouts passed 10 m of error, "
     f"only {num('{back5}', 'published', 'd2')} ever returned below 5 m, and none came home. A lost Scout does not know "
     f"that it is lost: the filter's own 95% bound had a median of {num('{:.0f} m', 'published', 'd2', 'bound_median')}, "
     f"while the error at the end had a median of {num('{:.0f} m', 'published', 'd2', 'end_median')}.")
para("PROSPECT's Scouts match every image against the whole crater map instead. NASA's LunarNav also matches "
     "craters to a whole map, but in daylight and without correcting it [23]. Each detected rim is compared "
     "with every mapped crater near the Scout, not only the planned landmark. Each mapped crater carries its "
     "own position error, which is corrected as the crater is seen again, so the Scout's position and its map "
     "improve together. Each rim may also belong to a crater the map lacks, or be a false detection; the Scout "
     "keeps up to 120 alternative matchings open until later images settle them. Images taken between fixes "
     "are used in the same way. This is simultaneous localization and mapping (SLAM) started from an orbital "
     "map rather than an empty one. Its parts are established in robotics [21, 22]; we have found no earlier use of "
     "it with lamp-lit crater rims, though ShadowNav's authors plan to study a related estimator [8]. It needs no added sensor, and ==its load on a flight computer has yet to be "
     "measured==^17.")

para("Figure 1 and Table 1 compare the methods over the same 108 sorties, on the same ground and with the "
     f"same drift. The published method brought {homes('published', 'all')} Scouts home and map-wide matching "
     f"{homes('joint', 'all')}. " + RESULT_TEXT)

# Figure 1
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.keep_with_next = True
p.paragraph_format.space_after = Pt(2)
if DONE:
    p.add_run().add_picture(str(HERE / "figures" / "section4_fig1.png"), width=Inches(6.5))
else:
    runs(p, "==[Figure 1 is drawn when both batches are complete]==^7")
    box(p, style="dashed", color="A0A0A0")
para("Figure 1. Simulated 7 km sorties, 27 per method at each drift rate. (a) True position error at 2% drift: each "
     "Scout (thin) and the median (thick), without side images. A Scout within 20 m of the dock is assumed to find it. (b) Scouts "
     "home with the 25% reserve, by method, with the number of Scouts above each bar.", align=WD_ALIGN_PARAGRAPH.CENTER)

# Table 1: Scouts home out of 9, by drift, for each crater density and each distance between fixes
def pair(group):
    return (f"{R['published'][group]['home']} → {R['joint'][group]['home']} → {R['side'][group]['home']}" if DONE else "==[pending]==")


rows = [("", "1% drift", "2% drift", "3% drift", "4% drift")]
rows += [(f"{c:,} craters per km{{sup:2}}", *(pair(f"c{c}-d{d}") for d in (1, 2, 3, 4))) for c in (106, 336, 1540)]
rows += [(f"Fix every {f} m", *(pair(f"f{f}-d{d}") for d in (1, 2, 3, 4))) for f in (80, 108, 348)]
t = doc.add_table(rows=len(rows), cols=5)
t.alignment = WD_TABLE_ALIGNMENT.CENTER
widths = [Inches(2.0)] + [Inches(1.0)] * 4
for i, row in enumerate(rows):
    for j, txt in enumerate(row):
        c = t.cell(i, j)
        c.width = widths[j]
        cell_text(c, txt, bold=(i == 0), align=WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER)
        c.paragraphs[0].paragraph_format.keep_with_next = True
fix_widths(t, widths)
borders(t)
cap = para("Table 1. Scouts home with the reserve out of 9, published method → map-wide matching → map-wide matching with "
           "side images. The upper rows "
           "pool the three fix distances, the lower rows the three crater densities (craters 10 m and larger)." + ("" if DONE else "^7"),
           align=WD_ALIGN_PARAGRAPH.CENTER)
cap.paragraph_format.space_before = Pt(4)
cap.paragraph_format.space_after = Pt(12)

para("The published method does not fail because of the map error we assume. We place mapped craters with an "
     "error of 1.3 m (one standard deviation, per axis), from the scatter between experts who marked craters "
     "of similar size in pixels [15]. Even with an exact map, the published method brought none of 6 Scouts "
     "home at 2% drift.")

para(VIEW_TEXT)

para("The first addition is one image ==50° to each side==^32 at each image position of a fix. The three show 160° "
     "of ground instead of 60°. " + SIDE_TEXT)
para(LIDAR_TEXT)

# Table 2: the sorties on new crater fields, kept apart from Table 1 because they are different sorties
if DONE:
    rows = [("New crater fields", "Position found with", "Drift", "Scouts home"),
            ("Three fields", "Forward camera", "2%", new("camera-d2")),
            ("The same three", "Forward camera", "3%", new("camera-d3")),
            ("Six other fields", "Forward camera", "3%", new("lidar-off")),
            ("The same six", "Forward camera and lidar", "3%", new("lidar-on")),
            ("Six fields, two as above", "Forward camera", "3%", new("side-off")),
            ("The same six", "Side cameras, crater routes", "3%", new("side-on"))]
    t = doc.add_table(rows=len(rows), cols=4)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = [Inches(1.9), Inches(2.1), Inches(0.8), Inches(1.2)]
    for i, row in enumerate(rows):
        for j, txt in enumerate(row):
            c = t.cell(i, j)
            c.width = widths[j]
            cell_text(c, txt, bold=(i == 0), align=WD_ALIGN_PARAGRAPH.LEFT if j < 2 else WD_ALIGN_PARAGRAPH.CENTER)
            c.paragraphs[0].paragraph_format.keep_with_next = True
    fix_widths(t, widths)
    borders(t)
    cap = para("Table 2. Separate sorties on crater fields not used in Table 1, all with map-wide matching, at 336 and 1,540 "
               "craters per km{sup:2} and fixes every 80 or 108 m (Sections 4.2 and 4.5).", align=WD_ALIGN_PARAGRAPH.CENTER)
    cap.paragraph_format.space_before = Pt(4)

para(COST_TEXT)

heading("4.3 A Crater Map Refined over Repeated Sorties", 12)
para("The orbital elevation models available for PSRs resolve 0.5 to 5 m per pixel [2], so many craters the "
     "Scouts detect are absent from the map. These gaps matter. On the sparsest ground, we examined four "
     "wrong matches in detail. In each, the Scout had taken a real crater 7.9 or 9.4 m across, just under the "
     "10 m our orbital map resolves, for the mapped landmark beside it. Such craters are ones a Scout can add "
     "to the map. Reusing newly observed landmarks on later traverses is the basis of the teach-and-repeat "
     "navigation demonstrated for planetary rovers ==[5]==^13, and PROSPECT's operations suit it: each Scout "
     "makes about 16 sorties a month from one dock, along a shared descent corridor and adjacent survey lines.")
para("Each Scout logs the estimated position and size of every rim it cannot match. At the dock, these "
     "detections are compared across sorties and between Scouts, and a crater enters the shared map once "
     "==two independent sightings agree==^12. A crater added in this way inherits the position error of the "
     "Scouts that observed it, and its size must be estimated from a partial rim. This follows the workshop "
     "recommendation that resource maps be refined throughout the campaign [1]. " + SHARED_TEXT)

heading("4.4 A Resource Map That Records Position Confidence", 12)
para("Before a deposit is drilled, a second Scout must find it again, so the resource map has to record how well each "
     "reading's position is known. Each Scout stores its estimated position with every spectrometer reading, along with "
     "the radius within which it is 95% sure of that position. When a reading exceeds ==the threshold for a candidate "
     "deposit==^14, a second Scout searches the area on a later sortie, over a distance set by both Scouts' radii. A "
     "matching reading confirms the deposit, which can then be drilled for ground truth [1]. If the search finds "
     "nothing, the deposit is rejected. Mining on Earth also classifies resources by the strength of the evidence, and "
     "a lunar version has been proposed ==[6]==^13. The use of one robot to find a resource and another to return to it "
     "has been studied in [3].")
para("Only readings from Scouts that return to the dock enter the map. In our simulated sorties with map-wide matching, "
     f"Scouts that returned had logged {num('{n}', 'joint', 'finds_home')} candidate deposits, and 95% of these were "
     f"within {num('{:.0f} m', 'joint', 'finds_home', 'p95')} of their true location. Their 95% radius contained their "
     f"true position for {num('{:.0%}', 'joint', 'inside_home')} of the sortie (median). For Scouts that missed the dock "
     f"the figure was {num('{:.0%}', 'joint', 'inside_lost')}, so their readings cannot be placed on the map. A second "
     "Scout will not detect an error in the dock's own position, because every Scout starts from the same dock and all "
     "readings shift by the same amount. The dock's position must therefore be ==measured separately==^15.")

heading("4.5 Navigation Limits for Site Selection and Mobility", 12)
para("This section turns the results of Section 4.2 into two requirements, one for choosing the target PSR and one for "
     "the Scout's odometry. " + LIMITS_TEXT)
para(MISS_TEXT)
para("To apply the first requirement, ==craters will be counted in orbital images of each candidate PSR==^16. Similar maps "
     "of where a rover can locate itself have been used to plan rover paths [7], and here they would be used to "
     "choose the site. The method could also be used at night elsewhere on the Moon, wherever the map holds enough "
     "craters.")

heading("4.6 Lantern: Simulating the Workflow", 12)
para("Lantern is the simulator that produced the results above. In ShadowNav's own tests the camera's path was set in "
     "advance, on rendered images along three simulated traverses [2] and on simulated and night-time field images [8]. "
     "In Lantern the Scout steers by its own position estimate, as it would on the Moon, so an error in the estimate "
     "changes where it drives and what its camera sees next. This is how the Scouts in Section 4.2 became lost.")
para("The ground is built as current lunar rover simulators build it [10], from the LOLA elevation map of the site [4] "
     "with fractal roughness added below the map's resolution [4] and craters added at densities reported for the Moon "
     "[11]. At each fix, Lantern renders the lamp-lit view from the Scout's 1.6 m mast, using ShadowNav's camera "
     "geometry [8] and the reflectance of lunar soil [12], and detects crater rims in the image. A simulated lidar finds "
     "hazards ahead [13], and routes stay within VIPER's 15° slope limit [14]. Odometry drift follows ShadowNav's model "
     "[8].")
para("We compared Lantern with published data in two ways. On the ground covered by a 1 m elevation model of a south-pole site [9], 15% to 21% of the terrain is steeper than 15°, and Lantern's version of the same ground gives 18% before craters are added. We also ran our copy of the published method on "
     "a 621 m traverse with an exact map and 2% drift. Its mean error was 3.7 m, and its authors report 2.1 to 4.2 m on "
     "three similar traverses [8, Table 2].")
para("The results have several limits. All sorties are in one PSR, and those in the tables are each a Scout's first. Table 1 uses three crater fields and one sortie for "
     "each combination of conditions, so a difference of one or two Scouts in a cell means little^29. The odds "
     "that a detected rim is real were fitted on rendered craters in one of the three fields, and have not been checked "
     "on lunar images^30, although the method also held on new fields (Table 2). Drift points in one direction for a whole sortie, as in ShadowNav's "
     "model, and heading is exact, whereas real wheel slip changes with slope. ==Rocks are left out==^23, and so is the "
     "time for drilling. Side images were tried only at 50°, and we cannot yet say whether the wider view helps or "
     "simply having three images^32.")
para("The Scouts are also too confident in their position. Averaged over all Scouts using map-wide matching, the 95% "
     f"radius contained the true position for only {num('{:.0%}', 'joint', 'd2', 'inside_mean')} of the sortie at 2% drift "
     f"and {num('{:.0%}', 'joint', 'd3', 'inside_mean')} at 3%, mostly because the radius stays small when a Scout is "
     f"lost. Side images raised these to {num('{:.0%}', 'side', 'd2', 'inside_mean')} and "
     f"{num('{:.0%}', 'side', 'd3', 'inside_mean')}. Each Scout also assumes 2% drift whatever the true value, which may "
     "explain some of the losses at 4%^31.")

heading("4.7 Technology Readiness and Risk", 12)
para("NASA rates the maturity of a technology on a scale of technology readiness levels (TRL), from 1, where research is "
     "beginning, to 9, where the technology has flown successfully. At TRL 2 a practical use has been proposed with "
     "little experimental proof, at TRL 3 a proof of concept is built and studied, and at TRL 4 components are tested "
     "together [17].")
para("ShadowNav has been tested in simulation [2] and on real night-time stereo images from a field test [8], "
     "which we assess as TRL 3, with [8] ==possibly supporting TRL 4==^9. Map-wide matching has run only in "
     "simulation, on rendered images, and we assess it ==at TRL 2==^9, as we do map refinement and deposit "
     "checks. ==The next step is to run it on night-time images of real craters, which the team's Earth mock-up "
     "could collect==^30. The principal risks are odometry drift above the rate the method tolerates, a crater "
     "floor with too few mapped craters, a Scout whose bound is wrong, a dock registration error shared by all "
     "Scouts, and lamp and computer loads beyond the energy budget. They are addressed respectively by a drift "
     "requirement on the odometry, by crater density as a site-selection criterion, by confirming every "
     "find with a second Scout, by the choice of registration method, and by the energy budget.")

heading("4.8 Summary and Next Steps", 12)
para(CLOSING_TEXT)
para("Three actions follow for the team. The first is to ==count mapped craters==^16 at each candidate PSR and set a drift "
     "limit of 2% for the odometry, or 3% with either addition. The second is to test map-wide matching on ==night-time images of real "
     "craters==^30 and time it on a ==flight-class computer==^17. The third is to repeat the sorties in ==other PSRs, "
     "with drift that changes direction==^29, and to choose between fixed and turning side cameras once the ==exposure time of each image==^11 "
     "is known.")

# ------------------------------------------------------------------ references
heading("References", 12)
refs = [
    "[1] Morris, G., and Sowers, G., “Lunar Polar Prospecting Workshop: Findings and Recommendations,” "
    "Space Resources Roundtable and Lunar Exploration Analysis Group, Colorado School of Mines, Golden, CO, Aug. 2018.",
    "[2] Cauligi, A., Swan, R. M., Ono, H., Daftry, S., Elliott, J., Matthies, L., and Atha, D., “ShadowNav: "
    "Crater-Based Localization for Nighttime and Permanently Shadowed Region Lunar Navigation,” IEEE Aerospace "
    "Conference, 2023, arXiv:2301.04630.",
    "[3] Martinez Rocamora, B., Jr., Kilic, C., Tatsch, C., Pereira, G. A. S., and Gross, J. N., “Multi-Robot "
    "Cooperation for Lunar In-Situ Resource Utilization,” Frontiers in Robotics and AI, Vol. 10, 2023, Paper 1149080.",
    "[4] Barker, M. K., Mazarico, E., Neumann, G. A., Smith, D. E., Zuber, M. T., and Head, J. W., “Improved LOLA "
    "Elevation Maps for South Pole Landing Sites: Error Estimates and Their Impact on Illumination Conditions,” "
    "Planetary and Space Science, Vol. 203, 2021, Paper 105119.",
    "[5] Furgale, P., and Barfoot, T. D., “Visual Teach and Repeat for Long-Range Rover Autonomy,” Journal of "
    "Field Robotics, Vol. 27, No. 5, 2010, pp. 534–560. doi:10.1002/rob.20342.^13",
    "[6] Espejel, C., “Lunar Ore Reserves Standards 101 (LORS-101), a First Code for the Reporting of Lunar "
    "Exploration Results, Lunar Resources, and Lunar Reserves,” 71st International Astronautical Congress, "
    "Paper IAC-20-E3.2.16, 2020.^13",
    "[7] Sasaki, T., Otsu, K., Thakker, R., Haesaert, S., and Agha-mohammadi, A., “Where to Map? Iterative "
    "Rover-Copter Path Planning for Mars Exploration,” IEEE Robotics and Automation Letters, Vol. 5, No. 2, 2020, "
    "pp. 2123–2130. doi:10.1109/LRA.2020.2970650.",
    "[8] Atha, D., Swan, R. M., Cauligi, A., Bettens, A., Goh, E., Kogan, D., Matthies, L., and Ono, M., “ShadowNav: "
    "Autonomous Global Localization for Lunar Navigation in Darkness,” IEEE Transactions on Field Robotics, Vol. 1, "
    "2024, pp. 213–230. doi:10.1109/TFR.2024.3462391.",
    "[9] Hemmi, R., Inoue, H., Kikuchi, H., Sato, H., Miyamoto, H., Otake, H., and Yamamoto, M., “LROC NAC-derived "
    "Meter-scale Topography of the Moon's South Polar Landing Sites: Digital Terrain Models and Their Quality "
    "Assessments,” Planetary Science Journal, Vol. 6, No. 11, 2025, Paper 264. doi:10.3847/PSJ/ae10a4.",
    "[10] Allan, M., Wong, U., Furlong, P. M., Rogg, A., McMichael, S., Welsh, T., Chen, I., Peters, S., Gerkey, B., "
    "Quigley, M., Shirley, M., Deans, M., Cannon, H., and Fong, T., “Planetary Rover Simulation for Lunar "
    "Exploration Missions,” IEEE Aerospace Conference, 2019. doi:10.1109/AERO.2019.8741780.",
    "[11] Minton, D. A., Fassett, C. I., Hirabayashi, M., Howl, B. A., and Richardson, J. E., “The Equilibrium "
    "Size-Frequency Distribution of Small Craters Reveals the Effects of Distal Ejecta on Lunar Landscape "
    "Morphology,” Icarus, Vol. 326, 2019, pp. 63–87. doi:10.1016/j.icarus.2019.02.021.",
    "[12] Xu, X., Liu, J., Liu, D., Liu, B., and Shu, R., “Photometric Correction of Chang'E-1 Interference Imaging "
    "Spectrometer's (IIM) Limited Observing Geometries Data with Hapke Model,” Remote Sensing, Vol. 12, No. 22, "
    "2020, Paper 3676. doi:10.3390/rs12223676.",
    "[13] Goldberg, S. B., Maimone, M. W., and Matthies, L., “Stereo Vision and Rover Navigation Software for "
    "Planetary Exploration,” IEEE Aerospace Conference, 2002.",
    "[14] Bluethmann, W., “VIPER Rover Overview and Mobility and Hardware,” Lunar Surface Innovation "
    "Consortium, NTRS 20240013903, 2024.",
    "[15] Robbins, S. J., Antonenko, I., Kirchoff, M. R., Chapman, C. R., Fassett, C. I., Herrick, R. R., Singer, K., "
    "Zanetti, M., Lehan, C., Huang, D., and Gay, P. L., “The Variability of Crater Identification among Expert and "
    "Community Crater Analysts,” Icarus, Vol. 234, 2014, pp. 109–131. doi:10.1016/j.icarus.2014.02.022.",
    "[16] Colaprete, A., “Volatiles Investigating Polar Exploration Rover,” Project Implementation Plan, NASA, "
    "NTRS 20210015009, 2021.",
    "[17] NASA, “Technology Readiness Levels,” https://www.nasa.gov/directorates/somd/"
    "space-communications-navigation-program/technology-readiness-levels/, accessed 24 Dec 2026.",
    "[18] Helmick, D. M., Cheng, Y., Clouse, D. S., Bajracharya, M., Matthies, L. H., and Roumeliotis, S. I., “Slip "
    "Compensation for a Mars Rover,” IEEE/RSJ International Conference on Intelligent Robots and Systems, 2005, "
    "pp. 2806–2813. doi:10.1109/IROS.2005.1545178.",
    "[19] Matthies, L., Daftry, S., Tepsuporn, S., Cheng, Y., Atha, D., Swan, R. M., Ravichandar, S., and Ono, M., “Lunar "
    "Rover Localization Using Craters as Landmarks,” IEEE Aerospace Conference, 2022, arXiv:2203.10073.",
    "[20] Fong, T., “VIPER Rover Design and Mission Operations,” Lunar Autonomy Mobility Pathfinder Workshop, "
    "NTRS 20250004148, 2025.",
    "[21] Durrant-Whyte, H., and Bailey, T., “Simultaneous Localization and Mapping: Part I,” IEEE Robotics and "
    "Automation Magazine, Vol. 13, No. 2, 2006, pp. 99–110. doi:10.1109/MRA.2006.1638022.",
    "[22] Montemerlo, M., and Thrun, S., “Simultaneous Localization and Mapping with Unknown Data Association Using "
    "FastSLAM,” IEEE International Conference on Robotics and Automation, 2003, pp. 1985–1991. "
    "doi:10.1109/ROBOT.2003.1241885.",
    "[23] Daftry, S., Chen, Z., Cheng, Y., Tepsuporn, S., Khattak, S., Matthies, L., Coltin, B., Naal, U., Ma, L. M., and "
    "Deans, M., “LunarNav: Crater-based Localization for Long-range Autonomous Lunar Rover Navigation,” IEEE Aerospace "
    "Conference, 2023, arXiv:2301.01350.",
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
runs(p, "Each item is numbered as it appears in the draft. Items 1 to 6 and 32 are team decisions; the rest are tasks. "
        "Lantern's batch runs supply the section's numbers, and the blockchain stays out.", font=SANS, size=9.5)

GROUPS = [
    ("Decisions for the team", True, [
        ("1", "The team baseline of 7.4 cm/s covers only 5.9 km in 22 h, short of the 7 km sortie, which needs "
              "8.8 cm/s. Reconcile the two.", "4.1", "Kellen, area 2"),
        ("2", "Agree the top speed. The draft proposes 15 cm/s.", "4.1", "Area 4"),
        ("3", "Reconcile the 270 W average load the battery allows with the 205 W a 3 h, 1.5 kW recharge allows.",
         "4.1", "Area 5"),
        ("4", "Set the drill-site position limit from deposit size and spectrometer footprint. It selects the "
              "5 m or 10 m limit behind the distance between fixes. Table 1 favours 108 m or less.", "4.1", "Area 1"),
        ("5", "Add the star tracker and inertial unit to the team baseline.", "4.1", "Kellen, area 6"),
        ("6", "The workshop report [1] advises against the word “prospecting” (Finding 1) and says complex "
              "rovers should serve only as final verification (Finding 6). Decide whether the proposal answers "
              "this, given the project's name and rover-led design.", "All", "Kellen"),
        ("32", "Choose how the side images are taken: two fixed side camera pairs with lamps, or one pair on a turning "
               "mast. Give the mass, power and turn rate, and settle item 11 first, since the 1 min stop decides it. "
               "Lantern then needs runs at other side angles, and with three forward images for comparison.",
         "4.2, 4.6", "Areas 5, 6"),
    ]),
    ("You", False, [
        ("7", ("Done: the numbers come from the three 108-sortie batches: published method, map-wide matching, and map-wide matching with side images. To "
               "redraw them, run" if DONE else "Fill in the numbers of the three 108-sortie batches: run")
              + " docs/paper/results.py, then this script.", "4, 4.1–4.5"),
        ("8", "Done: VIPER's nominal drive speed is 10 cm/s [14] and its average, which NASA calls speed made good, is "
              "0.8 cm/s [20]. Its top speed is 20 cm/s in both.", "4.1"),
        ("9", "Read Atha et al. 2024 [8] in full before citing any TRL above 3. Agree the TRL of map-wide matching.",
         "4.7"),
        ("10", "The 95th-percentile errors after a fix (2.8, 3.0 and 8.4 m on traverses 3, 2 and 1) are the mean "
               "plus 1.645 standard deviations of [2, Table 2]. They assume normally distributed final errors; "
               "check them against the distributions in [2, Fig. 13]. The linear 2% drift term is a simple bound, "
               "not a fitted model. ShadowNav's reported uncertainty is the square root of the largest covariance "
               "eigenvalue, not radial error; keep the two apart.", "4.1"),
        ("11", "Settled earlier that a fix needs no stop. Look again: [8, sec. V-D] plans a 1 min stop for each image, "
               "for long exposures, and tests no image taken while moving. Lantern charges no time for images. "
               + STOP_TEXT, "4.1"),
        ("12", "Define the rule for adding a crater to the map (sightings, sorties, distance) and how its size is "
               "estimated from a partial rim.", "4.3"),
        ("13", "Read [5] Furgale and Barfoot in full, from a library: only its abstract has been read. [6] Espejel has "
               "no paper in the congress archive, only an abstract; a 2019 version is sold by AusIMM.", "4.3, 4.4"),
        ("14", "Set the reading threshold for a candidate deposit, and the deposit size it implies.", "4.4"),
        ("15", "Choose how the dock is registered to the orbital map (for example orbital imaging of the dock, or "
               "fixes on the rim) and its accuracy.", "4.1"),
    ]),
    ("Calvin", False, [
        ("16", "Count craters at two or three candidate PSRs from orbital imagery (ShadowCam images PSRs at about "
               "1.7 m per pixel; check), to compare with Table 1.", "4.5"),
        ("17", "Choose units and fill in mass, power, volume and data rate for the cameras and lamp, lidar, star "
               "tracker, inertial unit and flight computer, plus the size of a crater-map update per sortie. Time "
               "map-wide matching on a flight-class processor. To find position, the lidar needs beams 0.33° apart, a range "
               "of 40 m (assumed) and a scan every 10 m.", "4.1, 4.2"),
        ("18", "Link budget from Scout through beacons and tower to Earth, and the time to send a 30 GB backlog.",
         "4.1"),
        ("19", "Establish the lidar's rock detection range from the 1.6 m mast.", "4.1"),
    ]),
    ("Lantern", False, [
        ("20", "Done: map refinement logs unmatched rims per sortie and merges them at the dock under the rule "
               "from item 12.", "4.3"),
        ("21", "Done: the other Scout searches the area around a reported find, sized by both position bounds, "
               "on a later sortie.", "4.4"),
        ("22", "Regions long enough for a 7 km sortie: done. Still to do: terrain not selected for gentle slopes.", "4.6"),
        ("23", "Compute slope at the map's native 5 m spacing, or label 0.25 m slopes as interpolated. Turn rocks "
               "on.", "4.6"),
        ("24", "Done: the camera is at the Scout's 1.6 m mast with the lamp 0.2 m below it.", "4.6"),
        ("25", "For the video and prototype, show the rovers as Scouts and remove the chain, Monad and hackathon "
               "interface.", "4.6"),
        ("26", "Done: [9] to [12], [15] and [18] are complete, and the claims that cite them were checked against copies.",
         "4.1, 4.2, 4.6"),
        ("27", "Done: sources for SLAM [21] and for keeping several matchings open [22], and LunarNav [23] read in full. It "
               "matches craters to an orbital map, mostly in daylight, and does not correct the map. Searches on 24 Dec found no "
               "earlier work that refines a crater map inside a PSR.", "4.2, 4.3"),
        ("28", "Test the shared map with longer detours to confirm craters. With short detours too few craters joined it to "
               "help.", "4.3"),
        ("29", "Repeat each condition with other drift directions and random draws, on the other two PSRs, and with "
               "drift that wanders. Give a confidence range for each share.", "4.6"),
        ("30", "Check the odds that a detected rim is real against night-time images of real craters.", "4.6, 4.7"),
        ("31", "Decide what drift the filter should assume. It assumes 2% [2]; the runs drift at 1% to 4%. Widen its "
               "95% bound until it holds the true position 95% of the time.", "4.6"),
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
    fix_widths(t, w)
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


# ------------------------------------------------------------------ markdown reading copy
def md_runs(p):
    """A paragraph's text with sub/superscripts, italics and highlights kept as HTML or markdown."""
    parts = []
    for r in p.runs:
        t = r.text
        if not t:
            continue
        hl = r.font.highlight_color is not None
        t = f"<sub>{t}</sub>" if r.font.subscript else f"<sup>{t}</sup>" if r.font.superscript else f"*{t}*" if r.italic else t
        if parts and parts[-1][0] == hl:
            parts[-1][1] += t
        else:
            parts.append([hl, t])
    return "".join(f"<mark>{t}</mark>" if hl else t for hl, t in parts)


def write_md(path):
    out = [f"<!-- Written by docs/paper/build_area3.py with {Path(OUT).name}. Edit that script, not this file. -->"]
    level = {15: "# ", 14: "## ", 12: "## ", 11: "### "}
    for b in doc.iter_inner_content():
        if hasattr(b, "rows"):
            rows = [[md_runs(c.paragraphs[0]) for c in r.cells] for r in b.rows]
            rows.insert(1, ["---"] * len(rows[0]))
            out.append("\n".join("| " + " | ".join(r) + " |" for r in rows))
        elif b._p.findall(".//" + qn("w:drawing")):
            out.append("![Figure 1](figures/section4_fig1.png)")
        elif b.text.strip():
            t = md_runs(b)
            if b.runs[0].bold:
                t = level[int(b.runs[0].font.size.pt)] + t
            elif b._p.find(".//" + qn("w:pBdr")) is not None:
                t = "> " + t
            out.append(t)
    path.write_text("\n\n".join(out) + "\n", encoding="utf-8")
    print("saved", path)


write_md(Path(OUT).with_suffix(".md"))
