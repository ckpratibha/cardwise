"""
CardWise — 1080p Animated User Tutorial Video Generator.

Renders a polished 1920x1080 (30 fps, ~48s) MP4 walkthrough video using Pillow + OpenCV
covering all 5 core user workflows in CardWise (UAE Credit Card Manager).

Output:
  docs/CardWise_User_Tutorial.mp4
"""

import math
import os
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1920, 1080
FPS = 30

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_DIR = os.path.join(PROJECT_ROOT, "docs")
OUT_VIDEO = os.path.join(OUT_DIR, "CardWise_User_Tutorial.mp4")

FONT_DIR = r"C:\Windows\Fonts"

# CardWise dark palette (RGB)
BG_MAIN = (11, 15, 25)         # #0b0f19
CARD_BG = (15, 23, 42)         # #0f172a
CARD_DARK = (2, 6, 23)         # #020617
BORDER = (30, 41, 59)          # #1e293b
BORDER_LIGHT = (51, 65, 85)    # #334155
TEXT_WHITE = (248, 250, 252)   # #f8fafc
TEXT_MUTED = (148, 163, 184)   # #94a3b8
TEXT_DIM = (100, 116, 139)     # #64748b

BLUE = (37, 99, 235)           # #2563eb
BLUE_LIGHT = (96, 165, 250)    # #60a5fa
INDIGO = (99, 102, 241)        # #6366f1
EMERALD = (16, 185, 129)       # #10b981
EMERALD_LIGHT = (52, 211, 153) # #34d399
PURPLE = (168, 85, 247)        # #a855f7
PURPLE_LIGHT = (216, 180, 254) # #d8b4fe
AMBER = (245, 158, 11)         # #f59e0b
AMBER_LIGHT = (252, 211, 77)   # #fcd34d
ROSE = (244, 63, 94)           # #f43f5e
ROSE_LIGHT = (253, 164, 175)   # #fda4af


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = os.path.join(FONT_DIR, name)
    if os.path.isfile(path):
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


FONTS = {
    "hero": load_font("segoeuib.ttf", 84),
    "h1": load_font("segoeuib.ttf", 56),
    "h2": load_font("segoeuib.ttf", 38),
    "h3": load_font("segoeuib.ttf", 28),
    "body": load_font("segoeui.ttf", 26),
    "body_b": load_font("segoeuib.ttf", 26),
    "sm": load_font("segoeui.ttf", 22),
    "sm_b": load_font("segoeuib.ttf", 22),
    "xs": load_font("segoeui.ttf", 18),
    "xs_b": load_font("segoeuib.ttf", 18),
    "mono": load_font("consola.ttf", 22),
    "mono_b": load_font("consolab.ttf", 24),
    "mono_lg": load_font("consolab.ttf", 38),
    "mono_sm": load_font("consolab.ttf", 18),
}


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def mix(c1, c2, alpha: float):
    a = max(0.0, min(1.0, alpha))
    return tuple(int(c1[i] * (1 - a) + c2[i] * a) for i in range(3))


