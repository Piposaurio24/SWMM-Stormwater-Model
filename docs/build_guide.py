"""Build docs/SWMM_Stormwater_Model_project_guide.pdf, the project guide.

    python docs/build_guide.py

Needs the packages in requirements.txt. Runs a small made-up network through SWMM
and draws the figures into docs/figures/ first. Rerun it after each step: update
the STAGES list (step status, details, checkpoint notes), NEXT_ACTIONS and
anything in the sections that changed.
"""

from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pyswmm import Nodes, Simulation
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "SWMM_Stormwater_Model_project_guide.pdf"
FIG_DIR = ROOT / "docs" / "figures"
FIG_PROFILE = FIG_DIR / "guide_hgl_profile.png"
FIG_STATES = FIG_DIR / "guide_pipe_states.png"
FIG_SHORTLIST = FIG_DIR / "shortlist.png"  # drawn by src/shortlist.py
FIG_AREA = FIG_DIR / "study_area.png"  # drawn by src/study_map.py
FIG_SUBS = FIG_DIR / "subcatchments.png"  # drawn by src/subcatchments.py
REPO = "https://github.com/Piposaurio24/SWMM-Stormwater-Model"
BOARD = "https://claude.ai/artifact/BbD9bTf1zfG4FCvD5AxyTP"

INK = colors.HexColor("#191919")
INK_2 = colors.HexColor("#666666")
RULE = colors.HexColor("#e7e7e7")
ACCENT = colors.HexColor("#257de0")
TINT = colors.HexColor("#f3f7fd")
PLANNED = colors.HexColor("#b5b5b5")

# --- the demonstration network ----------------------------------------------
# Made-up numbers, for the figures only: five manholes on one trunk, 400 ft apart.

NODES = [  # name, invert (ft), ground (ft)
    ("MH1", 112.0, 121.0),
    ("MH2", 109.6, 118.2),
    ("MH3", 107.4, 115.2),
    ("MH4", 105.6, 113.0),
    ("MH5", 103.6, 111.8),
]
OUTFALL_INVERT = 101.8
PIPE_LENGTH = 400.0
DIAMETERS = [1.5, 2.0, 2.0, 2.5, 2.5]  # ft
SMALL_STORM, LARGE_STORM = 5.0, 9.0  # peak inflow at every manhole, cfs


def demo_inp(peak: float) -> str:
    """SWMM input for the demonstration trunk, with a triangular inflow at every manhole."""
    names = [n for n, _, _ in NODES] + ["OUT"]
    lines = [
        "[OPTIONS]",
        "FLOW_UNITS CFS",
        "FLOW_ROUTING DYNWAVE",
        "START_DATE 01/01/2026",
        "START_TIME 00:00",
        "END_DATE 01/01/2026",
        "END_TIME 03:00",
        "REPORT_STEP 00:01:00",
        "ROUTING_STEP 5",
        "VARIABLE_STEP 0",
        "[JUNCTIONS]",
        *(f"{n} {inv} {ground - inv} 0 0 0" for n, inv, ground in NODES),
        "[OUTFALLS]",
        f"OUT {OUTFALL_INVERT} FREE",
        "[CONDUITS]",
        *(f"P{k + 1} {names[k]} {names[k + 1]} {PIPE_LENGTH} 0.013 0 0" for k in range(len(NODES))),
        "[XSECTIONS]",
        *(f"P{k + 1} CIRCULAR {d} 0 0 0 1" for k, d in enumerate(DIAMETERS)),
        "[INFLOWS]",
        *(f"{n} FLOW STORM" for n, _, _ in NODES),
        "[TIMESERIES]",
        "STORM 0:00 0",
        f"STORM 0:35 {peak}",
        "STORM 1:30 0",
        "STORM 3:00 0",
        "[COORDINATES]",
        *(f"{n} {k * PIPE_LENGTH} 0" for k, n in enumerate(names)),
    ]
    return "\n".join(lines) + "\n"


def run_demo(peak: float) -> dict:
    """Highest water level (ft) and flooded volume (cubic ft) at each node, and the routing error (%)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "demo.inp"
        path.write_text(demo_inp(peak), encoding="ascii")
        head: dict[str, float] = {}
        with Simulation(str(path)) as sim:
            nodes = list(Nodes(sim))
            for _ in sim:
                for n in nodes:
                    head[n.nodeid] = max(head.get(n.nodeid, -1e9), n.head)
            flooded = {n.nodeid: n.statistics["flooding_volume"] for n in nodes}
        report = path.with_suffix(".rpt").read_text(encoding="utf-8", errors="replace")
        # pyswmm's own figure isn't final until the run has closed
        error = float(report.split("Flow Routing Continuity")[1].split("Continuity Error (%) .....")[1].split()[0])
    return {"head": head, "flooded": flooded, "error": error}


# --- figures ---------------------------------------------------------------


def _aspect(path: Path) -> float:
    """Height over width of an image file, to place it in the guide undistorted."""
    rows, cols = plt.imread(str(path)).shape[:2]
    return rows / cols


def _style_axes(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#999999")
    ax.tick_params(colors="#666666", labelsize=8)


def draw_profile_figure() -> dict:
    """The demonstration trunk in profile, with SWMM's highest HGL in a small and a large storm."""
    small, large = run_demo(SMALL_STORM), run_demo(LARGE_STORM)
    names = [n for n, _, _ in NODES] + ["OUT"]
    x = np.arange(len(names)) * PIPE_LENGTH
    invert = np.array([i for _, i, _ in NODES] + [OUTFALL_INVERT])
    ground = np.array([g for _, _, g in NODES] + [109.0])

    fig, ax = plt.subplots(figsize=(7.4, 4.1), dpi=220)
    ax.fill_between(x, ground, 98, color="#eee6d8", lw=0)
    for k, d in enumerate(DIAMETERS):
        xs, inv = x[k : k + 2], invert[k : k + 2]
        ax.fill_between(xs, inv, inv + d, color="#ffffff", ec="#666666", lw=0.9)
    for k in range(len(NODES)):
        ax.plot([x[k], x[k]], [invert[k], ground[k]], color="#666666", lw=2.2)
        ax.text(x[k], ground[k] + 0.9, names[k], fontsize=8, color="#191919", ha="center")
    ax.plot(x, ground, color="#191919", lw=1.6)
    ax.plot(x, [small["head"][n] for n in names], color="#257de0", lw=2, label="Highest HGL, smaller storm")
    ax.plot(x, [large["head"][n] for n in names], color="#c4472b", lw=2, label="Highest HGL, larger storm")
    first = True
    for k, (n, _, _) in enumerate(NODES):
        if large["flooded"][n] > 0:
            ax.plot(x[k], ground[k], "v", color="#c4472b", ms=9, zorder=5, label="Flooded manhole" if first else None)
            first = False
    ax.text(x[-1], invert[-1] - 1.3, "Outfall", fontsize=8, color="#191919", ha="right")
    ax.text(1010, 100, "Pipes drawn between invert (bottom) and crown (top)", fontsize=8, color="#666666", ha="center")
    ax.set_xlim(-40, x[-1] + 40)
    ax.set_ylim(98, 124)
    ax.set_xlabel("Distance along the trunk (ft)", fontsize=8.5, color="#666666")
    ax.set_ylabel("Elevation (ft)", fontsize=8.5, color="#666666")
    ax.legend(fontsize=8, frameon=False, loc="upper right")
    _style_axes(ax)
    fig.tight_layout()
    fig.savefig(FIG_PROFILE)
    plt.close(fig)
    return {"small": small, "large": large}


