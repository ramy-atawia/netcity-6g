#!/usr/bin/env python3
"""High-level NovitAI fundraise deck. Problem and direction only."""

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
RULE = RGBColor(0xD9, 0xD3, 0xC8)

W = Inches(13.333)
H = Inches(7.5)


def _set_run(run, text, size, color, bold=False, font="Calibri"):
    run.text = text
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold
    run.font.name = font
    run.font.italic = False


def add_text(slide, l, t, w, h, lines, valign=MSO_ANCHOR.TOP):
    """lines: list of (text, size, color, bold, space_before, space_after)."""
    shape = slide.shapes.add_textbox(l, t, w, h)
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = valign
    for i, (text, size, color, bold, before, after) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_before = Pt(before)
        p.space_after = Pt(after)
        run = p.add_run()
        _set_run(run, text, size, color, bold)
    return shape


def bg(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def bar(slide, l, t, w, h, color):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, l, t, w, h)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    return shape


def footer(slide, n, total):
    add_text(
        slide,
        Inches(0.7),
        Inches(7.05),
        Inches(10),
        Inches(0.3),
        [("NovitAI", 12, MUTED, False, 0, 0)],
    )
    add_text(
        slide,
        Inches(11.2),
        Inches(7.05),
        Inches(1.4),
        Inches(0.3),
        [(f"{n}  /  {total}", 12, MUTED, False, 0, 0)],
    )