def make_bg() -> Image.Image:
    """Create crisp dark CardWise canvas with subtle top ambient glow."""
    arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    arr[:, :] = BG_MAIN

    # Subtle radial blue/indigo glow in top-left and bottom-right
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    d1 = np.sqrt(((xx - 380) / 720.0) ** 2 + ((yy - 180) / 480.0) ** 2)
    g1 = np.clip(1.0 - d1, 0.0, 1.0) ** 2.2
    d2 = np.sqrt(((xx - 1600) / 700.0) ** 2 + ((yy - 900) / 480.0) ** 2)
    g2 = np.clip(1.0 - d2, 0.0, 1.0) ** 2.4

    arr[:, :, 0] = np.clip(arr[:, :, 0] + g1 * 18 + g2 * 22, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip(arr[:, :, 1] + g1 * 34 + g2 * 16, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip(arr[:, :, 2] + g1 * 76 + g2 * 56, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


BASE_BG = make_bg()


def draw_rounded_rect(draw, box, radius, fill, outline=None, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def draw_pill(draw, x, y, text, font, bg, fg, border=None, px=18, py=8):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    h = th + py * 2
    box = (x, y, x + tw + px * 2, y + h)
    draw_rounded_rect(draw, box, radius=h // 2, fill=bg, outline=border, width=2 if border else 0)
    draw.text((x + px - bbox[0], y + py - bbox[1]), text, font=font, fill=fg)
    return box[2]


def draw_check_icon(draw, cx, cy, size=14, color=EMERALD_LIGHT, width=3):
    """Draw a crisp vector checkmark (never relies on font glyphs)."""
    p1 = (cx - size * 0.45, cy + size * 0.02)
    p2 = (cx - size * 0.10, cy + size * 0.38)
    p3 = (cx + size * 0.50, cy - size * 0.35)
    draw.line([p1, p2, p3], fill=color, width=width, joint="curve")


def draw_logo(draw, x, y, size=56):
    draw_rounded_rect(draw, (x, y, x + size, y + size), radius=14, fill=BLUE, outline=BLUE_LIGHT, width=2)
    # Stylized card glyph inside logo
    pad = size // 4
    draw_rounded_rect(
        draw,
        (x + pad, y + pad + 4, x + size - pad, y + size - pad - 4),
        radius=4,
        fill=None,
        outline=TEXT_WHITE,
        width=3,
    )
    draw.line((x + pad + 2, y + size // 2 - 2, x + size - pad - 2, y + size // 2 - 2), fill=TEXT_WHITE, width=3)


def draw_top_chrome(draw, step_label: str, global_progress: float):
    # Top brand header
    draw_logo(draw, 84, 52, size=46)
    draw.text((146, 56), "CardWise", font=FONTS["h3"], fill=TEXT_WHITE)
    draw.text((286, 63), "UAE Credit Card Manager", font=FONTS["xs"], fill=TEXT_DIM)

    # Right step indicator
    if step_label:
        bbox = draw.textbbox((0, 0), step_label, font=FONTS["xs_b"])
        tw = bbox[2] - bbox[0]
        draw_pill(
            draw,
            WIDTH - 84 - tw - 36,
            56,
            step_label,
            FONTS["xs_b"],
            bg=(17, 29, 54),
            fg=BLUE_LIGHT,
            border=(37, 99, 235),
        )

    # Bottom sleek timeline progress bar
    bar_y = HEIGHT - 28
    draw_rounded_rect(draw, (84, bar_y, WIDTH - 84, bar_y + 6), radius=3, fill=BORDER)
    fill_w = int((WIDTH - 168) * max(0.0, min(1.0, global_progress)))
    if fill_w > 6:
        draw_rounded_rect(draw, (84, bar_y, 84 + fill_w, bar_y + 6), radius=3, fill=BLUE_LIGHT)


def draw_left_step_panel(draw, step_num: str, title_lines, bullets, p: float, accent=BLUE_LIGHT):
    e = ease_out_cubic(min(1.0, p * 2.4))
    y_off = int((1.0 - e) * 32)
    x0 = 88

    # Step badge
    draw_pill(
        draw,
        x0,
        195 + y_off,
        step_num,
        FONTS["xs_b"],
        bg=mix(BG_MAIN, accent, 0.16),
        fg=accent,
        border=mix(BG_MAIN, accent, 0.45),
    )

    # Title
    ty = 262 + y_off
    for line in title_lines:
        draw.text((x0, ty), line, font=FONTS["h1"], fill=TEXT_WHITE)
        ty += 68

    # Staggered bullet takeaways
    by = ty + 34
    for idx, b in enumerate(bullets):
        bp = ease_out_cubic((p - 0.14 - idx * 0.12) * 3.0)
        if bp <= 0.01:
            continue
        bx = x0 + int((1.0 - bp) * 24)
        col = mix(BG_MAIN, TEXT_MUTED, bp)
        dot_col = mix(BG_MAIN, accent, bp)
        draw.ellipse((bx, by + 10, bx + 12, by + 22), fill=dot_col)
        # Wrap long bullet gently
        draw.text((bx + 26, by), b, font=FONTS["body"], fill=col)
        by += 58


# =============================================================================
# SCENES
# =============================================================================

def render_intro(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)
    e = ease_out_cubic(min(1.0, p * 2.2))

    # Centered logo + hero copy
    cx = WIDTH // 2
    y_shift = int((1.0 - e) * 40)
    draw_logo(draw, cx - 44, 210 + y_shift, size=88)

    title = "CardWise"
    tb = draw.textbbox((0, 0), title, font=FONTS["hero"])
    draw.text((cx - (tb[2] - tb[0]) // 2, 326 + y_shift), title, font=FONTS["hero"], fill=TEXT_WHITE)

    sub = "Quick Start Video Guide — Master All Your UAE Credit Cards in 5 Steps"
    sb = draw.textbbox((0, 0), sub, font=FONTS["h3"])
    draw.text(
        (cx - (sb[2] - sb[0]) // 2, 434 + y_shift),
        sub,
        font=FONTS["h3"],
        fill=mix(BG_MAIN, BLUE_LIGHT, e),
    )

    desc = "Track Total Payment Due (AED), Installment Plans (EMIs), Finance Charges & Custom Due Reminders"
    db = draw.textbbox((0, 0), desc, font=FONTS["body"])
    draw.text(
        (cx - (db[2] - db[0]) // 2, 492 + y_shift),
        desc,
        font=FONTS["body"],
        fill=mix(BG_MAIN, TEXT_MUTED, e),
    )

    # 11 UAE bank pills staggered in 2 clean rows
    banks_row1 = ["ADCB", "HSBC UAE", "FAB", "Emirates NBD", "Emirates Islamic", "Mashreq"]
    banks_row2 = ["Standard Chartered", "Dubai Islamic Bank", "Ajman Bank", "CBD", "RAKBANK"]

    for row_idx, row in enumerate([banks_row1, banks_row2]):
        rp = ease_out_cubic((p - 0.25 - row_idx * 0.14) * 2.6)
        if rp <= 0.01:
            continue
        # Calculate total row width
        widths = [draw.textbbox((0, 0), b, font=FONTS["sm_b"])[2] + 40 for b in row]
        total_w = sum(widths) + (len(row) - 1) * 16
        rx = cx - total_w // 2
        ry = 605 + row_idx * 68 + int((1.0 - rp) * 20)
        for b, w in zip(row, widths):
            draw_pill(
                draw,
                rx,
                ry,
                b,
                FONTS["sm_b"],
                bg=mix(BG_MAIN, CARD_BG, rp),
                fg=mix(BG_MAIN, TEXT_WHITE, rp),
                border=mix(BG_MAIN, BORDER_LIGHT, rp),
                px=20,
                py=10,
            )
            rx += w + 16

    # Free tier pill at bottom
    fp = ease_out_cubic((p - 0.55) * 3.0)
    if fp > 0.01:
        badge = "Free up to 5 cards  •  100% AED Native  •  Zero Permanent PDF Storage"
        bb = draw.textbbox((0, 0), badge, font=FONTS["sm_b"])
        draw_pill(
            draw,
            cx - (bb[2] - bb[0]) // 2 - 24,
            790,
            badge,
            FONTS["sm_b"],
            bg=mix(BG_MAIN, (6, 78, 59), fp * 0.5),
            fg=mix(BG_MAIN, EMERALD_LIGHT, fp),
            border=mix(BG_MAIN, EMERALD, fp * 0.7),
            px=24,
            py=11,
        )

    draw_top_chrome(draw, "QUICK START GUIDE", gp)
    return img


def render_step1_add_card(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_step_panel(
        draw,
        "STEP 1 OF 5",
        ["Add Your", "Credit Cards"],
        [
            "Click 'Add Card' & enter bank, nickname & last 4 digits",
            "Set your AED credit limit and statement due day",
            "Save your PDF password once (Fernet AES encrypted)",
            "Free plan includes up to 5 cards; Pro is unlimited",
        ],
        p,
        accent=BLUE_LIGHT,
    )

    # Right UI Mockup: Add Card Modal + Live Credit Card Preview
    e = ease_out_cubic(min(1.0, p * 2.0))
    rx, ry = 950, 175 + int((1.0 - e) * 35)
    draw_rounded_rect(draw, (rx, ry, rx + 870, ry + 760), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)

    draw.text((rx + 36, ry + 28), "Add New Credit Card", font=FONTS["h3"], fill=TEXT_WHITE)
    draw.line((rx, ry + 82, rx + 870, ry + 82), fill=BORDER, width=2)

    # Visual Credit Card inside modal (100% fictional demo data)
    cx0, cy0 = rx + 195, ry + 114
    draw_rounded_rect(draw, (cx0, cy0, cx0 + 480, cy0 + 270), radius=22, fill=(28, 63, 158), outline=BLUE_LIGHT, width=2)
    draw.text((cx0 + 28, cy0 + 24), "REWARDS PLATINUM", font=FONTS["xs_b"], fill=(191, 219, 254))
    draw.text((cx0 + 28, cy0 + 50), "UAE DEMO BANK", font=FONTS["h2"], fill=TEXT_WHITE)
    draw.text((cx0 + 385, cy0 + 32), "Visa", font=FONTS["h3"], fill=TEXT_WHITE)
    # Gold chip
    draw_rounded_rect(draw, (cx0 + 28, cy0 + 118, cx0 + 82, cy0 + 156), radius=8, fill=AMBER)
    draw.text((cx0 + 150, cy0 + 124), "••••  ••••  ••••  1234", font=FONTS["mono_b"], fill=TEXT_WHITE)
    draw.text((cx0 + 28, cy0 + 196), "CREDIT LIMIT", font=FONTS["xs"], fill=(191, 219, 254))
    draw.text((cx0 + 28, cy0 + 220), "AED 20,000.00", font=FONTS["mono_b"], fill=TEXT_WHITE)

    # Form fields below card preview
    fields = [
        ("Bank Name", "UAE Demo Bank", 36, 418, 380),
        ("Last 4 Digits", "1234", 446, 418, 388),
        ("Credit Limit (AED)", "20,000", 36, 514, 380),
        ("PDF Password (Encrypted)", "••••••••  (Auto-unlocks PDFs)", 446, 514, 388),
    ]
    for idx, (label, val, fx, fy, fw) in enumerate(fields):
        fp = ease_out_cubic((p - 0.15 - idx * 0.1) * 3.0)
        draw.text((rx + fx, ry + fy), label, font=FONTS["xs_b"], fill=TEXT_MUTED)
        draw_rounded_rect(
            draw,
            (rx + fx, ry + fy + 28, rx + fx + fw, ry + fy + 76),
            radius=12,
            fill=CARD_DARK,
            outline=BLUE_LIGHT if (idx == 3 and p > 0.55) else BORDER_LIGHT,
            width=2,
        )
        typed_len = int(len(val) * fp)
        draw.text((rx + fx + 16, ry + fy + 40), val[:typed_len], font=FONTS["sm"], fill=TEXT_WHITE)

    # Save button with animated press highlight
    btn_active = p > 0.72
    btn_bg = EMERALD if btn_active else BLUE
    btn_text = "Card Saved" if btn_active else "+ Save Credit Card"
    draw_rounded_rect(draw, (rx + 560, ry + 648, rx + 834, ry + 712), radius=14, fill=btn_bg)
    tb = draw.textbbox((0, 0), btn_text, font=FONTS["body_b"])
    tx = rx + 560 + (274 - (tb[2] - tb[0])) // 2 - (12 if btn_active else 0)
    draw.text((tx, ry + 664), btn_text, font=FONTS["body_b"], fill=TEXT_WHITE)
    if btn_active:
        draw_check_icon(draw, tx + (tb[2] - tb[0]) + 20, ry + 680, size=18, color=TEXT_WHITE, width=3)

    draw_top_chrome(draw, "STEP 1 / 5  •  ADD CARDS", gp)
    return img


def render_step2_import(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_step_panel(
        draw,
        "STEP 2 OF 5",
        ["Upload Any", "Bank Statement"],
        [
            "Select your card & drop PDF, CSV, or Excel statements",
            "Works with all 11 UAE banks + any international card",
            "Locked PDFs unlock automatically with saved password",
            "Optional: set up Auto-Import from email underneath",
        ],
        p,
        accent=BLUE_LIGHT,
    )

    rx, ry = 950, 175
    draw_rounded_rect(draw, (rx, ry, rx + 870, ry + 560), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)
    draw.text((rx + 36, ry + 28), "Import Card Statement", font=FONTS["h3"], fill=TEXT_WHITE)

    # Selected Card dropdown
    draw.text((rx + 36, ry + 86), "1. SELECT CREDIT CARD", font=FONTS["xs_b"], fill=TEXT_MUTED)
    draw_rounded_rect(draw, (rx + 36, ry + 116, rx + 834, ry + 170), radius=12, fill=CARD_DARK, outline=BORDER_LIGHT, width=2)
    draw.text((rx + 56, ry + 130), "UAE Demo Bank - Rewards (*1234)  •  Saved Password Active", font=FONTS["sm_b"], fill=TEXT_WHITE)

    # Dropzone
    drop_ready = p > 0.45
    dz_outline = EMERALD if drop_ready else BLUE_LIGHT
    draw_rounded_rect(
        draw,
        (rx + 36, ry + 206, rx + 834, ry + 515),
        radius=20,
        fill=(12, 22, 38) if not drop_ready else (9, 32, 32),
        outline=dz_outline,
        width=2,
    )

    # Animated gliding PDF card
    slide = ease_out_cubic((p - 0.12) * 2.8)
    pdf_x = rx + 210 + int((1.0 - slide) * 280)
    pdf_y = ry + 258
    draw_rounded_rect(draw, (pdf_x, pdf_y, pdf_x + 450, pdf_y + 116), radius=16, fill=CARD_BG, outline=dz_outline, width=2)
    draw_pill(draw, pdf_x + 22, pdf_y + 34, "PDF", FONTS["xs_b"], bg=(127, 29, 29), fg=ROSE_LIGHT, px=14, py=8)
    draw.text((pdf_x + 112, pdf_y + 26), "Sample_Statement_Jan2026.pdf", font=FONTS["sm_b"], fill=TEXT_WHITE)
    status_txt = "Unlocked  •  25 transactions parsed" if drop_ready else "Decrypting with saved password..."
    draw.text((pdf_x + 112, pdf_y + 62), status_txt, font=FONTS["xs"], fill=EMERALD_LIGHT if drop_ready else AMBER_LIGHT)

    # Progress bar inside dropzone
    bar_p = ease_in_out((p - 0.18) * 2.5)
    draw_rounded_rect(draw, (rx + 170, ry + 420, rx + 700, ry + 436), radius=8, fill=BORDER)
    bw = int(530 * bar_p)
    if bw > 10:
        draw_rounded_rect(draw, (rx + 170, ry + 420, rx + 170 + bw, ry + 436), radius=8, fill=EMERALD if drop_ready else BLUE_LIGHT)

    caption = "Ready for 1-click review before saving" if drop_ready else "Detecting UAE bank layout & due summary..."
    cb = draw.textbbox((0, 0), caption, font=FONTS["xs_b"])
    draw.text((rx + 435 - (cb[2] - cb[0]) // 2, ry + 458), caption, font=FONTS["xs_b"], fill=EMERALD_LIGHT if drop_ready else TEXT_MUTED)

    # Compact optional Auto-Import bar below (matches simplified UI!)
    ey = ry + 595
    draw_rounded_rect(draw, (rx, ey, rx + 870, ey + 118), radius=22, fill=CARD_BG, outline=BORDER, width=2)
    draw.text((rx + 32, ey + 26), "Auto-Import Statements from Email", font=FONTS["body_b"], fill=TEXT_WHITE)
    draw_pill(draw, rx + 470, ey + 24, "OPTIONAL", FONTS["xs_b"], bg=BORDER, fg=TEXT_MUTED, px=12, py=4)
    draw.text((rx + 32, ey + 64), "Forward bank emails or connect Gmail / Outlook anytime.", font=FONTS["xs"], fill=TEXT_MUTED)
    draw_pill(draw, rx + 640, ey + 38, "Set Up Auto-Import", FONTS["xs_b"], bg=BORDER, fg=TEXT_WHITE, border=BORDER_LIGHT, px=18, py=10)

    draw_top_chrome(draw, "STEP 2 / 5  •  IMPORT STATEMENTS", gp)
    return img


def render_step3_review_shred(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_step_panel(
        draw,
        "STEP 3 OF 5",
        ["Review, Approve", "& Auto-Shred"],
        [
            "Check Total Payment Due & every parsed row first",
            "Installment Plans (EMIs) are separated automatically",
            "Unitemized interest & fees reconcile to the fils",
            "Original PDF is permanently shredded on approval",
        ],
        p,
        accent=PURPLE_LIGHT,
    )

    rx, ry = 940, 165
    draw_rounded_rect(draw, (rx, ry, rx + 890, ry + 785), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)

    # Statement Summary Strip
    draw_rounded_rect(draw, (rx + 28, ry + 28, rx + 862, ry + 132), radius=18, fill=CARD_DARK, outline=BORDER, width=2)
    summary_items = [
        ("PAYMENT DUE DATE", "Feb 15, 2026", AMBER_LIGHT, 52),
        ("TOTAL PAYMENT DUE", "AED 2,450.00", EMERALD_LIGHT, 315),
        ("FINANCE CHARGES", "AED 75.00", ROSE_LIGHT, 625),
    ]
    for lbl, val, col, sx in summary_items:
        draw.text((rx + sx, ry + 48), lbl, font=FONTS["xs_b"], fill=TEXT_DIM)
        draw.text((rx + sx, ry + 78), val, font=FONTS["mono_b"], fill=col)

    # Regular Spend Table
    draw.text((rx + 32, ry + 158), "REGULAR TRANSACTIONS", font=FONTS["xs_b"], fill=TEXT_MUTED)
    reg_rows = [
        ("2026-01-18", "FRESH MART SUPERMARKET DUBAI", "Groceries", "+AED 320.00", EMERALD_LIGHT),
        ("2026-01-16", "CITY FUEL STATION DUBAI", "Fuel", "+AED 140.00", AMBER_LIGHT),
        ("2026-01-14", "FINANCE CHARGES (RECONCILED)", "Financial & Fees", "+AED 75.00", ROSE_LIGHT),
    ]
    ty = ry + 194
    for idx, (dt, merch, cat, amt, col) in enumerate(reg_rows):
        rp = ease_out_cubic((p - 0.08 - idx * 0.08) * 3.0)
        if rp <= 0.01:
            continue
        draw_rounded_rect(draw, (rx + 28, ty, rx + 862, ty + 62), radius=12, fill=CARD_DARK, outline=BORDER, width=1)
        draw.text((rx + 46, ty + 20), dt, font=FONTS["mono_sm"], fill=TEXT_DIM)
        draw.text((rx + 185, ty + 18), merch, font=FONTS["xs_b"], fill=TEXT_WHITE)
        draw_pill(draw, rx + 545, ty + 14, cat, FONTS["xs"], bg=mix(CARD_DARK, col, 0.16), fg=col, px=12, py=5)
        draw.text((rx + 720, ty + 18), amt, font=FONTS["mono_sm"], fill=TEXT_WHITE)
        ty += 72

    # Dedicated Purple Installment Plans & EMIs Box
    ey = ry + 425
    ep = ease_out_cubic((p - 0.25) * 2.5)
    if ep > 0.01:
        draw_rounded_rect(
            draw,
            (rx + 28, ey, rx + 862, ey + 215),
            radius=18,
            fill=(24, 16, 42),
            outline=PURPLE,
            width=2,
        )
        draw.text((rx + 48, ey + 20), "Installment Plans & EMIs", font=FONTS["body_b"], fill=TEXT_WHITE)
        draw_pill(draw, rx + 365, ey + 18, "2 PLANS", FONTS["xs_b"], bg=(59, 29, 98), fg=PURPLE_LIGHT, px=12, py=4)

        emi_rows = [
            ("LAPTOP 0% INSTALLMENT PLAN (03/12)", "EMI 3/12", "+AED 450.00"),
            ("ELECTRONICS EASY PAY PLAN (02/06)", "EMI 2/6", "+AED 300.00"),
        ]
        iy = ey + 72
        for title, badge, amt in emi_rows:
            draw_rounded_rect(draw, (rx + 46, iy, rx + 844, iy + 58), radius=12, fill=(16, 12, 30), outline=(88, 28, 135), width=1)
            draw.text((rx + 64, iy + 18), title, font=FONTS["xs_b"], fill=TEXT_WHITE)
            draw_pill(draw, rx + 465, iy + 12, badge, FONTS["mono_sm"], bg=(88, 28, 135), fg=PURPLE_LIGHT, px=12, py=5)
            draw.text((rx + 685, iy + 18), amt, font=FONTS["mono_sm"], fill=PURPLE_LIGHT)
            iy += 68

    # Approve button + PDF Shredded badge
    approved = p > 0.68
    draw_rounded_rect(
        draw,
        (rx + 28, ry + 674, rx + 862, ry + 748),
        radius=16,
        fill=EMERALD if approved else BLUE,
    )
    bt = "Imported Successfully  •  Temporary PDF Shredded" if approved else "Approve & Import All Transactions"
    bb = draw.textbbox((0, 0), bt, font=FONTS["body_b"])
    btx = rx + 445 - (bb[2] - bb[0]) // 2 - (12 if approved else 0)
    draw.text((btx, ry + 694), bt, font=FONTS["body_b"], fill=TEXT_WHITE)
    if approved:
        draw_check_icon(draw, btx + (bb[2] - bb[0]) + 22, ry + 711, size=18, color=TEXT_WHITE, width=3)

    draw_top_chrome(draw, "STEP 3 / 5  •  REVIEW & APPROVE", gp)
    return img


def render_step4_categories(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_step_panel(
        draw,
        "STEP 4 OF 5",
        ["Custom Categories", "& Auto-Rules"],
        [
            "Create any custom category with icon, color & AED budget",
            "Change a category inline — right in Transactions or Import",
            "CardWise remembers the merchant rule automatically",
            "Future statements categorize that merchant on their own",
        ],
        p,
        accent=EMERALD_LIGHT,
    )

    rx, ry = 950, 185
    draw_rounded_rect(draw, (rx, ry, rx + 870, ry + 735), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)
    draw.text((rx + 36, ry + 28), "Transactions Ledger — Smart Learning", font=FONTS["h3"], fill=TEXT_WHITE)

    # Transaction Row being recategorized (100% fictional demo data)
    switched = p > 0.45
    draw_rounded_rect(draw, (rx + 32, ry + 104, rx + 838, ry + 260), radius=18, fill=CARD_DARK, outline=BLUE_LIGHT if not switched else EMERALD, width=2)
    draw.text((rx + 56, ry + 126), "2026-01-15   •   UAE Demo Bank (*1234)", font=FONTS["mono_sm"], fill=TEXT_DIM)
    draw.text((rx + 56, ry + 160), "SUNRISE COFFEE ROASTERS DUBAI", font=FONTS["body_b"], fill=TEXT_WHITE)
    draw.text((rx + 640, ry + 160), "+AED 45.00", font=FONTS["mono_b"], fill=TEXT_WHITE)

    # Category pill + Remember merchant checkbox
    if switched:
        draw_pill(draw, rx + 56, ry + 206, "Food & Dining", FONTS["xs_b"], bg=(17, 45, 78), fg=BLUE_LIGHT, border=BLUE, px=16, py=6)
    else:
        draw_pill(draw, rx + 56, ry + 206, "Other", FONTS["xs_b"], bg=BORDER, fg=TEXT_MUTED, border=BORDER_LIGHT, px=16, py=6)

    # Checked box: Remember merchant
    draw_rounded_rect(draw, (rx + 260, ry + 210, rx + 286, ry + 236), radius=6, fill=BLUE)
    draw_check_icon(draw, rx + 273, ry + 223, size=13, color=TEXT_WHITE, width=3)
    draw.text((rx + 298, ry + 211), "Remember merchant (checked automatically)", font=FONTS["xs"], fill=TEXT_MUTED)

    # Create Custom Category mini-card
    cy = ry + 300
    draw_rounded_rect(draw, (rx + 32, cy, rx + 838, cy + 265), radius=20, fill=(14, 21, 38), outline=BORDER_LIGHT, width=2)
    draw.text((rx + 58, cy + 24), "Need a new category? Create it on the spot:", font=FONTS["sm_b"], fill=TEXT_WHITE)

    # Custom category pills showcase
    cats = [
        ("Food & Dining", BLUE_LIGHT, "AED 1,500/mo"),
        ("Pet Care", ROSE_LIGHT, "AED 500/mo"),
        ("Car Service", AMBER_LIGHT, "AED 700/mo"),
        ("Sports & Gym", PURPLE_LIGHT, "AED 400/mo"),
    ]
    px0, py0 = rx + 58, cy + 78
    for idx, (cname, ccol, cbud) in enumerate(cats):
        cp = ease_out_cubic((p - 0.18 - idx * 0.09) * 3.0)
        if cp <= 0.01:
            continue
        col_x = px0 + (idx % 2) * 385
        col_y = py0 + (idx // 2) * 82
        draw_rounded_rect(draw, (col_x, col_y, col_x + 365, col_y + 66), radius=14, fill=CARD_DARK, outline=BORDER, width=1)
        draw_pill(draw, col_x + 14, col_y + 16, cname, FONTS["xs_b"], bg=mix(CARD_DARK, ccol, 0.18), fg=ccol, px=14, py=5)
        draw.text((col_x + 215, col_y + 22), cbud, font=FONTS["mono_sm"], fill=TEXT_MUTED)

    # Learned rule confirmation banner
    if p > 0.58:
        tp = ease_out_cubic((p - 0.58) * 3.2)
        ty = ry + 602 + int((1.0 - tp) * 20)
        draw_rounded_rect(draw, (rx + 32, ty, rx + 838, ty + 92), radius=16, fill=(6, 46, 38), outline=EMERALD, width=2)
        draw.text((rx + 58, ty + 18), "Merchant Rule Saved Automatically", font=FONTS["sm_b"], fill=EMERALD_LIGHT)
        draw_check_icon(draw, rx + 432, ty + 31, size=14, color=EMERALD_LIGHT, width=3)
        draw.text(
            (rx + 58, ty + 52),
            "Pattern 'SUNRISE COFFEE ROASTERS' -> Food & Dining (auto-matches future bills)",
            font=FONTS["xs"],
            fill=TEXT_WHITE,
        )

    draw_top_chrome(draw, "STEP 4 / 5  •  CATEGORIES & RULES", gp)
    return img


def render_step5_dashboard_reminders(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_step_panel(
        draw,
        "STEP 5 OF 5",
        ["Track Dues, Fees", "& Reminders"],
        [
            "View Total Payment Due & Current Balance per card",
            "Click Finance & Charges to audit interest & VAT",
            "Customize due reminders from 1 to 30 days (default 7)",
            "Sync once to Google, Apple, or Outlook via .ics feed",
        ],
        p,
        accent=AMBER_LIGHT,
    )

    rx, ry = 945, 165
    draw_rounded_rect(draw, (rx, ry, rx + 885, ry + 785), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)

    # Top KPI Row: Current Balance + Clickable Finance & Charges (100% fictional demo numbers)
    draw_rounded_rect(draw, (rx + 28, ry + 28, rx + 438, ry + 180), radius=20, fill=CARD_DARK, outline=BORDER_LIGHT, width=2)
    draw.text((rx + 52, ry + 48), "CURRENT BALANCE", font=FONTS["xs_b"], fill=TEXT_MUTED)
    draw.text((rx + 52, ry + 84), "AED 8,400.00", font=FONTS["mono_lg"], fill=TEXT_WHITE)
    draw.text((rx + 52, ry + 138), "Limit: AED 50,000   •   16.8% Utilized", font=FONTS["xs"], fill=EMERALD_LIGHT)

    draw_rounded_rect(draw, (rx + 458, ry + 28, rx + 857, ry + 180), radius=20, fill=(32, 12, 22), outline=ROSE, width=2)
    draw.text((rx + 482, ry + 48), "FINANCE & CHARGES", font=FONTS["xs_b"], fill=ROSE_LIGHT)
    draw.text((rx + 482, ry + 84), "AED 75.00", font=FONTS["mono_lg"], fill=ROSE_LIGHT)
    draw.text((rx + 482, ry + 138), "Click anytime for full interest & fee audit  ›", font=FONTS["xs"], fill=TEXT_MUTED)

    # Card Payment Due Banner (strictly labeled TOTAL PAYMENT DUE)
    by = ry + 210
    draw_rounded_rect(draw, (rx + 28, by, rx + 857, by + 130), radius=18, fill=(28, 22, 12), outline=AMBER, width=2)
    draw.text((rx + 54, by + 22), "PAYMENT DUE  •  UAE DEMO BANK (*1234)", font=FONTS["xs_b"], fill=AMBER_LIGHT)
    draw.text((rx + 54, by + 60), "Feb 15, 2026", font=FONTS["h3"], fill=TEXT_WHITE)
    draw_pill(draw, rx + 260, by + 60, "In 6d", FONTS["xs_b"], bg=(74, 48, 12), fg=AMBER_LIGHT, border=AMBER, px=14, py=5)
    draw.text((rx + 592, by + 22), "TOTAL PAYMENT DUE", font=FONTS["xs_b"], fill=EMERALD_LIGHT)
    draw.text((rx + 592, by + 56), "AED 2,450.00", font=FONTS["mono_lg"], fill=TEXT_WHITE)

    # Customizable Reminder Lead-Time Picker Card
    ry2 = ry + 372
    draw_rounded_rect(draw, (rx + 28, ry2, rx + 857, ry2 + 235), radius=20, fill=CARD_DARK, outline=BORDER_LIGHT, width=2)
    draw.text((rx + 54, ry2 + 24), "Payment Due Reminder Timing (1–30 Days)", font=FONTS["body_b"], fill=TEXT_WHITE)
    draw.text((rx + 54, ry2 + 62), "Synced across In-App Bell, Desktop Alerts & Private Calendar Feed (.ics)", font=FONTS["xs"], fill=TEXT_MUTED)

    # Animated preset highlight moving from 7d -> 5d -> 3d -> 7d
    presets = ["1 Day", "3 Days", "5 Days", "7 Days", "10 Days", "14 Days"]
    active_idx = 3 if p < 0.4 else (2 if p < 0.65 else (4 if p < 0.85 else 3))
    px = rx + 54
    for idx, label in enumerate(presets):
        is_sel = idx == active_idx
        px = draw_pill(
            draw,
            px,
            ry2 + 114,
            label,
            FONTS["sm_b"],
            bg=AMBER if is_sel else CARD_BG,
            fg=CARD_DARK if is_sel else TEXT_WHITE,
            border=AMBER_LIGHT if is_sel else BORDER_LIGHT,
            px=20,
            py=12,
        ) + 14

    draw.text(
        (rx + 54, ry2 + 184),
        f"Active alert window: {presets[active_idx]} before every card's due date",
        font=FONTS["xs_b"],
        fill=EMERALD_LIGHT,
    )
    draw_check_icon(draw, rx + 648, ry2 + 195, size=13, color=EMERALD_LIGHT, width=3)

    # Calendar feed footer strip
    cy2 = ry + 636
    draw_rounded_rect(draw, (rx + 28, cy2, rx + 857, cy2 + 112), radius=18, fill=(10, 26, 36), outline=BLUE, width=2)
    draw.text((rx + 54, cy2 + 22), "Private Calendar Feed (.ics) — Zero OAuth Needed", font=FONTS["sm_b"], fill=BLUE_LIGHT)
    draw.text((rx + 54, cy2 + 58), "Subscribe once in Google Calendar, Apple Calendar, or Outlook", font=FONTS["xs"], fill=TEXT_MUTED)

    draw_top_chrome(draw, "STEP 5 / 5  •  DASHBOARD & REMINDERS", gp)
    return img


def render_outro(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)
    cx = WIDTH // 2
    e = ease_out_cubic(min(1.0, p * 2.2))

    title = "Private, Secure & Built for the UAE"
    tb = draw.textbbox((0, 0), title, font=FONTS["h1"])
    draw.text((cx - (tb[2] - tb[0]) // 2, 175), title, font=FONTS["h1"], fill=TEXT_WHITE)

    sub = "No bank logins. No permanent PDF storage. Full control over your data."
    sb = draw.textbbox((0, 0), sub, font=FONTS["body"])
    draw.text((cx - (sb[2] - sb[0]) // 2, 255), sub, font=FONTS["body"], fill=TEXT_MUTED)

    # 3 Security Pillars
    pillars = [
        ("Zero PDF Storage", "Uploaded statements are shredded immediately after approval.", EMERALD_LIGHT),
        ("Fernet Encryption", "Saved PDF unlock passwords are encrypted at rest.", BLUE_LIGHT),
        ("UAE PDPL Ready", "1-click JSON export or permanent account deletion anytime.", PURPLE_LIGHT),
    ]
    card_w = 510
    gap = 36
    start_x = cx - (card_w * 3 + gap * 2) // 2
    for idx, (pt, pd, pcol) in enumerate(pillars):
        pp = ease_out_cubic((p - 0.12 - idx * 0.1) * 2.8)
        if pp <= 0.01:
            continue
        x0 = start_x + idx * (card_w + gap)
        y0 = 355 + int((1.0 - pp) * 26)
        draw_rounded_rect(draw, (x0, y0, x0 + card_w, y0 + 230), radius=24, fill=CARD_BG, outline=BORDER_LIGHT, width=2)
        draw_pill(draw, x0 + 28, y0 + 30, pt, FONTS["sm_b"], bg=mix(CARD_BG, pcol, 0.16), fg=pcol, px=16, py=8)
        # Simple 2-line wrap
        words = pd.split()
        mid = len(words) // 2
        draw.text((x0 + 28, y0 + 104), " ".join(words[:mid]), font=FONTS["sm"], fill=TEXT_MUTED)
        draw.text((x0 + 28, y0 + 140), " ".join(words[mid:]), font=FONTS["sm"], fill=TEXT_MUTED)

    # Pricing + CTA Box
    cp = ease_out_cubic((p - 0.35) * 2.5)
    if cp > 0.01:
        bx0 = cx - 640
        by0 = 655 + int((1.0 - cp) * 24)
        draw_rounded_rect(draw, (bx0, by0, bx0 + 1280, by0 + 205), radius=28, fill=(14, 24, 48), outline=BLUE_LIGHT, width=2)
        draw_logo(draw, bx0 + 44, by0 + 70, size=64)
        draw.text((bx0 + 132, by0 + 50), "Get Started Free with CardWise", font=FONTS["h2"], fill=TEXT_WHITE)
        draw.text(
            (bx0 + 132, by0 + 110),
            "Free up to 5 cards forever  •  CardWise Pro: AED 15/mo or AED 100/yr (Save 44%)",
            font=FONTS["sm"],
            fill=BLUE_LIGHT,
        )
        draw_pill(draw, bx0 + 995, by0 + 74, "Start Free  ->", FONTS["body_b"], bg=BLUE, fg=TEXT_WHITE, px=28, py=14)

    draw_top_chrome(draw, "CARDWISE  •  GET STARTED", gp)
    return img


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    # (duration_seconds, render_fn)
    scenes = [
        (5.5, render_intro),
        (7.0, render_step1_add_card),
        (7.5, render_step2_import),
        (8.0, render_step3_review_shred),
        (8.0, render_step4_categories),
        (8.0, render_step5_dashboard_reminders),
        (5.5, render_outro),
    ]

    total_frames = sum(int(sec * FPS) for sec, _ in scenes)
    transition_frames = 12  # crisp 0.4s cross-dissolve between scenes

    writer = cv2.VideoWriter(
        OUT_VIDEO,
        cv2.VideoWriter_fourcc(*"mp4v"),
        FPS,
        (WIDTH, HEIGHT),
    )
    if not writer.isOpened():
        raise RuntimeError(f"Could not open VideoWriter for {OUT_VIDEO}")

    written = 0
    prev_end_bgr = None

    for s_idx, (sec, fn) in enumerate(scenes):
        n_frames = int(sec * FPS)
        for f in range(n_frames):
            local_p = f / max(1, n_frames - 1)
            global_p = written / max(1, total_frames - 1)
            pil_img = fn(local_p, global_p)
            bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

            # Smooth cross-dissolve from previous scene
            if prev_end_bgr is not None and f < transition_frames:
                alpha = ease_in_out(f / float(transition_frames))
                bgr = cv2.addWeighted(prev_end_bgr, 1.0 - alpha, bgr, alpha, 0)

            writer.write(bgr)
            written += 1

        prev_end_bgr = bgr

    writer.release()
    size_mb = os.path.getsize(OUT_VIDEO) / (1024 * 1024)
    print(f"Generated {OUT_VIDEO} ({written} frames, {written/FPS:.1f}s, {size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