def draw_states_figure() -> None:
    """The same pipe between two manholes in three states: open flow, surcharged, flooded."""
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.75), dpi=220, sharey=True)
    states = [
        ("Within capacity", (0.95, 0.65), "HGL inside the pipe"),
        ("Surcharged", (4.1, 3.0), "HGL above the crown,\nbelow the ground"),
        ("Flooded", (6.4, 4.9), "HGL reaches the ground:\nwater leaves the manhole"),
    ]
    blue, pale = "#257de0", "#d4e5fa"
    for ax, (title, (h1, h2), note) in zip(axes, states, strict=True):
        ax.fill_between([-1.2, 11.2], [6.4, 5.9], -1.2, color="#eee6d8", lw=0)
        inv = np.array([0.4, 0.0])
        ax.fill_between([0, 10], inv, inv + 1.4, color="#ffffff", lw=0)
        for xm, i, g, h in ((0, 0.4, 6.4, h1), (10, 0.0, 5.95, h2)):
            ax.fill_between([xm - 0.55, xm + 0.55], i, g, color="#ffffff", lw=0)
            ax.fill_between([xm - 0.55, xm + 0.55], i, h, color=pale, lw=0)
            ax.plot([xm - 0.55, xm - 0.55], [i, g], color="#666666", lw=0.9)
            ax.plot([xm + 0.55, xm + 0.55], [i + 1.4, g], color="#666666", lw=0.9)
        ax.fill_between([0, 10], inv, np.minimum(inv + 1.4, [h1, h2]), color=pale, lw=0)
        ax.plot([0.55, 9.45], inv + 1.4, color="#666666", lw=0.9)
        ax.plot([0, 10], inv, color="#666666", lw=0.9)
        ax.plot([-1.2, 11.2], [6.4, 5.9], color="#191919", lw=1.4)
        ax.plot([0, 10], [h1, h2], color=blue, lw=1.6, ls=(0, (4, 2)))
        if title == "Flooded":
            for dx in (-0.8, 0, 0.8):
                ax.annotate("", (dx * 1.4, 7.7), (dx * 0.5, 6.5), arrowprops=dict(arrowstyle="-|>", color=blue, lw=1.1))
        ax.set_title(title, fontsize=9.5, fontweight="bold", color="#191919", pad=4)
        ax.text(5, -2.0, note, fontsize=8, color="#666666", ha="center", va="top")
        ax.set_xlim(-1.6, 11.6)
        ax.set_ylim(-3.8, 8)
        ax.axis("off")
    axes[0].text(5, 6.6, "Ground", fontsize=8, color="#191919", ha="center")
    axes[0].text(5, 1.85, "Crown", fontsize=8, color="#666666", ha="center")
    axes[0].text(5, -0.25, "Invert", fontsize=8, color="#666666", ha="center", va="top")
    axes[1].text(5, 3.8, "HGL", fontsize=8.5, color=blue, ha="center")
    fig.tight_layout(w_pad=0.6)
    fig.savefig(FIG_STATES)
    plt.close(fig)


# --- fonts and styles ------------------------------------------------------


def _register_fonts() -> tuple[str, str, str]:
    fonts = Path("C:/Windows/Fonts")
    faces = {"Sans": "segoeui.ttf", "Sans-Bold": "segoeuib.ttf", "Sans-Italic": "segoeuii.ttf"}
    if all((fonts / f).exists() for f in faces.values()):
        for name, f in faces.items():
            pdfmetrics.registerFont(TTFont(name, str(fonts / f)))
        pdfmetrics.registerFontFamily(
            "Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Italic", boldItalic="Sans-Bold"
        )
        return "Sans", "Sans-Bold", "Sans-Italic"
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


REG, BOLD, ITAL = _register_fonts()

S = {
    "title": ParagraphStyle("title", fontName=BOLD, fontSize=26, leading=32, textColor=INK, spaceAfter=10),
    "subtitle": ParagraphStyle("subtitle", fontName=REG, fontSize=13, leading=18, textColor=INK_2, spaceAfter=4),
    "h1": ParagraphStyle(
        keepWithNext=1, name="h1", fontName=BOLD, fontSize=17, leading=22, textColor=INK, spaceBefore=6, spaceAfter=8
    ),
    "h2": ParagraphStyle(
        "h2", fontName=BOLD, fontSize=12.5, leading=17, textColor=INK, spaceBefore=10, spaceAfter=4, keepWithNext=1
    ),
    "stage": ParagraphStyle(
        "stage", fontName=BOLD, fontSize=14, leading=19, textColor=INK, spaceBefore=14, spaceAfter=8
    ),
    "body": ParagraphStyle("body", fontName=REG, fontSize=10.5, leading=15, textColor=INK, spaceAfter=6),
    "small": ParagraphStyle("small", fontName=REG, fontSize=9, leading=12.5, textColor=INK_2, spaceAfter=4),
    "cell": ParagraphStyle("cell", fontName=REG, fontSize=9, leading=12, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName=BOLD, fontSize=9, leading=12, textColor=INK),
    "box": ParagraphStyle("box", fontName=REG, fontSize=8.3, leading=10.5, textColor=INK, alignment=TA_CENTER),
    "boxb": ParagraphStyle("boxb", fontName=BOLD, fontSize=9.3, leading=12, textColor=INK, alignment=TA_CENTER),
    "eq": ParagraphStyle("eq", fontName=REG, fontSize=10.5, leading=16, textColor=INK, leftIndent=24, spaceAfter=6),
    "code": ParagraphStyle(
        "code",
        fontName="Courier",
        fontSize=8.8,
        leading=12,
        textColor=INK,
        leftIndent=8,
        backColor=colors.HexColor("#f5f5f5"),
        borderPadding=(6, 6, 6, 6),
        spaceBefore=4,
        spaceAfter=10,
    ),
}


INDEX_LEVEL = {"h1": 0, "h2": 1, "stage": 1, "step": 2}


class Heading(Paragraph):
    """A heading that adds itself to the contents page and to the PDF viewer's bookmarks when it is drawn."""

    def __init__(self, text: str, style: str):
        super().__init__(text, S["h2" if style == "step" else style])
        self.level = INDEX_LEVEL[style]
        self.entry = text

    def draw(self) -> None:
        key = "".join(c if c.isalnum() else "-" for c in self.entry)
        self.canv.bookmarkHorizontal(key, 0, self.height + 12)
        self.canv.addOutlineEntry(self.entry, key, self.level, closed=self.level > 0)
        self.canv._doctemplate.notify("TOCEntry", (self.level, self.entry, self.canv.getPageNumber(), key))
        super().draw()


def P(text: str, style: str = "body") -> Paragraph:
    return Heading(text, style) if style in INDEX_LEVEL else Paragraph(text, S[style])


def contents() -> list:
    """The clickable index. Its page numbers come from the headings, so the guide is built more than once."""
    toc = TableOfContents()
    toc.dotsMinLevel = 0
    toc.tableStyle = TableStyle(
        [(f"{side}PADDING", (0, 0), (-1, -1), 0) for side in ("LEFT", "RIGHT", "TOP", "BOTTOM")]
    )
    toc.levelStyles = [
        ParagraphStyle("toc0", fontName=BOLD, fontSize=10.5, leading=14, textColor=INK, spaceBefore=6),
        ParagraphStyle("toc1", fontName=REG, fontSize=9.5, leading=14.5, textColor=INK, leftIndent=14),
        ParagraphStyle("toc2", fontName=REG, fontSize=9.5, leading=14.5, textColor=INK_2, leftIndent=28),
    ]
    return [Anchor(), Paragraph("Contents", S["h1"]), P("Click a line to go to it.", "small"), toc, PageBreak()]


class Anchor(Flowable):
    """Marks the contents page, for the link at the foot of every page."""

    def wrap(self, *_) -> tuple[float, float]:
        return 0, 0

    def draw(self) -> None:
        self.canv.bookmarkHorizontal("contents", 0, 40)
        self.canv.addOutlineEntry("Contents", "contents", 0)


def code(text: str) -> str:
    return f"<font face='Courier'>{text}</font>"


def bullets(items: list[str], style: str = "body") -> ListFlowable:
    return ListFlowable(
        [ListItem(P(i, style), leftIndent=12, bulletColor=INK_2) for i in items],
        bulletType="bullet",
        start="•",
        leftIndent=12,
        bulletFontName=REG,
        bulletFontSize=9,
    )


def table(rows: list[list[str]], widths: list[float], header: bool = True) -> Table:
    data = [[P(c, "cellb" if (header and r == 0) else "cell") for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [("LINEBELOW", (0, 0), (-1, 0), 1, INK_2)]
    t.setStyle(TableStyle(style))
    return t


def callout(text: str) -> Table:
    t = Table([[P(text, "body")]], colWidths=[6.5 * inch])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), TINT),
                ("LINEBEFORE", (0, 0), (0, -1), 3, ACCENT),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


