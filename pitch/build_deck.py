#!/usr/bin/env python3
"""NovitAI seed deck. Sequoia order, YC insight in place of traction, Atawia sentences."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

INK = RGBColor(0x1A, 0x23, 0x2E)
MUTED = RGBColor(0x5C, 0x67, 0x72)
GREEN = RGBColor(0x1B, 0x6B, 0x45)
PAPER = RGBColor(0xF6, 0xF4, 0xEF)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CREAM = RGBColor(0xE4, 0xE0, 0xD8)
RULE = RGBColor(0xD9, 0xD3, 0xC8)

W = Inches(13.333)
H = Inches(7.5)

# Each body sentence is 14–28 words. One fact per sentence.
SLIDES = [
    {
        "kicker": "Purpose",
        "title": "The twin accepts a plan only when the radio constraints and the cash constraints both hold on that same plan.",
        "body": [],
        "dark": False,
        "open": True,
    },
    {
        "kicker": "Problem",
        "title": "The service check and the cash check are not run on the same plan.",
        "body": [
            "Since radio access networks account for more than 50% of network energy consumption, a feasible allocation of radio resources is of paramount importance.",
            "The operator today records devices, faults, and history, and prices the next generation with a multiplier on the previous network.",
            "However, those two checks are not run on the same plan at the same time.",
        ],
    },
    {
        "kicker": "Solution",
        "title": "One plan is scored on two maps before it is applied.",
        "body": [
            "The model scores one plan for base stations, transmit power, and spectrum before that plan is applied to the network.",
            "The radio map returns served demand and the radio constraints that the plan must satisfy over the time horizon.",
            "The cash map returns whether the operator remains solvent over the time horizon if that same plan is applied.",
            "The operator applies the plan only when the plan satisfies both the radio constraint set and the cash constraint set.",
        ],
    },
    {
        "kicker": "Why now",
        "title": "An agent will propose the plan, and a wrong accept is costly.",
        "body": [
            "An agent will propose the plan for base stations, transmit power, and spectrum before the operator applies that plan.",
            "A 2025 study places 6G investment at 2× to 8.4× the comparable 5G network, depending on the use case.",
            "However, a plan that violates the cash constraint is costly to apply at that multiple of the 5G network.",
        ],
    },
    {
        "kicker": "Insight",
        "title": "The joint test is required when the omitted term can change the decision.",
        "body": [
            "A radio-only search on the nine-block research city violated the cash constraint on 22% of the plans it accepted.",
            "A search that replaced the radio map by a fixed quality score violated the demand constraint on 77% of the plans it accepted.",
            "These shares are averages on that research city. They are not revenue, users, or an operator deployment.",
        ],
    },
    {
        "kicker": "Market",
        "title": "The buyer is the operator planning group.",
        "body": [
            "The buyer is the operator planning group that must accept or refuse a plan for the radio access network.",
            "The scale of that decision is a 6G investment of 2× to 8.4× the comparable 5G network, depending on the use case.",
        ],
    },
    {
        "kicker": "Competition",
        "title": "Neither existing model scores both feasibilities before the plan is applied.",
        "body": [
            "An inventory twin records devices, faults, and history on the radio access network that the operator already runs.",
            "A cost study prices one generation of the radio access network as a multiplier on the comparable previous network.",
            "However, neither model scores a proposed plan on radio feasibility and cash feasibility before the plan is applied.",
        ],
    },
    {
        "kicker": "Product",
        "title": "What is built is a research twin of one city.",
        "body": [
            "The model that is built now is a research twin of one city, and it is not an operator deployment.",
            "The pilot adds one planning case on an operator area, with that operator’s traffic mix and that operator’s cost account.",
        ],
    },
    {
        "kicker": "Business model",
        "title": "The first sale is a planning pilot.",
        "body": [
            "The first sale is a planning pilot in which the operator planning group runs the twin before a plan is applied.",
            "The present formulation leaves the sale price of the planning pilot unset until the operator case is fixed.",
        ],
    },
    {
        "kicker": "The ask",
        "title": "Three uses of the capital. The amount is set with the lead.",
        "body": [
            "The capital pays for a traffic mix and a multi-year cost account on the research twin of the radio access network.",
            "The capital also pays for an interface that an agent must call before the agent acts on a proposed plan.",
            "The third use of the capital is one operator planning pilot, with a reason when a plan is refused.",
        ],
        "foot": "The formulation follows Ramy Atawia’s work on predictive resource allocation for the radio access network under uncertainty.",
        "dark": True,
    },
]


def add_text(slide, l, t, w, h, lines, color_default, valign=MSO_ANCHOR.TOP):
    shape = slide.shapes.add_textbox(l, t, w, h)
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = valign
    for i, item in enumerate(lines):
        text, size, color, bold, before, after = item
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_before = Pt(before)
        p.space_after = Pt(after)
        run = p.add_run()
        run.text = text
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.font.bold = bold
        run.font.name = "Calibri"
    return shape


def bg(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def bar(slide, color):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.16), H)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()


def build(path: Path) -> None:
    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H
    prs.core_properties.title = "NovitAI seed deck"
    prs.core_properties.author = "NovitAI"
    blank = prs.slide_layouts[6]
    total = len(SLIDES)
    for i, spec in enumerate(SLIDES, start=1):
        slide = prs.slides.add_slide(blank)
        dark = spec.get("dark", False)
        bg(slide, INK if dark else PAPER)
        bar(slide, GREEN)
        ink = WHITE if dark else INK
        muted = CREAM if dark else MUTED
        kicker = RGBColor(0x8F, 0xC9, 0xA8) if dark else GREEN
        add_text(
            slide,
            Inches(0.75),
            Inches(0.42),
            Inches(8),
            Inches(0.36),
            [(spec["kicker"], 14, kicker, True, 0, 0)],
            ink,
        )
        title_size = 32 if spec.get("open") else 28
        add_text(
            slide,
            Inches(0.75),
            Inches(1.05) if spec.get("open") else Inches(0.95),
            Inches(11.6),
            Inches(2.1) if spec.get("open") else Inches(1.55),
            [(spec["title"], title_size, ink, True, 0, 0)],
            ink,
        )
        if spec.get("open"):
            add_text(
                slide,
                Inches(0.75),
                Inches(4.6),
                Inches(10),
                Inches(1.2),
                [
                    ("NovitAI", 20, GREEN, True, 0, 8),
                    ("A digital twin of the radio access network.", 20, MUTED, False, 0, 0),
                ],
                ink,
            )
        else:
            body_lines = [(line, 20, ink, False, 0, 12) for line in spec["body"]]
            add_text(slide, Inches(0.75), Inches(2.7), Inches(11.7), Inches(3.9), body_lines, ink)
            rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.75), Inches(2.55), Inches(1.8), Inches(0.025))
            rule.fill.solid()
            rule.fill.fore_color.rgb = RULE if not dark else RGBColor(0x3A, 0x4A, 0x44)
            rule.line.fill.background()
        foot = spec.get("foot")
        if foot:
            add_text(
                slide,
                Inches(0.75),
                Inches(6.35),
                Inches(11.5),
                Inches(0.55),
                [(foot, 14, muted, False, 0, 0)],
                ink,
            )
        add_text(
            slide,
            Inches(0.75),
            Inches(7.05),
            Inches(6),
            Inches(0.3),
            [("NovitAI" if not spec.get("open") else "", 12, muted, False, 0, 0)],
            ink,
        )
        add_text(
            slide,
            Inches(11.1),
            Inches(7.05),
            Inches(1.5),
            Inches(0.3),
            [(f"{i}  /  {total}", 12, muted, False, 0, 0)],
            ink,
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(path)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "NovitAI-digital-twin.pptx"
    build(out)
    print(out)
