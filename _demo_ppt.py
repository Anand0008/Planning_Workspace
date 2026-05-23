"""Generate the V10 IDRE Reports Bot client demo PowerPoint.

Builds local/demo/V10-client-demo.pptx from scratch using python-pptx.
Native PowerPoint shapes (editable), navy + green theme, 23 slides per
the spec at local/docs/superpowers/specs/2026-05-21-demo-deliverables-design.md.
"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt, Emu


# ── Theme ────────────────────────────────────────────────────────────────────
NAVY = RGBColor(0x0F, 0x2A, 0x4A)      # primary
NAVY_DARK = RGBColor(0x08, 0x1A, 0x33)
GREEN = RGBColor(0x2E, 0x8B, 0x57)     # accent: "shipped"
AMBER = RGBColor(0xC8, 0x86, 0x21)     # accent: "history"
GRAY_LT = RGBColor(0xF4, 0xF6, 0xFA)
GRAY_MD = RGBColor(0xC9, 0xCE, 0xD8)
GRAY_DK = RGBColor(0x4A, 0x55, 0x68)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TEXT = RGBColor(0x1B, 0x22, 0x32)

FONT_HEAD = "Calibri"
FONT_BODY = "Calibri"

# 16:9 slide size
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


# ── Helpers ──────────────────────────────────────────────────────────────────
def new_slide(prs: Presentation):
    """Blank slide with bg + footer."""
    blank = prs.slide_layouts[6]
    s = prs.slides.add_slide(blank)
    # background fill
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, SLIDE_H)
    bg.line.fill.background()
    bg.fill.solid()
    bg.fill.fore_color.rgb = WHITE
    bg.shadow.inherit = False
    # nudge the bg behind everything else
    spTree = bg._element.getparent()
    spTree.remove(bg._element)
    spTree.insert(2, bg._element)
    return s


def add_text(slide, left, top, width, height, text, *,
             size=18, bold=False, color=TEXT, align=PP_ALIGN.LEFT,
             font=FONT_BODY, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    if isinstance(text, str):
        text = [text]
    for i, line in enumerate(text):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.name = font
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def add_band(slide, top, height, color=NAVY):
    band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, top, SLIDE_W, height)
    band.line.fill.background()
    band.fill.solid()
    band.fill.fore_color.rgb = color
    return band


def add_box(slide, left, top, width, height, *,
            fill=GRAY_LT, line=GRAY_MD, line_width=Pt(0.75), rounded=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    b = slide.shapes.add_shape(shape_type, left, top, width, height)
    b.fill.solid()
    b.fill.fore_color.rgb = fill
    b.line.color.rgb = line
    b.line.width = line_width
    return b


def add_footer(slide, page_num, total=23):
    add_text(slide, Inches(0.4), Inches(7.15), Inches(8), Inches(0.3),
             "IDRE Reports Bot V10 — Client Demo · 2026-05-21",
             size=9, color=GRAY_DK)
    add_text(slide, Inches(11.8), Inches(7.15), Inches(1.2), Inches(0.3),
             f"{page_num} / {total}", size=9, color=GRAY_DK, align=PP_ALIGN.RIGHT)


def title_slide_template(slide, label, page_num, *, label_color=GREEN):
    """Section label band at top + page footer."""
    add_band(slide, top=Inches(0), height=Inches(0.18), color=label_color)
    add_text(slide, Inches(0.4), Inches(0.30), Inches(6), Inches(0.35),
             label, size=11, bold=True, color=label_color, font=FONT_HEAD)
    add_footer(slide, page_num)


def slide_title(slide, title_text, subtitle_text=None):
    add_text(slide, Inches(0.4), Inches(0.7), Inches(12.5), Inches(0.7),
             title_text, size=32, bold=True, color=NAVY, font=FONT_HEAD)
    if subtitle_text:
        add_text(slide, Inches(0.4), Inches(1.4), Inches(12.5), Inches(0.45),
                 subtitle_text, size=15, color=GRAY_DK, font=FONT_BODY)


# ── Slide builders ───────────────────────────────────────────────────────────
def slide_01_title(prs):
    s = new_slide(prs)
    # full-bleed navy
    add_band(s, top=Inches(0), height=Inches(7.5), color=NAVY)
    big = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, SLIDE_H)
    big.line.fill.background()
    big.fill.solid()
    big.fill.fore_color.rgb = NAVY

    add_text(s, Inches(0.4), Inches(0.4), Inches(6), Inches(0.4),
             "IDRE PLATFORM", size=13, bold=True, color=GREEN, font=FONT_HEAD)
    add_text(s, Inches(0.4), Inches(2.5), Inches(12.5), Inches(1.5),
             "Reports Bot V10", size=64, bold=True, color=WHITE, font=FONT_HEAD)
    add_text(s, Inches(0.4), Inches(3.9), Inches(12.5), Inches(0.6),
             "Production-ready · Live on AWS",
             size=22, color=GRAY_MD, font=FONT_BODY)

    # divider
    div = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.4), Inches(4.7),
                              Inches(1.2), Inches(0.06))
    div.fill.solid(); div.fill.fore_color.rgb = GREEN; div.line.fill.background()

    add_text(s, Inches(0.4), Inches(4.9), Inches(12.5), Inches(0.5),
             "Ask in plain English. Get a verified answer in seconds.",
             size=16, color=WHITE, font=FONT_BODY)

    add_text(s, Inches(0.4), Inches(6.7), Inches(8), Inches(0.4),
             "Client demo · 2026-05-21", size=11, color=GRAY_MD, font=FONT_BODY)
    return s


def slide_02_problem(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 1 · WHY THIS EXISTS", 2)
    slide_title(s, "The IDRE reports problem",
                "44 tables · 83 FK relationships · 80+ business terms · 9 user roles · daily-changing data")

    # 4 problem cards in a row
    cards = [
        ("\"Pending RFI\" = 2 enums",
         "Most people don't know it maps to PENDING_RFI + PENDING_INITIAL_RFI. Ask the wrong way → wrong number."),
        ("8+ payment types",
         "CASE_PAYMENT, CMS_INVOICE_PAYMENT, CAPITOL_BRIDGE_FEE, REFUND... 'Show me payments' is genuinely ambiguous."),
        ("9 roles, different views",
         "MA, PA, PS, AC, AM, CB, VT, VO, DQD — each sees a different subset of the 44 tables. You can't share SQL."),
        ("The same report, weekly",
         "Ashlee's daily email summary — 7 status buckets, sub-categories, MTD + today metrics — pulled by hand every morning."),
    ]
    card_w = Inches(2.9); card_h = Inches(3.3); gap = Inches(0.2)
    start_left = Inches(0.4)
    top = Inches(2.4)
    for i, (head, body) in enumerate(cards):
        left = start_left + (card_w + gap) * i
        add_box(s, left, top, card_w, card_h, fill=GRAY_LT, line=GRAY_MD, rounded=True)
        # accent stripe
        stripe = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, card_w, Inches(0.12))
        stripe.fill.solid(); stripe.fill.fore_color.rgb = AMBER; stripe.line.fill.background()
        add_text(s, left + Inches(0.2), top + Inches(0.4), card_w - Inches(0.4), Inches(0.6),
                 head, size=17, bold=True, color=NAVY, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(1.15), card_w - Inches(0.4), Inches(2.0),
                 body, size=13, color=TEXT, font=FONT_BODY)
    return s


def slide_03_what_it_is(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 1 · WHAT IT IS", 3)
    slide_title(s, "Ask. Verify. Answer.", "Plain-English questions, IDRE's live data, in seconds.")

    # Center the equation
    eq_top = Inches(3.0)
    eq_h = Inches(1.6)
    boxes = [
        ("YOU ASK", "How many disputes\nare in pending RFI?", NAVY),
        ("14 AGENTS RUN", "BM25 schema match\n7-tool SQL writer\nEXPLAIN gate", GREEN),
        ("YOU GET", "515\nplus SQL + trace", NAVY),
    ]
    box_w = Inches(3.6); box_h = Inches(2.0); gap = Inches(0.25)
    total_w = box_w * 3 + gap * 2
    arrow_w = Inches(0.45)
    # actual layout: box → arrow → box → arrow → box
    layout_w = box_w * 3 + arrow_w * 2 + gap * 2
    start_left = Emu(int((SLIDE_W - layout_w) / 2))

    cur_left = start_left
    for i, (label, body, color) in enumerate(boxes):
        add_box(s, cur_left, eq_top, box_w, box_h, fill=WHITE, line=color, line_width=Pt(2.5), rounded=True)
        add_text(s, cur_left, eq_top + Inches(0.25), box_w, Inches(0.4),
                 label, size=12, bold=True, color=color, align=PP_ALIGN.CENTER, font=FONT_HEAD)
        add_text(s, cur_left, eq_top + Inches(0.75), box_w, Inches(1.2),
                 body, size=18, color=TEXT, align=PP_ALIGN.CENTER, font=FONT_BODY, anchor=MSO_ANCHOR.TOP)
        cur_left = cur_left + box_w + gap
        if i < 2:
            arrow = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW,
                                       cur_left, eq_top + Inches(0.7), arrow_w, Inches(0.6))
            arrow.fill.solid(); arrow.fill.fore_color.rgb = NAVY; arrow.line.fill.background()
            cur_left = cur_left + arrow_w + gap

    add_text(s, Inches(0.4), Inches(5.5), Inches(12.5), Inches(0.5),
             "Same RDS cluster IDRE uses. Read-only. Role-aware. Every step audit-logged.",
             size=14, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    return s


def slide_04_before_after(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 1 · BEFORE / AFTER", 4)
    slide_title(s, "Before: a slack DM. After: a self-serve answer.")

    half_w = Inches(6.1)
    col_top = Inches(2.3); col_h = Inches(4.5)
    gap_x = Inches(0.4)

    # BEFORE column
    add_box(s, Inches(0.4), col_top, half_w, col_h, fill=GRAY_LT, line=GRAY_MD, rounded=True)
    stripe_b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.4), col_top, half_w, Inches(0.15))
    stripe_b.fill.solid(); stripe_b.fill.fore_color.rgb = AMBER; stripe_b.line.fill.background()
    add_text(s, Inches(0.6), col_top + Inches(0.3), half_w - Inches(0.4), Inches(0.5),
             "BEFORE — manual", size=14, bold=True, color=AMBER, font=FONT_HEAD)

    # Slack-style bubble
    bubble = add_box(s, Inches(0.7), col_top + Inches(1.0), half_w - Inches(0.6), Inches(0.9),
                     fill=WHITE, line=GRAY_MD, rounded=True)
    add_text(s, Inches(0.9), col_top + Inches(1.1), half_w - Inches(1.0), Inches(0.7),
             "“Hey, can someone pull the pending-RFI count for me real quick?”",
             size=13, color=TEXT, font=FONT_BODY)
    add_text(s, Inches(0.9), col_top + Inches(1.7), half_w - Inches(1.0), Inches(0.3),
             "Ashlee · 9:14am", size=10, color=GRAY_DK, font=FONT_BODY)

    add_text(s, Inches(0.7), col_top + Inches(2.5), half_w - Inches(0.6), Inches(1.6),
             ["•  Wait for an analyst to be free",
              "•  Find the right table",
              "•  Write + run + paste SQL",
              "•  Hope nobody asks again next week"],
             size=13, color=TEXT, font=FONT_BODY)

    # AFTER column
    left_a = Inches(0.4) + half_w + gap_x
    add_box(s, left_a, col_top, half_w, col_h, fill=GRAY_LT, line=GRAY_MD, rounded=True)
    stripe_a = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, left_a, col_top, half_w, Inches(0.15))
    stripe_a.fill.solid(); stripe_a.fill.fore_color.rgb = GREEN; stripe_a.line.fill.background()
    add_text(s, left_a + Inches(0.2), col_top + Inches(0.3), half_w - Inches(0.4), Inches(0.5),
             "AFTER — the bot", size=14, bold=True, color=GREEN, font=FONT_HEAD)

    add_box(s, left_a + Inches(0.3), col_top + Inches(1.0), half_w - Inches(0.6), Inches(0.7),
            fill=WHITE, line=GRAY_MD, rounded=True)
    add_text(s, left_a + Inches(0.5), col_top + Inches(1.15), half_w - Inches(1.0), Inches(0.45),
             "How many disputes are in pending RFI?",
             size=14, color=TEXT, font=FONT_BODY)

    # answer bubble
    add_box(s, left_a + Inches(0.3), col_top + Inches(1.9), half_w - Inches(0.6), Inches(1.6),
            fill=NAVY, line=NAVY, rounded=True)
    add_text(s, left_a + Inches(0.5), col_top + Inches(2.1), half_w - Inches(1.0), Inches(0.5),
             "1,306", size=42, bold=True, color=WHITE, font=FONT_HEAD)
    add_text(s, left_a + Inches(0.5), col_top + Inches(2.95), half_w - Inches(1.0), Inches(0.4),
             "verified · sub-second · with the live SQL", size=11, color=GREEN, font=FONT_BODY)

    add_text(s, left_a + Inches(0.3), col_top + Inches(3.8), half_w - Inches(0.6), Inches(0.5),
             "Anyone authorized can run this. Anytime.",
             size=12, color=GRAY_DK, font=FONT_BODY)
    return s


def slide_05_whats_different(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 1 · WHY V10 IS DIFFERENT", 5)
    slide_title(s, "Three things V10 does that no earlier version did")

    items = [
        ("Reconnected pipe",
         "V8 silently orphaned schema + rules context. V10 Node 4 re-injects them as XML blocks (<schema>, <rules>, <role>) into the SQL Writer's user message. The LLM finally sees IDRE's 8 cross-cutting rules.",
         "fix"),
        ("Mandatory EXPLAIN gate",
         "Every generated SQL is dry-run via EXPLAIN + LIMIT-5 on the read replica before the SQL Writer can declare it final. This is the V10-specific safety net.",
         "verify"),
        ("13-field audit log",
         "Every query records :now anchor, knowledge_sha, tool calls, EXPLAIN plan, and trace. Symmetric with feedback records — corrections carry the full reproducibility context forward.",
         "audit"),
    ]
    card_w = Inches(4.0); card_h = Inches(3.5); gap = Inches(0.25)
    total_w = card_w * 3 + gap * 2
    start_left = Emu(int((SLIDE_W - total_w) / 2))
    top = Inches(2.4)
    for i, (head, body, _tag) in enumerate(items):
        left = start_left + (card_w + gap) * i
        add_box(s, left, top, card_w, card_h, fill=WHITE, line=NAVY, line_width=Pt(1.5), rounded=True)
        # big number
        add_text(s, left + Inches(0.2), top + Inches(0.2), Inches(1.5), Inches(0.9),
                 f"0{i+1}", size=48, bold=True, color=GREEN, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(1.3), card_w - Inches(0.4), Inches(0.7),
                 head, size=20, bold=True, color=NAVY, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(2.1), card_w - Inches(0.4), Inches(1.8),
                 body, size=13, color=TEXT, font=FONT_BODY)
    return s


def slide_06_arch_overview(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 2 · ARCHITECTURE", 6)
    slide_title(s, "Three layers, one direction of flow")

    # 3 stacked layers
    layer_left = Inches(2.5); layer_w = Inches(8.3)
    layers = [
        ("UI LAYER", "Streamlit chat · persona selector · agent trace viewer · in-app feedback",
         Inches(2.0), NAVY),
        ("BRAIN — 14 SPECIALIST AGENTS", "context → ambiguity → schema → SQL → verify → execute → format", Inches(3.4), GREEN),
        ("DATA LAYER", "IDRE MySQL on AWS RDS · 44 tables · 83 FK relationships · read-only role-aware access",
         Inches(5.5), NAVY),
    ]
    for label, body, top, color in layers:
        add_box(s, layer_left, top, layer_w, Inches(1.5), fill=WHITE, line=color, line_width=Pt(2), rounded=True)
        add_text(s, layer_left + Inches(0.4), top + Inches(0.2), layer_w - Inches(0.8), Inches(0.5),
                 label, size=14, bold=True, color=color, font=FONT_HEAD)
        add_text(s, layer_left + Inches(0.4), top + Inches(0.7), layer_w - Inches(0.8), Inches(0.8),
                 body, size=14, color=TEXT, font=FONT_BODY)

    # arrows between layers
    for top in [Inches(3.0), Inches(5.1)]:
        a = s.shapes.add_shape(MSO_SHAPE.DOWN_ARROW, Inches(6.5), top, Inches(0.4), Inches(0.35))
        a.fill.solid(); a.fill.fore_color.rgb = GRAY_DK; a.line.fill.background()

    return s


def slide_07_14_agents(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 2 · THE 14-AGENT FLOW", 7)
    slide_title(s, "What happens when you press Enter")

    # 7 boxes top row + 7 boxes bottom row, joined by arrows
    agents_row1 = [
        ("Context\nLoader", "session, entities,\nglossary, role"),
        ("Ambiguity\nScorer", "vague time, vague\nentity, etc."),
        ("Clarification\nAgent", "asks a question\nif needed"),
        ("Schema\nMapper", "picks tables\n(BM25 + intent)"),
        ("Platform\nContext", "IDRE rules +\nreport cards"),
        ("Schema\nVerifier", "columns exist,\nindex info"),
        ("SQL Writer\n(Gemini + tools)", "writes SQL\nvia function calls"),
    ]
    agents_row2 = [
        ("SQL\nValidator", "safety + role\nrechecks"),
        ("Executor", "runs on\nRDS"),
        ("Debugger", "classifies errors,\ngenerates retries"),
        ("Post-\nProcessor", "business rules\n(dispute fmt, etc.)"),
        ("Output\nFormatter", "currency, dates,\ndays"),
        ("Response\nFormatter", "table + narrative\n+ suggestions"),
        ("Feedback\nInjector", "(Flow B only)\nretry with correction"),
    ]

    box_w = Inches(1.65); box_h = Inches(1.4); gap = Inches(0.13)
    row_w = box_w * 7 + gap * 6
    start_left = Emu(int((SLIDE_W - row_w) / 2))

    def draw_row(row, top):
        for i, (head, body) in enumerate(row):
            left = start_left + (box_w + gap) * i
            add_box(s, left, top, box_w, box_h, fill=WHITE, line=NAVY, line_width=Pt(1.25), rounded=True)
            # numbered chip
            chip = s.shapes.add_shape(MSO_SHAPE.OVAL, left + Inches(0.05), top + Inches(0.05),
                                       Inches(0.35), Inches(0.35))
            chip.fill.solid(); chip.fill.fore_color.rgb = GREEN; chip.line.fill.background()
            n = i + 1 if top == Inches(2.2) else i + 8
            add_text(s, left + Inches(0.05), top + Inches(0.05), Inches(0.35), Inches(0.35),
                     str(n), size=10, bold=True, color=WHITE, align=PP_ALIGN.CENTER, font=FONT_HEAD)
            add_text(s, left + Inches(0.0), top + Inches(0.4), box_w, Inches(0.65),
                     head, size=11, bold=True, color=NAVY, align=PP_ALIGN.CENTER, font=FONT_HEAD)
            add_text(s, left + Inches(0.05), top + Inches(0.95), box_w - Inches(0.1), Inches(0.45),
                     body, size=8, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
            # connector arrow on right edge except last
            if i < 6:
                a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW,
                                       left + box_w, top + Inches(0.55), gap, Inches(0.3))
                a.fill.solid(); a.fill.fore_color.rgb = GRAY_MD; a.line.fill.background()

    draw_row(agents_row1, Inches(2.2))
    draw_row(agents_row2, Inches(4.4))

    # vertical "loop back" indicator
    add_text(s, Inches(0.4), Inches(6.3), Inches(12.5), Inches(0.45),
             "Pipeline halts at the Ambiguity gate if needed. Debugger can retry up to 3 times. Every agent's I/O is logged.",
             size=12, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    return s


def slide_08_why_14(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 2 · WHY 14 AGENTS", 8)
    slide_title(s, "A team of specialists, not one giant brain")

    add_text(s, Inches(0.4), Inches(2.1), Inches(12.5), Inches(0.7),
             "V5 had 7 agents. V6 jumped to 16. Why we kept the graph.", size=18, bold=True, color=NAVY, font=FONT_HEAD)

    # two-column compare
    half_w = Inches(6.1); col_top = Inches(3.0); col_h = Inches(3.7)
    # V5 SHAPE column
    add_box(s, Inches(0.4), col_top, half_w, col_h, fill=GRAY_LT, line=GRAY_MD, rounded=True)
    add_text(s, Inches(0.6), col_top + Inches(0.2), half_w - Inches(0.4), Inches(0.5),
             "V5 (7 agents) — last demo'd", size=14, bold=True, color=AMBER, font=FONT_HEAD)
    add_text(s, Inches(0.6), col_top + Inches(0.85), half_w - Inches(0.4), Inches(2.5),
             ["•  ChromaDB schema embeddings (MiniLM)",
              "•  Single SQL writer with stuffed prompt",
              "•  No entity tracking, no pronouns",
              "•  No platform context, no business rules",
              "•  Single audit field per query"],
             size=13, color=TEXT, font=FONT_BODY)

    # V10 SHAPE column
    left_a = Inches(0.4) + half_w + Inches(0.3)
    add_box(s, left_a, col_top, half_w, col_h, fill=WHITE, line=GREEN, line_width=Pt(2), rounded=True)
    add_text(s, left_a + Inches(0.2), col_top + Inches(0.2), half_w - Inches(0.4), Inches(0.5),
             "V10 (14 agents) — today", size=14, bold=True, color=GREEN, font=FONT_HEAD)
    add_text(s, left_a + Inches(0.2), col_top + Inches(0.85), half_w - Inches(0.4), Inches(2.5),
             ["•  Pure BM25 (V7's embeddings hurt accuracy −20.6%)",
              "•  7-tool SQL writer with mandatory EXPLAIN gate",
              "•  Entity registry + LLM anaphora resolver",
              "•  8 cross-cutting rules + 13 report cards",
              "•  13-field audit log per query"],
             size=13, color=TEXT, font=FONT_BODY)
    return s


def slide_09_guardrails(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 2 · GUARDRAILS", 9)
    slide_title(s, "Four safety nets between you and a wrong answer")

    rails = [
        ("9 ambiguity flags", "vague_time, ambiguous_payment_type, ambiguous_closure_type, party reference, and 5 more. Score > 30% → halt + ask.", "ASK"),
        ("3-point role gate", "Context loader filters → schema mapper hides forbidden tables from LLM → validator re-checks at write time.", "FILTER"),
        ("EXPLAIN gate", "Mandatory verify_sql_executes tool runs EXPLAIN + LIMIT-5 on read replica before SQL is final.", "BLOCK"),
        ("14 retry patterns", "Debugger classifies SQL failures into HALLUCINATED_COLUMN, NO_SQL_EMITTED, TIMEOUT, etc. — generates corrective hint and retries (max 3).", "FIX"),
    ]
    card_w = Inches(2.9); card_h = Inches(3.5); gap = Inches(0.2)
    total_w = card_w * 4 + gap * 3
    start_left = Emu(int((SLIDE_W - total_w) / 2))
    top = Inches(2.4)
    for i, (head, body, chip) in enumerate(rails):
        left = start_left + (card_w + gap) * i
        add_box(s, left, top, card_w, card_h, fill=WHITE, line=NAVY, line_width=Pt(1.5), rounded=True)
        chip_box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                       left + Inches(0.2), top + Inches(0.25),
                                       Inches(1.0), Inches(0.45))
        chip_box.fill.solid(); chip_box.fill.fore_color.rgb = GREEN; chip_box.line.fill.background()
        add_text(s, left + Inches(0.2), top + Inches(0.27), Inches(1.0), Inches(0.4),
                 chip, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(0.95), card_w - Inches(0.4), Inches(0.7),
                 head, size=17, bold=True, color=NAVY, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(1.85), card_w - Inches(0.4), Inches(1.5),
                 body, size=12, color=TEXT, font=FONT_BODY)
    return s


def slide_10_audit_feedback(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 2 · AUDIT + FEEDBACK", 10)
    slide_title(s, "Every query is logged. Every result can be corrected.")

    # left half: audit log preview
    half_w = Inches(6.1); col_top = Inches(2.2); col_h = Inches(4.7)
    add_box(s, Inches(0.4), col_top, half_w, col_h, fill=GRAY_LT, line=GRAY_MD, rounded=True)
    add_text(s, Inches(0.6), col_top + Inches(0.2), half_w - Inches(0.4), Inches(0.5),
             "Audit log — 12 fields per query", size=14, bold=True, color=NAVY, font=FONT_HEAD)
    audit_lines = [
        '{ "session_id": "abc-...",',
        '  "user_query": "How many disputes are pending RFI?",',
        '  "user_role": "MA",',
        '  "now_anchor_iso": "2026-05-21T03:18:21Z",',
        '  "knowledge_git_sha": "f59afc7",',
        '  "rule_names": ["R1_outstanding",...],',
        '  "ambiguity_score": 0.0, "ambiguity_flags": [],',
        '  "tool_calls_log": [5 entries],',
        '  "agent_trace": [14 entries],',
        '  "validated_sql": "SELECT COUNT(*)...",',
        '  "explain_plan": {key: "ref",rows:...},',
        '  "row_count": 515, "was_capped": false,',
        '  "narrative": "...", "suggestions": [3] }',
    ]
    add_text(s, Inches(0.6), col_top + Inches(0.75), half_w - Inches(0.4), Inches(3.8),
             audit_lines, size=11, color=TEXT, font="Consolas")

    # right half: feedback loop arrow diagram
    left_a = Inches(0.4) + half_w + Inches(0.3)
    add_box(s, left_a, col_top, half_w, col_h, fill=WHITE, line=GREEN, line_width=Pt(2), rounded=True)
    add_text(s, left_a + Inches(0.2), col_top + Inches(0.2), half_w - Inches(0.4), Inches(0.5),
             "Feedback loop — one click", size=14, bold=True, color=GREEN, font=FONT_HEAD)

    # 4-step diagram
    steps = [
        ("1", "Bot answers", "\"1,306 disputes pending RFI\""),
        ("2", "You click Bad result", "select error category + free-text note"),
        ("3", "Bot re-runs pipeline", "feedback injector prepends correction hint"),
        ("4", "Better answer", "logged for future-you and future-them"),
    ]
    step_top = col_top + Inches(0.95)
    step_h = Inches(0.85)
    for i, (n, head, body) in enumerate(steps):
        y = step_top + step_h * i + Inches(0.1) * i
        chip = s.shapes.add_shape(MSO_SHAPE.OVAL, left_a + Inches(0.3), y, Inches(0.5), Inches(0.5))
        chip.fill.solid(); chip.fill.fore_color.rgb = GREEN; chip.line.fill.background()
        add_text(s, left_a + Inches(0.3), y, Inches(0.5), Inches(0.5),
                 n, size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
        add_text(s, left_a + Inches(1.0), y, half_w - Inches(1.2), Inches(0.4),
                 head, size=13, bold=True, color=NAVY, font=FONT_HEAD)
        add_text(s, left_a + Inches(1.0), y + Inches(0.35), half_w - Inches(1.2), Inches(0.5),
                 body, size=11, color=GRAY_DK, font=FONT_BODY)
    return s


def slide_11_how_to_use(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 3 · HOW TO USE", 11)
    slide_title(s, "Four steps from open-browser to answer")

    steps = [
        ("1", "Open the bot",
         "Go to the URL. Enter the team password.",
         "(your URL was shared with the demo invite)"),
        ("2", "Pick your persona",
         "Sidebar dropdown. Master Admin, View-Only, etc.",
         "Different personas see different tables."),
        ("3", "Ask in plain English",
         "Type your question. Press Enter.",
         "\"How many disputes are pending RFI?\""),
        ("4", "Read · Act · Feedback",
         "See the answer, expand the trace if you want, give feedback.",
         "The bot remembers; the team benefits."),
    ]
    card_w = Inches(2.9); card_h = Inches(4.2); gap = Inches(0.2)
    total_w = card_w * 4 + gap * 3
    start_left = Emu(int((SLIDE_W - total_w) / 2))
    top = Inches(2.3)
    for i, (n, head, body, footnote) in enumerate(steps):
        left = start_left + (card_w + gap) * i
        add_box(s, left, top, card_w, card_h, fill=WHITE, line=NAVY, line_width=Pt(1.5), rounded=True)
        # large number
        add_text(s, left + Inches(0.2), top + Inches(0.2), Inches(1.5), Inches(1.4),
                 n, size=64, bold=True, color=GREEN, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(1.6), card_w - Inches(0.4), Inches(0.7),
                 head, size=18, bold=True, color=NAVY, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(2.35), card_w - Inches(0.4), Inches(1.2),
                 body, size=12, color=TEXT, font=FONT_BODY)
        add_text(s, left + Inches(0.2), top + Inches(3.5), card_w - Inches(0.4), Inches(0.6),
                 footnote, size=10, color=GRAY_DK, font=FONT_BODY)
    return s


def slide_12_feedback(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 3 · HOW TO GIVE FEEDBACK", 12)
    slide_title(s, "Don't email anyone. Don't file a ticket. Just click.")

    # Big screenshot-style mock with the feedback panel
    panel_left = Inches(2.4); panel_w = Inches(8.5); panel_top = Inches(2.2); panel_h = Inches(4.5)
    add_box(s, panel_left, panel_top, panel_w, panel_h, fill=WHITE, line=GRAY_MD, line_width=Pt(1.5), rounded=True)
    # title bar
    add_box(s, panel_left, panel_top, panel_w, Inches(0.4), fill=NAVY, line=NAVY)
    add_text(s, panel_left + Inches(0.2), panel_top + Inches(0.05), Inches(6), Inches(0.3),
             "Query Feedback", size=12, bold=True, color=WHITE, font=FONT_HEAD)

    # buttons
    btn_top = panel_top + Inches(0.65)
    bad = add_box(s, panel_left + Inches(0.3), btn_top, Inches(2.0), Inches(0.6),
                   fill=AMBER, line=AMBER, rounded=True)
    add_text(s, panel_left + Inches(0.3), btn_top, Inches(2.0), Inches(0.6),
             "✖  Bad result", size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
    good = add_box(s, panel_left + Inches(2.5), btn_top, Inches(2.0), Inches(0.6),
                    fill=GREEN, line=GREEN, rounded=True)
    add_text(s, panel_left + Inches(2.5), btn_top, Inches(2.0), Inches(0.6),
             "✔  Good result", size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)

    add_text(s, panel_left + Inches(0.3), panel_top + Inches(1.55), Inches(6), Inches(0.4),
             "If \"Bad result\", pick what went wrong:",
             size=12, bold=True, color=NAVY, font=FONT_HEAD)

    cats = ["Wrong tables", "Wrong filters", "Wrong time window", "Wrong aggregation",
            "Missed an entity", "Other (free-text)"]
    for i, c in enumerate(cats):
        col = i % 2; row = i // 2
        x = panel_left + Inches(0.4) + Inches(4.0) * col
        y = panel_top + Inches(2.0) + Inches(0.35) * row
        # checkbox
        cb = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y + Inches(0.05), Inches(0.18), Inches(0.18))
        cb.fill.solid(); cb.fill.fore_color.rgb = WHITE
        cb.line.color.rgb = NAVY; cb.line.width = Pt(1)
        add_text(s, x + Inches(0.3), y, Inches(3.5), Inches(0.3),
                 c, size=12, color=TEXT, font=FONT_BODY)

    # final button
    retry = add_box(s, panel_left + Inches(0.3), panel_top + Inches(3.6),
                     Inches(4.0), Inches(0.7), fill=NAVY, line=NAVY, rounded=True)
    add_text(s, panel_left + Inches(0.3), panel_top + Inches(3.6), Inches(4.0), Inches(0.7),
             "Retry with correction →", size=14, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
    add_text(s, panel_left + Inches(4.5), panel_top + Inches(3.7), Inches(4), Inches(0.6),
             "Bot re-runs the pipeline with your hint.\nBoth the original and the fixed result are logged.",
             size=11, color=GRAY_DK, font=FONT_BODY)
    return s


def slide_13_what_we_capture(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 3 · WHAT WE CAPTURE", 13)
    slide_title(s, "Every query is reproducible — months later")

    fields = [
        ("user_query", "Exact words you typed"),
        ("user_role", "MA, PA, PS... (9 roles)"),
        ("now_anchor_iso", "Locked timestamp this query saw"),
        ("knowledge_git_sha", "Which knowledge/v10/ build was active"),
        ("rule_names", "Which of R1-R8 cross-cutting rules fired"),
        ("ambiguity_score", "0-1; + which flags raised"),
        ("tool_calls_log", "Every Gemini function call, every attempt"),
        ("agent_trace", "14 entries — one per agent"),
        ("generated_sql", "Each attempt's SQL"),
        ("validated_sql", "Final SQL after validator"),
        ("explain_plan", "MySQL's execution plan"),
        ("row_count + was_capped", "Result size + cap status"),
    ]
    cols = 3
    box_w = Inches(4.0); box_h = Inches(0.85); gap_x = Inches(0.15); gap_y = Inches(0.1)
    grid_w = box_w * cols + gap_x * (cols - 1)
    start_left = Emu(int((SLIDE_W - grid_w) / 2))
    top = Inches(2.3)
    for i, (key, desc) in enumerate(fields):
        col = i % cols; row = i // cols
        left = start_left + (box_w + gap_x) * col
        y = top + (box_h + gap_y) * row
        add_box(s, left, y, box_w, box_h, fill=GRAY_LT, line=GRAY_MD, rounded=True)
        add_text(s, left + Inches(0.2), y + Inches(0.1), box_w - Inches(0.4), Inches(0.35),
                 key, size=13, bold=True, color=NAVY, font="Consolas")
        add_text(s, left + Inches(0.2), y + Inches(0.45), box_w - Inches(0.4), Inches(0.35),
                 desc, size=11, color=GRAY_DK, font=FONT_BODY)
    add_text(s, Inches(0.4), Inches(6.5), Inches(12.5), Inches(0.4),
             "If a number is wrong, we can replay the exact query in the exact context. Reproducibility = trust.",
             size=12, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    return s


def slide_14_tech_core(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 3 · TECH STACK · CORE", 14)
    slide_title(s, "Core platform")

    # 5 logo-cards
    items = [
        ("Python 3.11", "Language runtime"),
        ("Streamlit", "Chat UI"),
        ("LangGraph", "Agent orchestration"),
        ("LangChain", "LLM glue + tools"),
        ("OpenTelemetry", "Tracing + observability"),
    ]
    card_w = Inches(2.3); card_h = Inches(3.3); gap = Inches(0.2)
    total_w = card_w * 5 + gap * 4
    start_left = Emu(int((SLIDE_W - total_w) / 2))
    top = Inches(2.6)
    for i, (name, role) in enumerate(items):
        left = start_left + (card_w + gap) * i
        add_box(s, left, top, card_w, card_h, fill=WHITE, line=NAVY, line_width=Pt(1.5), rounded=True)
        # logo placeholder — colored circle with first letter
        circle = s.shapes.add_shape(MSO_SHAPE.OVAL, left + Inches(0.75), top + Inches(0.45),
                                     Inches(0.8), Inches(0.8))
        circle.fill.solid(); circle.fill.fore_color.rgb = NAVY; circle.line.fill.background()
        add_text(s, left + Inches(0.75), top + Inches(0.45), Inches(0.8), Inches(0.8),
                 name[0], size=32, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(1.6), card_w - Inches(0.4), Inches(0.6),
                 name, size=15, bold=True, color=NAVY, align=PP_ALIGN.CENTER, font=FONT_HEAD)
        add_text(s, left + Inches(0.2), top + Inches(2.3), card_w - Inches(0.4), Inches(0.8),
                 role, size=12, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    add_text(s, Inches(0.4), Inches(6.5), Inches(12.5), Inches(0.3),
             "All open-source, all production-tested elsewhere.",
             size=11, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    return s


def slide_15_tech_llm_data(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 3 · TECH STACK · LLM + DATA + INFRA", 15)
    slide_title(s, "LLM, data, and infrastructure")

    items = [
        ("Gemini 3.1 Pro", "LLM brain", GREEN),
        ("MySQL / RDS", "IDRE database (staging)", NAVY),
        ("AWS EC2", "Compute (t3.medium AL2023)", NAVY),
        ("AWS CDK", "Infra-as-code deploy", NAVY),
        ("Secrets Manager", "Credentials", NAVY),
        ("Amazon Linux 2023", "OS", NAVY),
    ]
    card_w = Inches(1.95); card_h = Inches(3.3); gap = Inches(0.15)
    total_w = card_w * 6 + gap * 5
    start_left = Emu(int((SLIDE_W - total_w) / 2))
    top = Inches(2.6)
    for i, (name, role, color) in enumerate(items):
        left = start_left + (card_w + gap) * i
        add_box(s, left, top, card_w, card_h, fill=WHITE, line=color, line_width=Pt(1.5), rounded=True)
        circle = s.shapes.add_shape(MSO_SHAPE.OVAL, left + Inches(0.575), top + Inches(0.45),
                                     Inches(0.8), Inches(0.8))
        circle.fill.solid(); circle.fill.fore_color.rgb = color; circle.line.fill.background()
        add_text(s, left + Inches(0.575), top + Inches(0.45), Inches(0.8), Inches(0.8),
                 name[0], size=32, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
        add_text(s, left + Inches(0.1), top + Inches(1.55), card_w - Inches(0.2), Inches(0.7),
                 name, size=13, bold=True, color=color, align=PP_ALIGN.CENTER, font=FONT_HEAD)
        add_text(s, left + Inches(0.1), top + Inches(2.35), card_w - Inches(0.2), Inches(0.8),
                 role, size=11, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    add_text(s, Inches(0.4), Inches(6.5), Inches(12.5), Inches(0.3),
             "Everything sits inside AWS account 822804284820, us-east-1. No data leaves the VPC.",
             size=11, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    return s


def slide_16_the_ask(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 4 · THE ASK", 16)

    # big centered statement
    add_text(s, Inches(0.4), Inches(2.5), Inches(12.5), Inches(1.0),
             "Use it. Tell us what's wrong.", size=44, bold=True, color=NAVY,
             align=PP_ALIGN.CENTER, font=FONT_HEAD)
    div = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(5.9), Inches(3.5), Inches(1.5), Inches(0.06))
    div.fill.solid(); div.fill.fore_color.rgb = GREEN; div.line.fill.background()
    add_text(s, Inches(0.4), Inches(3.8), Inches(12.5), Inches(1.0),
             "Every \"bad result\" you flag makes the next answer better — for everyone.",
             size=20, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)

    asks = [
        "Try the report you'd normally ask an analyst to pull",
        "Try the report you've never asked because it was too much hassle",
        "Click ✖ when an answer is off, ✔ when it's right",
    ]
    for i, ask in enumerate(asks):
        y = Inches(5.0) + Inches(0.5) * i
        chip = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(3.0), y + Inches(0.08), Inches(0.3), Inches(0.3))
        chip.fill.solid(); chip.fill.fore_color.rgb = GREEN; chip.line.fill.background()
        add_text(s, Inches(3.4), y, Inches(8), Inches(0.4),
                 ask, size=15, color=TEXT, font=FONT_BODY)
    return s


def slide_17_qa(prs):
    s = new_slide(prs)
    title_slide_template(s, "ACT 4 · THANK YOU", 17)

    big = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, SLIDE_H)
    big.line.fill.background()
    big.fill.solid()
    big.fill.fore_color.rgb = NAVY
    spTree = big._element.getparent()
    spTree.remove(big._element)
    spTree.insert(2, big._element)

    add_text(s, Inches(0.4), Inches(2.8), Inches(12.5), Inches(1.4),
             "Thank you.", size=72, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER, font=FONT_HEAD)
    div = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.0), Inches(4.3), Inches(1.3), Inches(0.06))
    div.fill.solid(); div.fill.fore_color.rgb = GREEN; div.line.fill.background()
    add_text(s, Inches(0.4), Inches(4.6), Inches(12.5), Inches(0.6),
             "Questions?", size=28, color=GRAY_MD,
             align=PP_ALIGN.CENTER, font=FONT_BODY)

    add_text(s, Inches(0.4), Inches(6.7), Inches(12.5), Inches(0.4),
             "We'll stay on the line for as long as you want.",
             size=12, color=GRAY_MD, align=PP_ALIGN.CENTER, font=FONT_BODY)

    add_footer(s, 17)
    return s


# ── Appendix slides ──────────────────────────────────────────────────────────
def appendix_label(slide, page_num):
    add_band(slide, top=Inches(0), height=Inches(0.18), color=AMBER)
    add_text(slide, Inches(0.4), Inches(0.30), Inches(8), Inches(0.35),
             "APPENDIX · HISTORY", size=11, bold=True, color=AMBER, font=FONT_HEAD)
    add_footer(slide, page_num)


def slide_18_timeline(prs):
    s = new_slide(prs)
    appendix_label(s, 18)
    slide_title(s, "V5 → V10: a year of evolution")

    versions = [
        ("V5", "Last\nshown", "7 agents\nChromaDB + MiniLM", AMBER),
        ("V5+", "Lexical\ngrounding", "Glossary +\nintent regex", AMBER),
        ("V6", "Graph\npipeline", "7 → 16 agents\nHybrid retrieval", AMBER),
        ("V7", "Jina\nembeddings", "Code-aware 7B\n(hurt accuracy)", AMBER),
        ("V8", "RAG → MCP", "Gemini tools,\nChromaDB out", AMBER),
        ("V9", "Live\nverification", "IDRE API diff\n(+1.5% only)", AMBER),
        ("V10", "Production-\nready", "Regressions fixed,\nAWS deploy", GREEN),
    ]
    box_w = Inches(1.55); box_h = Inches(3.0); gap = Inches(0.15)
    total_w = box_w * 7 + gap * 6
    start_left = Emu(int((SLIDE_W - total_w) / 2))
    top = Inches(2.4)

    # connecting line
    line_y = top + Inches(0.6)
    line = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, start_left + Inches(0.5), line_y,
                               total_w - Inches(1.0), Inches(0.06))
    line.fill.solid(); line.fill.fore_color.rgb = GRAY_MD; line.line.fill.background()

    for i, (label, head, body, color) in enumerate(versions):
        left = start_left + (box_w + gap) * i
        # marker circle
        circle = s.shapes.add_shape(MSO_SHAPE.OVAL, left + Inches(0.575), line_y - Inches(0.15),
                                     Inches(0.4), Inches(0.4))
        circle.fill.solid(); circle.fill.fore_color.rgb = color; circle.line.fill.background()
        add_text(s, left, top + Inches(0.7), box_w, Inches(0.5),
                 label, size=18, bold=True, color=NAVY, align=PP_ALIGN.CENTER, font=FONT_HEAD)
        add_text(s, left, top + Inches(1.2), box_w, Inches(0.7),
                 head, size=12, bold=True, color=color, align=PP_ALIGN.CENTER, font=FONT_HEAD)
        add_text(s, left, top + Inches(1.95), box_w, Inches(1.0),
                 body, size=10, color=GRAY_DK, align=PP_ALIGN.CENTER, font=FONT_BODY)
    return s


def appendix_version_slide(prs, page_num, version, tagline, bullets):
    s = new_slide(prs)
    appendix_label(s, page_num)
    slide_title(s, f"{version} highlights", tagline)
    # bullet list, centered
    top = Inches(2.6)
    for i, b in enumerate(bullets):
        y = top + Inches(0.65) * i
        chip = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(2.5), y + Inches(0.1), Inches(0.3), Inches(0.3))
        chip.fill.solid(); chip.fill.fore_color.rgb = AMBER; chip.line.fill.background()
        add_text(s, Inches(2.5), y + Inches(0.1), Inches(0.3), Inches(0.3),
                 str(i + 1), size=10, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
        add_text(s, Inches(2.95), y, Inches(8.5), Inches(0.6),
                 b, size=15, color=TEXT, font=FONT_BODY)
    return s


def slide_19_v5plus_v6(prs):
    return appendix_version_slide(prs, 19,
        "V5+ → V6", "From bare schema mapping to grounded SQL with self-checks",
        [
            "Context Loader added — pulls entities, role, session history into every query",
            "Ambiguity Scorer added — flags vague time, vague entity, ambiguous payment type",
            "Business Glossary matching — \"pending RFI\" gets resolved to the right enum values",
            "SQL template library with parameterization — common reports skip the LLM entirely",
            "Self-verification prompt — second LLM call confirms the first one's SQL",
            "EXPLAIN check before exec — full table scans flagged, indexes preferred",
            "Few-shot examples from past successful queries injected into the prompt",
        ])


def slide_20_v7(prs):
    return appendix_version_slide(prs, 20,
        "V7", "Ground-truth report cards + a better embeddings model",
        [
            "Report reference card injection — when a query matches a known IDRE report, the ground-truth query logic (tables, JOINs, WHERE clauses) is injected into the prompt",
            "Fixed the CMS payment-type filter (CASE_PAYMENT, not CMS_INVOICE_PAYMENT)",
            "Fixed the due-dates metric card — now covers all 4 date columns, not just one",
            "Nomic Embed Code 7B replaces the smaller MiniLM model for schema search",
        ])


def slide_21_v8(prs):
    return appendix_version_slide(prs, 21,
        "V8", "RAG out. Tool-use in.",
        [
            "Replaced retrieval-augmented context with Gemini function calling (MCP-style)",
            "Six tools: get_report_reference, get_table_schema, get_enum_values, lookup_business_term, list_available_reports, get_pricing_info",
            "LLM decides on-demand what info it needs — instead of stuffing everything in the prompt",
            "Dropped the embedding model + ChromaDB + vector search entirely",
            "Schema Verifier added — confirms columns + index info before SQL is written",
            "Debugger agent added — classifies failures, generates retry hints",
        ])


def slide_22_v9(prs):
    return appendix_version_slide(prs, 22,
        "V9", "Execution-based verification against the live IDRE platform",
        [
            "idre_verifier agent added — calls real IDRE report APIs and compares the bot's SQL result against the API response",
            "If they diverge, the verifier generates a diff and feeds it back for correction",
            "Twelve report endpoints mapped: due-dates, case-analytics, case-balance, outstanding-payments, cms-payments, dashboard-stats, team-performance, unpaid-disputes, idre-payouts, daily-funds, daily-transactions, recent-activity",
            "Ground-truth becomes runtime, not just prompt-time",
        ])


def slide_23_v10(prs):
    s = new_slide(prs)
    appendix_label(s, 23)
    slide_title(s, "V10 highlights",
                "Every agent deepdived. Full traceability. Production deploy.")
    bullets = [
        "All 14 agents reviewed in V5+ → V10 historical context — each one re-justified, dead code removed, edges hardened",
        "Persistent logging — 12 reproducibility fields captured per query, written to data/audit_log.jsonl",
        "Derived-only pipeline — V9's known-path retired; one canonical entry point for every question",
        "All Gemini calls unified on gemini-3.1-pro-preview",
        "Deployed to AWS via CDK (account 822804284820, us-east-1, stack idre-reports-bot)",
        "251 unit tests passing; full end-to-end pipeline verified on the live host",
    ]
    top = Inches(2.5)
    for i, b in enumerate(bullets):
        y = top + Inches(0.6) * i
        chip = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(1.5), y + Inches(0.1), Inches(0.3), Inches(0.3))
        chip.fill.solid(); chip.fill.fore_color.rgb = GREEN; chip.line.fill.background()
        add_text(s, Inches(1.5), y + Inches(0.1), Inches(0.3), Inches(0.3),
                 str(i + 1), size=10, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE, font=FONT_HEAD)
        add_text(s, Inches(1.95), y, Inches(10), Inches(0.55),
                 b, size=14, color=TEXT, font=FONT_BODY)
    return s


# ── Main ─────────────────────────────────────────────────────────────────────
def build(out_path: Path) -> None:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    builders = [
        slide_01_title,
        slide_02_problem,
        slide_03_what_it_is,
        slide_04_before_after,
        slide_05_whats_different,
        slide_06_arch_overview,
        slide_07_14_agents,
        slide_08_why_14,
        slide_09_guardrails,
        slide_10_audit_feedback,
        slide_11_how_to_use,
        slide_12_feedback,
        slide_13_what_we_capture,
        slide_14_tech_core,
        slide_15_tech_llm_data,
        slide_16_the_ask,
        slide_17_qa,
        slide_18_timeline,
        slide_19_v5plus_v6,
        slide_20_v7,
        slide_21_v8,
        slide_22_v9,
        slide_23_v10,
    ]
    for fn in builders:
        fn(prs)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    print(f"Wrote {out_path} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    build(Path(r"<HOME>\downloads\local\demo\V10-client-demo.pptx"))