STATUS = {
    "done": ("Done", ACCENT, "#257de0"),
    "progress": ("In progress", colors.HexColor("#8fbaf0"), "#257de0"),
    "planned": ("Planned", PLANNED, "#888888"),
}


def step(number: int, title: str, status: str, what: str, details: list[str]) -> list:
    label, badge, label_color = STATUS[status]
    head = Table(
        [
            [
                P(f"<font color='#ffffff'><b>{number}</b></font>", "boxb"),
                Heading(f"{number}. {title}", "step"),
                P(f"<font color='{label_color}'>{label}</font>", "small"),
            ]
        ],
        colWidths=[0.36 * inch, 5.29 * inch, 0.85 * inch],
    )
    head.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), badge),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (1, 0), (1, 0), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return [KeepTogether([head, Spacer(1, 4), P(what), bullets(details)]), Spacer(1, 6)]


def checkpoint(title: str, items: list[str], status: str) -> list:
    """A stage's gray checkpoint: don't move on until every item is true."""
    body = [P(f"<b>{title}</b>", "cell"), bullets(items, "cell"), P(status, "small")]
    t = Table([[body]], colWidths=[6.5 * inch])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2f2f2")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return [KeepTogether([t]), Spacer(1, 14)]


def listing(text: str) -> Paragraph:
    """A code block; keeps line breaks and indentation."""
    safe = text.strip("\n").replace("&", "&amp;").replace("<", "&lt;").replace(" ", "&nbsp;").replace("\n", "<br/>")
    return Paragraph(safe, S["code"])


def pipeline_diagram() -> Table:
    boxes = [  # (name, description, built yet?)
        ("Data", "Pipes, terrain,<br/>paved area", True),
        ("Clean", "Fix gaps,<br/>log each fix", True),
        ("Hydrology", "CUHP flows<br/>per storm", False),
        ("Build", "Write the<br/>.inp file", True),
        ("Run", "SWMM through<br/>pyswmm", False),
        ("Report", "Checks, tables,<br/>maps, memo", False),
    ]
    row = []
    for i, (name, desc, _) in enumerate(boxes):
        row.append([P(name, "boxb"), P(desc, "box")])
        if i < len(boxes) - 1:
            row.append(P("<font size='14' color='#666666'>→</font>", "boxb"))
    widths = [0.2 * inch if i % 2 else 0.92 * inch for i in range(len(row))]
    t = Table([row], colWidths=widths, rowHeights=[0.8 * inch])
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]
    for j, (_, _, built) in enumerate(boxes):
        i = 2 * j
        style += [
            ("BOX", (i, 0), (i, 0), 1.2 if built else 0.8, ACCENT if built else INK_2),
            ("BACKGROUND", (i, 0), (i, 0), TINT if built else colors.HexColor("#fafafa")),
        ]
    t.setStyle(TableStyle(style))
    return t


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont(REG, 8.5)
    canvas.setFillColor(INK_2)
    canvas.drawString(inch, 0.6 * inch, "SWMM Stormwater Model · project guide")
    canvas.drawRightString(letter[0] - inch, 0.6 * inch, f"Page {doc.page}")
    if doc.page > 1:
        canvas.setFillColor(ACCENT)
        canvas.drawCentredString(letter[0] / 2, 0.6 * inch, "Contents")
        box = (letter[0] / 2 - 30, 0.6 * inch - 6, letter[0] / 2 + 30, 0.6 * inch + 12)
        canvas.linkAbsolute("Contents", "contents", box)
    canvas.restoreState()


# --- the build log -----------------------------------------------------------
# The plan's 16 steps in 5 stages, each stage ending in a checkpoint, as on the
# project whiteboard. Step: (number, title, status, what, details), where status
# is "done", "progress" or "planned". When a step is worked on, add what was
# decided, what was found and what is still to do.