def build(path: Path) -> None:
    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H
    prs.core_properties.title = "NovitAI — the gate in front of the network plan"
    prs.core_properties.author = "NovitAI"
    blank = prs.slide_layouts[6]
    total = 5

    # 1. Open
    s = prs.slides.add_slide(blank)
    bg(s, PAPER)
    bar(s, Inches(0), Inches(0), Inches(0.18), H, GREEN)
    add_text(s, Inches(0.85), Inches(1.7), Inches(11), Inches(0.4), [("NovitAI", 18, GREEN, True, 0, 0)])
    add_text(
        s,
        Inches(0.85),
        Inches(2.3),
        Inches(11.2),
        Inches(2.4),
        [("A network plan should pass both tests before it is applied.", 40, INK, True, 0, 0)],
    )
    add_text(
        s,
        Inches(0.85),
        Inches(5.15),
        Inches(10),
        Inches(1.2),
        [
            ("One twin of the network.", 20, MUTED, False, 0, 6),
            ("A reading of the service, and a reading of the money.", 20, MUTED, False, 0, 0),
        ],
    )

    # 2. Problem
    s = prs.slides.add_slide(blank)
    bg(s, PAPER)
    bar(s, Inches(0), Inches(0), Inches(0.18), H, GREEN)
    add_text(s, Inches(0.85), Inches(0.45), Inches(11), Inches(0.35), [("The problem", 14, GREEN, True, 0, 0)])
    add_text(
        s,
        Inches(0.85),
        Inches(1.0),
        Inches(11.5),
        Inches(1.6),
        [("Software will propose the plan. The two checks do not meet.", 32, INK, True, 0, 0)],
    )
    add_text(
        s,
        Inches(0.85),
        Inches(2.9),
        Inches(11.2),
        Inches(3.6),
        [
            ("An agent will choose sites, power, and spectrum.", 22, INK, False, 0, 14),
            ("One check asks whether the service holds.", 22, INK, False, 0, 14),
            ("Another check asks whether the money holds.", 22, INK, False, 0, 14),
            ("They are not run on the same plan, at the same moment.", 22, INK, False, 0, 18),
            ("A plan can clear the radio and still be a bad business.", 22, INK, True, 0, 8),
            ("A plan can clear the spreadsheet and still miss the service.", 22, INK, True, 0, 0),
        ],
    )
    footer(s, 2, total)

    # 3. Why now
    s = prs.slides.add_slide(blank)
    bg(s, PAPER)
    bar(s, Inches(0), Inches(0), Inches(0.18), H, GREEN)
    add_text(s, Inches(0.85), Inches(0.45), Inches(11), Inches(0.35), [("Why this is sharper now", 14, GREEN, True, 0, 0)])
    add_text(
        s,
        Inches(0.85),
        Inches(1.0),
        Inches(11.5),
        Inches(1.5),
        [("The next network is denser, and the traffic is no longer one kind.", 32, INK, True, 0, 0)],
    )
    add_text(
        s,
        Inches(0.85),
        Inches(3.0),
        Inches(11.2),
        Inches(3.4),
        [
            ("More sites, and energy that can decide whether a site pays for itself.", 22, INK, False, 0, 16),
            ("Ordinary mobile use, uplink-heavy immersive and agent use, and short critical messages.", 22, INK, False, 0, 16),
            ("A single quality score cannot see all of that.", 22, INK, False, 0, 8),
            ("A cost spreadsheet cannot see the radio.", 22, INK, False, 0, 0),
        ],
    )
    footer(s, 3, total)

    # 4. Direction
    s = prs.slides.add_slide(blank)
    bg(s, PAPER)
    bar(s, Inches(0), Inches(0), Inches(0.18), H, GREEN)
    add_text(s, Inches(0.85), Inches(0.45), Inches(11), Inches(0.35), [("The direction", 14, GREEN, True, 0, 0)])
    add_text(
        s,
        Inches(0.85),
        Inches(1.0),
        Inches(11.5),
        Inches(1.4),
        [("One twin. Two readings. The plan moves only if both say yes.", 32, INK, True, 0, 0)],
    )
    add_text(
        s,
        Inches(0.85),
        Inches(2.85),
        Inches(11.2),
        Inches(3.6),
        [
            ("The twin holds one picture of the network.", 22, INK, False, 0, 14),
            ("Every proposed plan is read for the service, and read for the money, over the life of the decision.", 22, INK, False, 0, 14),
            ("When one side cannot change the answer, a simpler check is enough.", 22, INK, False, 0, 14),
            ("The twin’s job is to know the difference, and to stop the plan when it is not.", 22, INK, True, 0, 0),
        ],
    )
    footer(s, 4, total)

    # 5. Ask
    s = prs.slides.add_slide(blank)
    bg(s, INK)
    bar(s, Inches(0), Inches(0), Inches(0.18), H, GREEN)
    add_text(s, Inches(0.85), Inches(0.55), Inches(11), Inches(0.35), [("The raise", 14, RGBColor(0x8F, 0xC9, 0xA8), True, 0, 0)])
    add_text(
        s,
        Inches(0.85),
        Inches(1.15),
        Inches(11.5),
        Inches(1.8),
        [("Take the gate from a research twin to one operator pilot.", 32, WHITE, True, 0, 0)],
    )
    add_text(
        s,
        Inches(0.85),
        Inches(3.3),
        Inches(11.2),
        Inches(2.2),
        [
            ("A realistic traffic mix, and a multi-year view of cost.", 22, RGBColor(0xE4, 0xE0, 0xD8), False, 0, 12),
            ("An agent that must call the twin before it acts, and a reason when a plan is refused.", 22, RGBColor(0xE4, 0xE0, 0xD8), False, 0, 12),
            ("One planning pilot, on an operator’s own area.", 22, RGBColor(0xE4, 0xE0, 0xD8), False, 0, 0),
        ],
    )
    add_text(
        s,
        Inches(0.85),
        Inches(6.15),
        Inches(8),
        Inches(0.7),
        [("sales@novitai.net", 20, WHITE, True, 0, 0)],
    )

    # Kill unused theme color warning by referencing RULE in a hairline on slide 2? Keep RULE used.
    bar(prs.slides[1], Inches(0.85), Inches(2.65), Inches(2.2), Inches(0.03), RULE)

    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(path)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "NovitAI-digital-twin.pptx"
    build(out)
    print(out)