STAGES = [
    {
        "title": "Stage 1 · Criteria, study area and repo (week 1)",
        "steps": [
            (
                1,
                "Learn the criteria",
                "progress",
                "Read what Denver and MHFD require of a storm drain, how CUHP makes a hydrograph and how SWMM routes "
                f"it, then write the checks this project will apply in {code('docs/criteria.md')}.",
                [
                    "<b>Reading list:</b> MHFD manual Volume 1 (Runoff; Streets, Inlets and Storm Drains), the CUHP "
                    "user manual, the SWMM 5.2 hydraulics reference (dynamic wave, surcharge), and Denver's Storm "
                    "Drainage Design and Technical Criteria.",
                    "<b>Found:</b> the current Denver manual is the April 2024 edition, which replaced the 2006 one. "
                    "Its storm drain limits and rainfall depths are in section 3 of this guide.",
                    "<b>Finding:</b> Denver's minor storm depends on land use. It is the 2-year storm for "
                    "residential and open space, but the <b>5-year</b> for commercial, industrial and sump "
                    "locations. The 5-year has been added to the plan.",
                    f"<b>Drafted:</b> {code('docs/criteria.md')} lists every check, its limit, its page in Denver's manual and "
                    "how the model will test it.",
                    "<b>Finding:</b> Denver calls for a special design wherever a drain drops more than 8 ft. The drop "
                    "inferred at manhole 16775 is about 26 ft, so if it is real there should be drawings of it.",
                    "<b>Pitfall:</b> SWMM works out friction but not the losses at manholes and bends, which Denver "
                    "requires. Bends were added in step 5.",
                    "<b>Decided:</b> every pipe is shown for the 2- and 5-year storms, and judged by the 5-year if more than "
                    "half its area is commercial or industrial, or if it serves a sump. The energy line uses the same storm.",
                    "<b>Read for step 7:</b> the runoff chapter of the MHFD manual and the CUHP manual.",
                    "<b>Still to do:</b> read the SWMM hydraulics reference, before step 10.",
                ],
            ),
            (
                2,
                "Pick the study area",
                "done",
                "Choose a Denver neighborhood of about 0.5–1 square mile (320–640 acres) that drains to one or two "
                "outfalls and whose pipes have usable records.",
                [
                    "<b>Data checked:</b> Denver publishes the storm mains, manholes, inlets, outfalls, sub-basins "
                    "and impervious surfaces as open map layers. The first table below shows how complete the "
                    "pipe records are.",
                    f"<b>How they were compared:</b> {code('src/shortlist.py')} followed the pipes upstream from all "
                    "3,232 outfalls. Sixteen serve 320–640 acres. Each was scored on how complete its records are "
                    "for pipes 18 inches and larger, and the best were then checked on a map.",
                    "<b>Finding:</b> judging area by distance to the nearest inlet ran low: Westwood looked like 574 "
                    "acres but is over 800 by the city's own drainage sub-basins. The sub-basins are used now.",
                    "<b>Ruled out on inspection:</b> Five Points and Platt Park (large pipes send part of the flow to "
                    "neighboring systems), Washington Park (the city doesn't own 35% of the large pipes in one "
                    "system, and only 42% of records are complete in the other), Westwood (too large).",
                    "<b>Chosen: West Highland.</b> Sloan Lake had cleaner records, but West Highland is larger and "
                    "includes a flooding spot the city already lists, which gives the results something to be "
                    "compared with.",
                    f"<b>What is modelled:</b> 224 of the 659 pipes, 8.1 miles ({code('src/study_area.py')}). Private "
                    "storage tanks, and the 3–4 in pipes that drain them, are left out.",
                    f"<b>Gaps:</b> 28 changes to 21 records were proposed in {code('data/proposed_fixes.csv')}, each with "
                    "its rule, reason and confidence. They were approved and applied in step 4.",
                    "<b>Finding:</b> several gaps are not missing data but values at the wrong end of a pipe, or "
                    "worked out with the slope's sign reversed.",
                    "<b>Finding:</b> just above the outlet the trunk line reaches a bluff where the ground falls 23 ft. "
                    "The records fit a drop shaft of about 26 ft at manhole 16775. That is an inference and needs the "
                    "city's drawings.",
                    "<b>Other data:</b> USGS 3DEP 1 m elevation; impervious area from Denver's layer, with NLCD as "
                    "the fallback.",
                ],
            ),
            (
                3,
                "Set up the repo",
                "done",
                "Create the repository, the folders, the environment and automatic testing, with download scripts "
                "so anyone can rebuild the project from scratch.",
                [
                    f"<b>Done:</b> a virtual environment on Python 3.15, {code('requirements.txt')} with exact "
                    f"versions, {code('.gitignore')}, and this guide with its build script.",
                    "<b>Checked:</b> pyswmm 2.2.0 runs a small network on SWMM engine 5.2.4. That run drew the "
                    "figure on the cover.",
                    f"<b>Pitfall:</b> installing with {code('--only-binary')} makes pip fall back to pyswmm 1.0.1, "
                    "which installs without complaint and then fails on import.",
                    f"<b>Repository:</b> <link href='{REPO}' color='#257de0'>Piposaurio24/SWMM-Stormwater-Model</link>. "
                    "GitHub Actions runs ruff and the tests on every push.",
                    f"<b>Data:</b> {code('src/download_city.py')} fetches the city's layers and "
                    f"{code('src/download_terrain.py')} the USGS terrain, reading only the study area's part of the file. "
                    "Raw data stays out of Git.",
                    "<b>Tests:</b> the network trace, the choice of pipes, and that the fixes leave no gap, no uphill "
                    "pipe and none above the ground. A fix stops with an error if the city's value has changed.",
                    "<b>Finding:</b> the city's impervious surface layer refuses to return records by location. "
                    f"{code('src/download_surface.py')} reads all million by number instead and keeps the ones nearby.",
                ],
            ),
        ],
        "checkpoint": (
            "Checkpoint 1",
            [
                "Map of the study area with pipes, inlets and outfalls",
                "Criteria table written",
                "Download script works on a clean clone",
            ],
            "Where it stands: met.",
        ),
    },
    {
        "title": "Stage 2 · Build the pipe network (weeks 2–3)",
        "steps": [
            (
                4,
                "Clean the network GIS",
                "done",
                "Turn the city's map layers into a connected network that water can flow through.",
                [
                    f"<b>Result:</b> {code('src/clean_network.py')} writes 224 pipes and 224 nodes. Every node drains to the "
                    "one outfall, every pipe runs downhill, and pipes meet exactly at their nodes. The script stops if "
                    "any of that fails.",
                    f"<b>Log:</b> {code('data/processed/fix_log.csv')} lists the 68 values that are not the city's own: 41 "
                    "fixes, 24 ground elevations from lidar, and 3 assumed shapes or materials.",
                    "<b>14 stepped manholes:</b> 7 were errors and are fixed. At the other 7 the records agree with each "
                    "other, so they stay, and water will stand there by up to 1.1 ft.",
                    "<b>Finding:</b> most of those errors came from old pipes split at a new manhole. The old pipe's "
                    "elevations stayed on the halves, while the manhole's own record had the right ones.",
                    "<b>Corrected:</b> the 18 in pipe thought to be a second way out is a stub into an abandoned line. "
                    "The network has one outlet.",
                    "<b>Roughness:</b> n = 0.013 for concrete, clay and plastic, 0.015 for the 40 brick pipes: the middle "
                    "of the ranges in the SWMM manual.",
                    "<b>Watch the last pipe before the river:</b> as recorded it carries about a third of what the pipe "
                    "above it can. The manhole between them disagrees with both pipes by 5.8 ft, so it may be a records error.",
                    "<b>Watch the pipes that shrink:</b> 22 are smaller than the pipe above, and 12 of those carry less. "
                    "They are bottlenecks or wrong sizes.",
                    "<b>Pitfall:</b> the test that the city's data hasn't changed first let differences of 0.05 ft "
                    "through, because its tolerance grew with the elevation. It is now 0.005 ft.",
                ],
            ),
            (
                5,
                "Write the SWMM model from Python",
                "done",
                "Generate SWMM's input file from the clean network, so the model is never edited by hand.",
                [
                    f"<b>Result:</b> {code('src/build_model.py')} writes {code('model/west_highland.inp')}: 223 junctions, "
                    "224 conduits and one outfall. swmmio reads it back in full.",
                    "<b>Steady test passed:</b> 0.17 cfs goes into every junction, 37.9 cfs in all. The flow in each pipe "
                    "can then be added up by hand, and SWMM matches on all 215 pipes that can be checked. The other 9 "
                    "sit where the flow splits in two. The balance error is 0.08% and nothing floods.",
                    "<b>Pushed harder:</b> at three and six times that flow the model stays stable, with balance errors "
                    "under 0.1%. These flows are made up to test the model; they say nothing about real storms.",
                    "<b>Manhole losses included:</b> each pipe has a loss for the angle it turns through, from the MHFD "
                    "manual. At six times the test flow they raise the water by up to 4.5 ft at one manhole.",
                    "<b>Not included:</b> the extra loss where side pipes join. SWMM has no direct way to enter it.",
                    "<b>Shapes:</b> 212 round, 7 elliptical and 5 rectangular. SWMM uses standard proportions for an "
                    "ellipse, which gives the last pipe before the river 9% less capacity than its recorded size.",
                    "<b>Outfall:</b> open, with no river level yet. The South Platte in flood could hold water back, so "
                    "the 100-year run needs a river level.",
                    "<b>Pitfall:</b> pyswmm's flow_routing_error read 0.000% while the run was open, whatever the real "
                    "error. The code now takes it from SWMM's own report.",
                ],
            ),
            (
                6,
                "Delineate sub-catchments",
                "done",
                "Divide the study area into the pieces of ground that drain to each inlet or group of inlets.",
                [
                    f"<b>Result:</b> {code('src/subcatchments.py')} draws 81 sub-catchments of 5 to 15.5 acres, 622 acres in "
                    "all. Each has its area, percent impervious, slope and flow length. The map is below.",
                    "<b>How:</b> every square metre of the terrain goes to the inlet its water reaches first. Each inlet is then "
                    "followed through the pipes to the outfall, and neighbours are grouped until they make at least 5 acres.",
                    "<b>Check on the area:</b> 604 acres agree with the city's own sub-basins. 32 more are only in the "
                    "city's and 18 only in ours, mostly along the edges.",
                    f"<b>Link to the model:</b> {code('data/processed/loads.csv')} says which of 156 modelled nodes receive each "
                    "sub-catchment's flow, and what share.",
                    "<b>Impervious: 61%,</b> measured from the city's map of roofs, streets, parking and walks. The city's "
                    "planning figures average 53%. Ours is higher in 14 of the 15 sub-basins, so it will give more runoff.",
                    "<b>Pitfall:</b> the city's server sends the holes in large street polygons as solid pieces, which paved "
                    "whole blocks and first gave 81%. The comparison with the city's figures caught it. The download now "
                    "restores the holes and checks every shape's area.",
                    "<b>Watch manhole 12037:</b> 87 acres reach it through small pipes that are not modelled, and the pipe "
                    "leaving it is only 15 in. The model puts all that water in at one point, so flooding there may really be "
                    "spread over the streets above.",
                    "<b>Private drains:</b> 43 inlets in the area drain back to the ground or to a dead end. Their water is taken to "
                    "run on to the next inlet.",
                    "<b>Flow length</b> follows streets running north-south and east-west, then the pipes. It decides how "
                    "sharp the peaks are, so the hand checks in step 9 matter.",
                    "<b>Still open:</b> Denver warns that sub-catchment size affects peaks. That can only be tested once "
                    "there is runoff, so it moves to step 9.",
                ],
            ),
        ],
        "checkpoint": (
            "Checkpoint 2",
            [
                "SWMM runs with a steady test inflow",
                "Continuity errors under 1%",
                "No unconnected nodes",
                "Sub-catchment map done",
            ],
            "Where it stands: met.",
        ),
    },
    {
        "title": "Stage 3 · Hydrology with CUHP (weeks 4–5)",
        "steps": [
            (
                7,
                "CUHP hydrographs",
                "progress",
                "Work out how much water each sub-catchment sends to the pipes over time in each design storm.",
                [
                    f"<b>Ready to run:</b> {code('cuhp/fill_workbook.ps1')} fills MHFD's workbook with the 81 "
                    f"sub-catchments and the four storms. {code('cuhp/README.md')} gives the steps in Excel.",
                    f"<b>Still to do:</b> run it in Excel, then {code('python src/hydrographs.py')}. That checks the results and "
                    "saves them as one table: storm, sub-catchment, minute, flow.",
                    "<b>Rainfall:</b> Denver's own table, which its manual requires, spread over two hours in MHFD's pattern.",
                    "<b>Soil:</b> the USDA survey puts 80% of the unpaved soil in group C and 17% in B. The model uses C: "
                    "infiltration starts at 3.0 in/hr and falls to 0.5.",
                    "<b>Time step:</b> 1 minute, which MHFD asks for below 90 acres.",
                    "<b>Watch the shapes:</b> 56 sub-catchments are longer and narrower than MHFD likes, because they follow "
                    "the pipes. It warns that this can make peaks too low, so step 9 must check them.",
                    "<b>Pitfall:</b> Excel writes its user's name into every workbook. They stay out of the public repository.",
                    "<b>Finding:</b> CUHP is an Excel workbook (version 2.0.2), not a program Python can "
                    "call directly, and it writes an output file made for SWMM. That affects the goal of "
                    "rebuilding everything with one command; see “Decisions made”.",
                ],
            ),
            (
                8,
                "Load hydrographs into SWMM",
                "planned",
                "Give SWMM the CUHP flows, and run SWMM's own runoff method beside them.",
                [
                    "A Python script writes the hydrographs as inflow time series at each node.",
                    "Run SWMM's own runoff method as a comparison, and note where and why the two differ.",
                    "<b>Keep them as two separate models.</b> With both switched on, the same rain is counted twice.",
                    "<b>This comparison is needed again in step 12:</b> the green infrastructure runs depend on "
                    "SWMM's own runoff.",
                ],
            ),
            (
                9,
                "Sanity-check the hydrology",
                "planned",
                "Check the computed flows against simple hand methods before trusting them.",
                [
                    "Peak flow against the Rational Method, Q = C i A, on 3–4 sub-catchments. Denver accepts that "
                    "method up to about 90 acres.",
                    "Runoff volume against rainfall depth × impervious area.",
                    "Explain any gap over about 20%.",
                    "Repeat with larger and smaller sub-catchments, to see how much their size changes the peaks.",
                ],
            ),
        ],
        "checkpoint": (
            "Checkpoint 3",
            [
                "Hydrographs for all four storms",
                "Peaks reasonable against the Rational Method",
                "All of it rebuilt by one script",
            ],
            "Where it stands: not started.",
        ),
    },
    {
        "title": "Stage 4 · Hydraulics and scenarios (weeks 6–8)",
        "steps": [
            (
                10,
                "Run the design storms",
                "planned",
                "Route each storm through the pipes and save the results.",
                [
                    "Dynamic wave routing through pyswmm with a 5-second step.",
                    "Check the continuity error and the flow instability index on every run.",
                    "Save the results of every storm in one consistent format.",
                    "<b>Decide what flooded water does:</b> by default SWMM removes it from the model. With ponding "
                    "allowed, it waits above the manhole and drains back. The choice changes flows downstream.",
                ],
            ),
            (
                11,
                "Find the problems",
                "planned",
                "Turn the results into a list of pipes and places that don't meet the criteria.",
                [
                    "Surcharged pipes (HGL above the crown) and each pipe's capacity ratio.",
                    "Flooded nodes, with volume and duration.",
                    "Comparison with the minor-storm criteria, and an HGL profile along the main trunk.",
                    "<b>Be fair to the city:</b> Denver's criteria are for new design. An old pipe that misses them "
                    "is a finding worth reporting, not a violation.",
                ],
            ),
            (
                12,
                "Green infrastructure scenario",
                "planned",
                "Add bioretention and permeable pavement, and measure how much they help.",
                [
                    "Use SWMM's LID controls, sized to MHFD's water quality capture volume on a set share of the "
                    "impervious area.",
                    "Rerun every storm and tabulate the reduction in peak flow and flooded volume.",
                    "<b>Pitfall found while planning:</b> LID controls act on SWMM's own runoff. They do nothing to "
                    "a CUHP hydrograph that is fed in as an inflow. The before and after runs must both use the "
                    "SWMM-runoff model from step 8, or the comparison means nothing.",
                    "<b>What to expect:</b> the capture volume is based on 0.6 inches of rain and Denver's "
                    "100-year, 1-hour depth is 2.31 inches, so the benefit should shrink as storms get larger.",
                ],
            ),
            (
                13,
                "Sensitivity",
                "planned",
                "Change the uncertain inputs one at a time and see whether the conclusions survive.",
                [
                    "Manning's n ±15%, imperviousness ±10%, and high and low tailwater at the outfall.",
                    "Consider adding the inverts filled in at step 4, which may be the least certain input of all.",
                    "Tornado chart of the effect on flooded volume, and a sentence on which assumptions matter.",
                ],
            ),
        ],
        "checkpoint": (
            "Checkpoint 4",
            [
                "Results table per storm and scenario",
                "Every flooding spot has an explanation",
                "Main findings hold under sensitivity",
            ],
            "Where it stands: not started.",
        ),
    },
    {
        "title": "Stage 5 · Package and publish (weeks 9–10)",
        "steps": [
            (
                14,
                "Automate end to end",
                "planned",
                "Make one command go from the data to the figures.",
                [
                    "Data → .inp → runs → tables → figures.",
                    f"Pinned environment file ({code('requirements.txt')} is already pinned).",
                    "Tag and release v1.0.",
                ],
            ),
            (
                15,
                "Maps and figures",
                "planned",
                "Draw the results so a reader sees the problems at a glance.",
                [
                    "Network map coloured by capacity ratio; flooded nodes sized by volume.",
                    "HGL profile, and before/after bars for green infrastructure.",
                    "Optional interactive Folium map.",
                ],
            ),
            (
                16,
                "Memo and sharing",
                "planned",
                "Write the study up as a drainage report would be written, and publish it.",
                [
                    "A 4–6 page memo: criteria, methods, results, recommendations and limits, marked as an academic "
                    "study and not for design.",
                    "README with a hero map, a LinkedIn post, and a resume line with your numbers in it.",
                ],
            ),
        ],
        "checkpoint": (
            "Checkpoint 5",
            [
                "A stranger can rerun it from the README",
                "Memo reads like a real drainage report",
                "v1.0 and post are live",
            ],
            "Where it stands: not started.",
        ),
    },
]

NEXT_ACTIONS = [
    "<b>Ask Denver Wastewater for the as-built drawings</b> of the trunk line from manhole 16775 to the outfall "
    "(17908). They would settle the drop shaft and the last pipe, the least certain numbers in the model.",
    f"<b>Run CUHP in Excel (step 7)</b>, following {code('cuhp/README.md')}. The workbook is filled in and ready.",
    f"<b>Collect the results</b> with {code('python src/hydrographs.py')}, then load them into SWMM (step 8).",
]


def study_area_figure() -> list:
    """The chosen area and what is wrong with its records."""
    return [
        KeepTogether(
            [
                Image(str(FIG_AREA), width=6.5 * inch, height=6.5 * inch * _aspect(FIG_AREA)),
                P(
                    "West Highland: the 224 pipes to model, the inlets and the outfall. The dashed line is a first "
                    "boundary from the city's sub-basins (636 acres); step 6 draws the real one, further on.",
                    "small",
                ),
                table(
                    [
                        ["Problem in the 224 pipes", "As recorded", "After step 4"],
                        ["Missing an invert or a size", "14", "0"],
                        ["Running uphill", "4", "0"],
                        ["Above the ground", "1", "0"],
                        ["Manholes with the way out higher than the way in", "14", "7, kept as recorded"],
                    ],
                    [3.5 * inch, 1.2 * inch, 1.8 * inch],
                ),
            ]
        ),
        Spacer(1, 10),
    ]


def subcatchment_figure() -> list:
    """The ground that drains to the modelled pipes."""
    return [
        KeepTogether(
            [
                Image(str(FIG_SUBS), width=6.5 * inch, height=6.5 * inch * _aspect(FIG_SUBS)),
                P(
                    "The 81 sub-catchments, by how much of each is roof or pavement. The palest is a park; the darkest are "
                    "mostly mixed-use, office and shopping blocks. White is ground that drains elsewhere.",
                    "small",
                ),
            ]
        ),
        Spacer(1, 10),
    ]


def shortlist_table() -> list:
    """The three finalists, from src/shortlist.py (data of December 23, 2026)."""
    return [
        KeepTogether(
            [
                P("<b>The three finalists</b>"),
                Image(str(FIG_SHORTLIST), width=6.5 * inch, height=6.5 * inch * _aspect(FIG_SHORTLIST)),
                table(
                    [
                        ["", "Sloan Lake", "West Highland (chosen)", "Sunnyside"],
                        ["Area served (estimate)", "350 acres", "572 acres", "443 acres"],
                        ["Impervious", "52%", "53%", "58%"],
                        ["Pipes 18 in and larger", "128 (5.1 miles)", "215 (7.4 miles)", "211 (6.5 miles)"],
                        ["Complete records, by length", "97%", "94%", "88%"],
                        ["Sloping the wrong way", "2", "4", "0"],
                        ["Pipes leading out of the system", "1, 10 in", "3, up to 18 in", "0"],
                        ["Known flooding spots", "0", "1", "0"],
                        [
                            "Main concern",
                            "No known flooding to compare with; smallest area",
                            "An unrecorded 187 ft near the outlet, beside a 300 ft pipe recorded as flat",
                            "The last 1,550 ft to the outfall has no inverts",
                        ],
                    ],
                    [1.55 * inch, 1.65 * inch, 1.65 * inch, 1.65 * inch],
                ),
                Spacer(1, 4),
                P(
                    "All three drain to the South Platte River through one outfall. Red pipes lack a size or an "
                    "invert. Flooding spots are from the 2019 master plan and count only if their nearest inlet "
                    "drains to the outfall. Areas here are weighted by pipe length; West Highland's own boundary measures 636 acres.",
                    "small",
                ),
            ]
        ),
        Spacer(1, 10),
    ]


def pipe_data_table() -> list:
    """How complete Denver's storm main records are (queried December 23, 2026)."""
    return [
        KeepTogether(
            [
                P("<b>How complete the pipe records are</b>"),
                table(
                    [
                        ["City-owned storm mains", "Records", "Share"],
                        ["All, with status code 2 (read as “in service”)", "45,264", "100%"],
                        ["With a size", "42,594", "94%"],
                        ["With an invert at both ends", "25,952", "57%"],
                        ["18 inches or larger", "25,367", ""],
                        ["18 inches or larger, with an invert at both ends", "21,044", "83% of those"],
                        ["Sloping the wrong way (downstream invert higher)", "211", "0.5%"],
                        ["Steeper than 20%", "538", "1.2%"],
                    ],
                    [4.0 * inch, 1.2 * inch, 1.3 * inch],
                ),
                Spacer(1, 4),
                P(
                    "Counted citywide from Denver's public layer ODC_UTIL_STMMAIN_L on December 23, 2026. Trunk lines "
                    "are far better recorded than small laterals, and 24,921 of 24,934 manholes have a ground "
                    "elevation. A model of the pipes 18 inches and up would need few assumptions.",
                    "small",
                ),
            ]
        ),
        Spacer(1, 10),
    ]


# --- the document ------------------------------------------------------------


def story(demo: dict) -> list:
    all_steps = [st for stage in STAGES for st in stage["steps"]]
    done = sum(1 for st in all_steps if st[2] == "done")
    in_progress = sum(1 for st in all_steps if st[2] == "progress")
    today = date.today()
    flooded = [n for n, _, _ in NODES if demo["large"]["flooded"][n] > 0]
    s: list = []

    # Cover
    s += [
        Spacer(1, 0.4 * inch),
        P("SWMM Stormwater Model", "title"),
        P("A guide to what the project does, why, and how it is built", "subtitle"),
        P(
            f"Status: in progress · {done} of {len(all_steps)} steps done, {in_progress} in progress · "
            f"{today:%B} {today.day}, {today.year}",
            "subtitle",
        ),
        P(
            f"Code: <link href='{REPO}' color='#257de0'>{REPO}</link>",
            "subtitle",
        ),
        P(
            f"Plan: <link href='{BOARD}' color='#257de0'>D1 Stormwater network model steps</link> (whiteboard)",
            "subtitle",
        ),
        Spacer(1, 0.25 * inch),
        Image(str(FIG_PROFILE), width=6.4 * inch, height=6.4 * inch * _aspect(FIG_PROFILE)),
        P(
            "What the finished model will show, on a made-up trunk line of five manholes. SWMM ran both storms "
            f"through pyswmm: with a peak of {SMALL_STORM:g} cfs entering at each manhole the water stays inside the "
            f"pipes, and with {LARGE_STORM:g} cfs it backs up and floods {' and '.join(flooded)}. This is a "
            "demonstration, not Denver data.",
            "small",
        ),
        PageBreak(),
    ]

    s += contents()

    # Where it stands
    s += [
        P("Where the project stands", "h1"),
        callout(
            "<b>Started on December 23, 2026.</b> The study area is West Highland: 224 pipes draining to one outfall "
            "on the South Platte River. Its records have been checked, corrected and turned into a clean, connected network (step 4). "
            "Stage 1 is complete apart from some reading. The SWMM model of the pipes runs and passes its steady-flow test (step 5). "
            "The ground is divided into 81 sub-catchments (step 6), which completes Stage 2. "
            "The CUHP workbook is filled in and waiting to be run (step 7). No storm has been run yet."
        ),
        Spacer(1, 6),
        P("What to do next", "h2"),
        bullets(NEXT_ACTIONS),
        P("Decisions made", "h2"),
        bullets(
            [
                "<b>The study area is West Highland,</b> chosen over Sloan Lake and Sunnyside (section 4, step 2).",
                "<b>The 5-year storm is added</b> to the 2-, 10- and 100-year storms, because it is Denver's minor "
                "storm for commercial, industrial and sump locations.",
                "<b>CUHP is run by hand.</b> It is an Excel workbook, so its inputs and exported hydrographs are kept "
                "in the repository and the one command starts from those files. The README should say so.",
                "<b>Pipes 18 inches and larger are modelled first,</b> because their records are far more complete. "
                "Smaller pipes are added only where they matter.",
            ]
        ),
        PageBreak(),
    ]

    # 1. Objective
    s += [
        P("1. What this project is for", "h1"),
        P(
            "When it rains on a city, water runs off roofs and streets, drops into inlets and travels through pipes "
            "to a river. If the pipes are too small, it backs up and floods the street. Drainage engineers have to "
            "answer three questions: <b>how much water arrives, can the pipes carry it, and what would help?</b>"
        ),
        P(
            "This project answers them for a real Denver neighborhood, the way Front Range consultants do. MHFD's "
            "<b>CUHP</b> turns a design storm into a flow from each piece of ground, and EPA's <b>SWMM</b> routes "
            "those flows through the pipes. Python drives all of it:"
        ),
        bullets(
            [
                "It downloads the city's pipe, terrain and land cover data, and logs every repair.",
                "It writes the SWMM model from that data, so nothing is typed in by hand.",
                "It runs the 2-, 5-, 10- and 100-year storms and flags <b>surcharged pipes</b> and "
                "<b>flooded nodes</b>.",
                "It tests <b>green infrastructure</b> and measures the benefit.",
                "It checks which assumptions the conclusions depend on.",
            ]
        ),
        P("Who it is for", "h2"),
        P(
            "It is a portfolio project aimed at water resources and drainage roles. Running SWMM is the easy part. "
            "What it should show is judgment: dealing openly with incomplete data, checking computed flows against "
            "hand methods, applying the local criteria correctly, and saying where the model should not be trusted."
        ),
        P("What finished looks like", "h2"),
        callout(
            "The whole pipeline reruns with one command; the memo, maps and README are public as version 1.0; and "
            "the resume line and LinkedIn post are live. The plan allows about 6–10 weeks at 15 hours a week, in "
            "five stages, each ending in a checkpoint that must be true before moving on."
        ),
        PageBreak(),
    ]

    # 2. Key terms
    terms = [
        ["Term", "Meaning"],
        ["Storm sewer, storm drain", "Pipes that carry rainwater, separate from the sanitary sewer."],
        [
            "Inlet, manhole, outfall",
            "Where water enters from the street; where pipes meet and can be reached; where "
            "the system empties into a river or channel.",
        ],
        ["Node, link", "SWMM's words for a point (manhole, inlet, outfall) and what joins two points (a pipe)."],
        [
            "Invert, crown, rim",
            "The inside bottom of a pipe, the inside top of a pipe, and the ground-level top of a manhole.",
        ],
        ["Sub-catchment", "The piece of ground that drains to one inlet or group of inlets."],
        [
            "Imperviousness",
            "The share of the ground that water can't soak into: roofs, streets, parking. The main "
            "control on how much rain becomes runoff.",
        ],
        [
            "Design storm",
            "A standard storm used for checking. The 100-year storm has a 1% chance of being equalled or "
            "exceeded in any year; the 2-year storm, 50%.",
        ],
        [
            "Minor and major storm",
            "The frequent storm the pipes should handle without nuisance (2- or 5-year in "
            "Denver), and the rare one that must not endanger people or buildings (100-year).",
        ],
        [
            "Hydrograph",
            "Flow against time at one point. Its highest value is the peak and the area under it is the volume.",
        ],
        ["cfs", "Cubic feet per second, the unit of flow used here."],
        [
            "CUHP",
            "Colorado Urban Hydrograph Procedure: MHFD's method, calibrated on local data, for turning a design "
            "storm into a hydrograph.",
        ],
        ["MHFD", "Mile High Flood District, which writes the Denver region's drainage manual. Formerly UDFCD."],
        [
            "Rational Method",
            "Peak flow from Q = C i A: runoff coefficient × rainfall intensity × area. Quick, and a "
            "good check on small areas.",
        ],
        [
            "Routing, dynamic wave",
            "Computing how flow moves and changes through the pipes. Dynamic wave solves the "
            "full equations of motion, so it can show water backing up.",
        ],
        [
            "Hydraulic grade line (HGL)",
            "The level water would rise to in an open pipe at each point: the pressure "
            "level. The key result of this project.",
        ],
        ["Energy grade line (EGL)", "The HGL plus the velocity head, V² / 2g."],
        ["Surcharged", "Flowing under pressure: the HGL is above the crown."],
        ["Flooded node", "The HGL has reached the ground, and water leaves the manhole."],
        ["Capacity ratio", "Peak flow divided by the most the pipe carries when just full. Above 1, it is too small."],
        ["Tailwater", "The water level at the outfall. High tailwater backs water up the pipes."],
        ["Manning's n", "A pipe's roughness. Higher is rougher and slower: 0.013 for concrete."],
        [
            "Continuity error",
            "Water in, minus water out and stored, as a percentage. A check that the run lost nothing; under 1% here.",
        ],
        [
            "Green infrastructure, LID",
            "Features that soak up or hold rain where it falls, such as bioretention and "
            "permeable pavement. SWMM calls them low impact development (LID) controls.",
        ],
        [
            "Water quality capture volume (WQCV)",
            "The runoff from small, frequent storms that MHFD asks such features to hold.",
        ],
        ["DEM", "Digital elevation model: a grid of ground heights."],
        [".inp file", "SWMM's plain-text input file: the whole model in one place."],
        ["pyswmm, swmmio", "Python libraries: pyswmm runs SWMM, swmmio reads and writes its files."],
        ["CI (GitHub Actions)", "Continuous integration: GitHub runs the tests every time code is pushed."],
    ]
    s += [P("2. Terms used in this guide", "h1"), table(terms, [1.75 * inch, 4.75 * inch]), Spacer(1, 12)]

    # 3. How it works
    s += [
        PageBreak(),
        P("3. How the project works", "h1"),
        P("The project is a pipeline: each stage feeds the next. Boxes turn blue once built."),
        Spacer(1, 4),
        pipeline_diagram(),
        Spacer(1, 10),
        table(
            [
                ["Stage", "What happens", "Code", "Steps"],
                [
                    "Data",
                    "Download pipes, manholes, inlets, terrain and impervious area for the study area.",
                    "src/download_city.py<br/>src/download_terrain.py<br/>src/download_surface.py",
                    "2–3",
                ],
                [
                    "Clean",
                    "Connect the network, fill the gaps by stated rules and log every change.",
                    "src/clean_network.py",
                    "4",
                ],
                [
                    "Hydrology",
                    "Delineate sub-catchments, run CUHP and check its flows by hand methods.",
                    "src/subcatchments.py<br/>src/cuhp_inputs.py<br/>src/hydrographs.py",
                    "6–9",
                ],
                ["Build", "Write the SWMM input file and check it.", "src/build_model.py", "5, 8"],
                ["Run", "Run each storm and scenario, and save the results.", "src/run.py", "10, 12–13"],
                [
                    "Report",
                    "Compare with the criteria; draw the tables, maps and profiles.",
                    "src/checks.py<br/>src/figures.py",
                    "11, 15–16",
                ],
            ],
            [0.85 * inch, 3.25 * inch, 1.6 * inch, 0.8 * inch],
        ),
        Spacer(1, 8),
        KeepTogether(
            [
                P("What happens in one pipe", "h2"),
                Image(str(FIG_STATES), width=6.5 * inch, height=6.5 * inch * _aspect(FIG_STATES)),
                P(
                    "Every result comes down to where the HGL is. Inside the pipe, it is working as designed. Above "
                    "the crown, the pipe is <b>surcharged</b>: full and under pressure, but still contained. At the "
                    "ground, the manhole <b>floods</b>. A pipe can surcharge because it is too small, or because "
                    "one downstream is. Telling those apart is the job of step 11."
                ),
            ]
        ),
        P("The equations", "h2"),
        P("<b>Capacity of a full pipe</b> (Manning, US units), used for the capacity ratio:"),
        P("Q = (1.49 / n) A R<super>2/3</super> S<super>1/2</super>", "eq"),
        P(
            "A is the area of flow (ft²), R the area divided by the wetted perimeter (ft), S the slope and n the "
            "roughness. SWMM goes further: its dynamic wave routing solves conservation of mass and momentum "
            "(the Saint-Venant equations) in every pipe at every time step."
        ),
        P("<b>Peak flow by the Rational Method</b>, used to check CUHP in step 9:"),
        P("Q = C i A,     where Denver gives  i = 28.5 P<sub>1</sub> / (10 + T<sub>c</sub>)<super>0.786</super>", "eq"),
        P(
            "Q is in cfs, A in acres and i in inches per hour. P<sub>1</sub> is the 1-hour rainfall depth (inches) "
            "and T<sub>c</sub> the time of concentration (minutes)."
        ),
        KeepTogether(
            [
                P("The rain", "h2"),
                P("Denver requires these point depths, from NOAA Atlas 14 at the State Capitol:"),
                table(
                    [
                        ["Storm", "1-hour depth (in)", "6-hour depth (in)", "Used for"],
                        ["2-year", "0.83", "1.26", "Minor storm: residential, open space"],
                        ["5-year", "1.09", "1.64", "Minor storm: commercial, industrial, sumps. Added to the plan"],
                        ["10-year", "1.33", "1.99", "In the plan"],
                        ["100-year", "2.31", "3.43", "Major storm"],
                    ],
                    [0.9 * inch, 1.3 * inch, 1.3 * inch, 3.0 * inch],
                ),
                Spacer(1, 4),
                P(
                    "Table 5-1 of the Denver manual. CUHP spreads the 1-hour depth over time; it needs the 6-hour "
                    "depth only for watersheds of 15 square miles or more, far larger than this one.",
                    "small",
                ),
            ]
        ),
        KeepTogether(
            [
                P("The criteria", "h2"),
                P(
                    "Denver's April 2024 manual sets these limits. A pipe model can test all but the last two. "
                    "docs/criteria.md has the full list:"
                ),
                table(
                    [
                        ["Check", "Limit", "Section"],
                        ["HGL, minor storm", "Not above the crown of the pipe", "9.3"],
                        ["Peak flow, minor storm", "At most 80% of full-pipe capacity", "9.2.1"],
                        [
                            "HGL, pipes meant to carry the major storm",
                            "At least 1.0 ft below manhole lids and inlets",
                            "9.2.2",
                        ],
                        ["EGL, design storm", "At or below the ground", "9.3"],
                        ["Velocity", "At most 18 ft/s; at least 3 ft/s when half full", "9.3"],
                        ["Pipe size", "Main trunk 18 in or more; inlet lateral 15 in or more", "9.5"],
                        [
                            "Street depth, minor storm",
                            "No curb overtopping",
                            "7.3",
                        ],
                        [
                            "Street depth, major storm",
                            "At most 12 in at the gutter; on arterials, not above the crown",
                            "7.3",
                        ],
                    ],
                    [2.4 * inch, 3.4 * inch, 0.7 * inch],
                ),
            ]
        ),
        Spacer(1, 14),
    ]

    # 4. Steps
    s += [
        P("4. The plan, step by step", "h1"),
        P(
            f"The project follows a {len(all_steps)}-step plan in five stages, worked in order. Each stage ends "
            "with a gray checkpoint: a list of things that must be true before the next stage starts. Planned steps "
            "say what they will involve and what to watch for. As each step is worked on, this guide will record "
            "the decisions made and what turned up."
        ),
    ]
    for stage in STAGES:
        for i, (number, title, status, what, details) in enumerate(stage["steps"]):
            block = step(number, title, status, what, details)
            if i == 0:  # keep the stage heading on the same page as its first step
                block[0] = KeepTogether([P(stage["title"], "stage"), *block[0]._content])  # nested ones break early
            s += block
            if number == 2:
                s += pipe_data_table() + shortlist_table() + study_area_figure()
            if number == 6:
                s += subcatchment_figure()
        s += checkpoint(*stage["checkpoint"])

    # 5. Running it
    s += [
        KeepTogether(
            [
                P("5. Running it yourself", "h1"),
                P(
                    "So far the data steps, the checks and this guide can be run. You need Python; 3.15 is what was tested."
                ),
                listing(
                    """
py -m venv .venv                  # macOS/Linux: python3 -m venv .venv
.venv\\Scripts\\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python src/download_city.py       # Denver's storm layers, about a minute
python src/shortlist.py           # rank the possible study areas
python src/study_area.py          # cut out West Highland
python src/download_terrain.py    # USGS terrain for the area
python src/network_checks.py      # gaps, before and after the fixes
python src/clean_network.py       # the clean network and its log of fixes
python src/build_model.py         # the SWMM model and its steady test
python src/download_surface.py    # pavement, land use, inlets: 2 minutes
python src/subcatchments.py       # the ground draining to each inlet
python src/soils.py               # soil groups, from the USDA survey
python src/cuhp_inputs.py         # then run CUHP: see cuhp/README.md
python src/hydrographs.py         # check and save its results
pytest                            # run the tests
python docs/build_guide.py        # runs the demo network, rebuilds this guide
"""
                ),
                P("Running a SWMM model from Python:"),
                listing(
                    """
from pyswmm import Nodes, Simulation

with Simulation("model/steady_test.inp") as sim:
    nodes = list(Nodes(sim))
    for _ in sim:                 # one routing step at a time
        pass
    for n in nodes:
        print(n.nodeid, n.statistics["flooding_volume"])   # cubic ft
# the flow balance error is in the .rpt file next to it
"""
                ),
            ]
        ),
        KeepTogether(
            [
                P("Project layout", "h2"),
                table(
                    [
                        ["Path", "Contents", "Status"],
                        ["docs/", "This guide, build_guide.py, the figures, criteria.md and data_gaps.md", "Started"],
                        ["requirements.txt", "The Python packages, at exact versions", "Done"],
                        ["data/raw/", "Downloads, kept out of Git; the scripts fetch them again", "Started"],
                        [
                            "data/processed/",
                            "The clean network, sub-catchments, CUHP hydrographs and the log of fixes",
                            "Started",
                        ],
                        ["cuhp/", "The inputs for the CUHP workbook, and how to run it", "Started"],
                        ["model/", "The SWMM input files, written by the code", "Started"],
                        [
                            "src/",
                            "The pipeline's code; so far the downloads, the study area, the clean network, the SWMM model and the sub-catchments",
                            "Started",
                        ],
                        ["notebooks/", "Exploration and demonstrations", "Planned"],
                        ["tests/", "Automated tests (pytest)", "Started"],
                    ],
                    [1.5 * inch, 4.1 * inch, 0.9 * inch],
                ),
            ]
        ),
        Spacer(1, 18),
    ]

    # 6. Limits
    s += [
        KeepTogether(
            [
                P("6. Known limitations", "h1"),
                P("These come with the plan. The README and memo should repeat them."),
                bullets(
                    [
                        "<b>Not for design.</b> It is an academic study. Real designs need surveyed data, a review and "
                        "a licensed engineer.",
                        "<b>No calibration.</b> The plan has no measured flows to compare with, so the results are "
                        "checked for reasonableness, not proven against real storms.",
                        "<b>Incomplete records.</b> Some inverts and sizes will be assumed. Each is flagged, but a "
                        "wrong record that looks plausible can pass unnoticed.",
                        "<b>Pipes only, not streets.</b> The model shows where water leaves a manhole, not how deep it "
                        "gets or where it flows next. That needs a street or 2D model, so Denver's street depth "
                        "limits can't be tested directly.",
                        "<b>Inlets are assumed to accept all the flow.</b> Real inlets clog or let some water pass, so "
                        "the pipes may receive less than the model says, and the street more.",
                        "<b>Two runoff methods.</b> The main results use CUHP. Green infrastructure uses SWMM's own "
                        "runoff, so its numbers should be compared only with each other.",
                    ]
                ),
            ]
        ),
        Spacer(1, 6),
        KeepTogether(
            [
                P("7. References", "h1"),
                bullets(
                    [
                        "City and County of Denver (2024). <i>Storm Drainage Design and Technical Criteria</i>, April "
                        "2024. <link href='https://www.denvergov.org/files/assets/public/v/3/doti/documents/standards/"
                        "pwes-005.1-storm_drainage_design_and_technical_criteria.pdf' color='#257de0'>PDF</link>. "
                        "Source of the limits and rainfall in section 3.",
                        "Mile High Flood District. <i>Urban Storm Drainage Criteria Manual</i>, Volumes 1–3. The "
                        "runoff chapter (August 2018) sets the inputs of step 7.",
                        "Mile High Flood District. <i>Colorado Urban Hydrograph Procedure</i> workbook and manual. "
                        "<link href='https://mhfd.specialdistrict.org/hydrologic-and-hydraulic-software' "
                        "color='#257de0'>Software page</link>.",
                        "US EPA. <i>Storm Water Management Model Reference Manual, Volume II: Hydraulics</i>. To be "
                        "read before step 10.",
                        "NOAA (2013). <i>Atlas 14: Precipitation-Frequency Atlas of the United States</i>, Volume 8, "
                        "Version 2.",
                        "City and County of Denver, Wastewater Management. Storm facility map layers "
                        "(ODC_UTIL_STMMAIN_L, STMMANHOLE_P, STMINLET_P, STMOUTFALL_P, COMBINEDIMPERVIOUS_A). "
                        "<link href='https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/ArcGIS/rest/services' "
                        "color='#257de0'>Map server</link>, queried December 23, 2026.",
                    ]
                ),
            ]
        ),
    ]
    return s


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    demo = draw_profile_figure()
    draw_states_figure()
    for name, run in demo.items():
        flooded = {n: round(v) for n, v in run["flooded"].items() if v > 0}
        print(f"Demo, {name} storm: routing error {run['error']:.2f}%, flooded (cubic ft) {flooded}")
    doc = SimpleDocTemplate(
        str(OUT),
        pagesize=letter,
        leftMargin=inch,
        rightMargin=inch,
        topMargin=0.9 * inch,
        bottomMargin=0.9 * inch,
        title="SWMM Stormwater Model: project guide",
        author="SWMM Stormwater Model project",
        subject="How the project works and how it is built",
    )
    doc.multiBuild(story(demo), onFirstPage=_footer, onLaterPages=_footer)
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
