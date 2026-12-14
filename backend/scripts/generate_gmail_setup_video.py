"""
CardWise — 30-Second Gmail Auto-Forward & Calendar Setup Video Generator.

Renders a browser-playable H.264 (avc1) 1080p MP4 (30 fps, 30.0s) specifically walking
non-technical users through:
  1. Copying their CardWise email & adding it in Gmail Forwarding
  2. Downloading & importing the ready-made Gmail filter (.xml) — zero code typing
  3. 1-click subscribing to the private Calendar Reminder Feed (.ics)

Uses 100% fictional demo data (`u-demo1234abcd@import.cardwise.ae`, `UAE Demo Bank *1234`).

Outputs:
  - frontend/public/tutorials/gmail-autoforward-setup.mp4  (served directly inside CardWise UI)
  - docs/CardWise_Gmail_Calendar_Setup_30s.mp4             (downloadable copy)
"""

import os
import shutil
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1920, 1080
OUT_W, OUT_H = 1280, 720
FPS = 24

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PUBLIC_WEBM = os.path.join(PROJECT_ROOT, "frontend", "public", "tutorials", "gmail-autoforward-setup.webm")
LEGACY_BIG_MP4 = os.path.join(PROJECT_ROOT, "frontend", "public", "tutorials", "gmail-autoforward-setup.mp4")
DOCS_OUT = os.path.join(PROJECT_ROOT, "docs", "CardWise_Gmail_Calendar_Setup_30s.mp4")

FONT_DIR = r"C:\Windows\Fonts"

# CardWise dark palette (RGB)
BG_MAIN = (11, 15, 25)
CARD_BG = (15, 23, 42)
CARD_DARK = (2, 6, 23)
BORDER = (30, 41, 59)
BORDER_LIGHT = (51, 65, 85)
TEXT_WHITE = (248, 250, 252)
TEXT_MUTED = (148, 163, 184)
TEXT_DIM = (100, 116, 139)

BLUE = (37, 99, 235)
BLUE_LIGHT = (96, 165, 250)
EMERALD = (16, 185, 129)
EMERALD_LIGHT = (52, 211, 153)
AMBER = (245, 158, 11)
AMBER_LIGHT = (252, 211, 77)
PURPLE_LIGHT = (216, 180, 254)
RED_GMAIL = (234, 67, 53)


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = os.path.join(FONT_DIR, name)
    if os.path.isfile(path):
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


FONTS = {
    "hero": load_font("segoeuib.ttf", 70),
    "h1": load_font("segoeuib.ttf", 54),
    "h2": load_font("segoeuib.ttf", 36),
    "h3": load_font("segoeuib.ttf", 28),
    "body": load_font("segoeui.ttf", 26),
    "body_b": load_font("segoeuib.ttf", 26),
    "sm": load_font("segoeui.ttf", 22),
    "sm_b": load_font("segoeuib.ttf", 22),
    "xs": load_font("segoeui.ttf", 18),
    "xs_b": load_font("segoeuib.ttf", 18),
    "mono": load_font("consola.ttf", 22),
    "mono_b": load_font("consolab.ttf", 22),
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
    arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    arr[:, :] = BG_MAIN
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    d1 = np.sqrt(((xx - 420) / 760.0) ** 2 + ((yy - 180) / 480.0) ** 2)
    g1 = np.clip(1.0 - d1, 0.0, 1.0) ** 2.2
    d2 = np.sqrt(((xx - 1560) / 720.0) ** 2 + ((yy - 880) / 480.0) ** 2)
    g2 = np.clip(1.0 - d2, 0.0, 1.0) ** 2.4

    arr[:, :, 0] = np.clip(arr[:, :, 0] + g1 * 16 + g2 * 10, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip(arr[:, :, 1] + g1 * 36 + g2 * 40, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip(arr[:, :, 2] + g1 * 76 + g2 * 52, 0, 255).astype(np.uint8)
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


def draw_check_icon(draw, cx, cy, size=15, color=EMERALD_LIGHT, width=3):
    p1 = (cx - size * 0.45, cy + size * 0.02)
    p2 = (cx - size * 0.10, cy + size * 0.38)
    p3 = (cx + size * 0.50, cy - size * 0.35)
    draw.line([p1, p2, p3], fill=color, width=width, joint="curve")


def draw_logo(draw, x, y, size=46):
    draw_rounded_rect(draw, (x, y, x + size, y + size), radius=12, fill=BLUE, outline=BLUE_LIGHT, width=2)
    pad = size // 4
    draw_rounded_rect(
        draw,
        (x + pad, y + pad + 3, x + size - pad, y + size - pad - 3),
        radius=4,
        fill=None,
        outline=TEXT_WHITE,
        width=3,
    )
    draw.line((x + pad + 2, y + size // 2 - 1, x + size - pad - 2, y + size // 2 - 1), fill=TEXT_WHITE, width=3)


def draw_chrome(draw, step_label: str, gp: float):
    draw_logo(draw, 84, 48, size=44)
    draw.text((144, 52), "CardWise", font=FONTS["h3"], fill=TEXT_WHITE)
    draw.text((284, 59), "30-Second Auto-Forward & Calendar Setup", font=FONTS["xs"], fill=TEXT_DIM)

    bbox = draw.textbbox((0, 0), step_label, font=FONTS["xs_b"])
    tw = bbox[2] - bbox[0]
    draw_pill(
        draw,
        WIDTH - 84 - tw - 36,
        52,
        step_label,
        FONTS["xs_b"],
        bg=(17, 29, 54),
        fg=BLUE_LIGHT,
        border=BLUE,
    )

    bar_y = HEIGHT - 28
    draw_rounded_rect(draw, (84, bar_y, WIDTH - 84, bar_y + 6), radius=3, fill=BORDER)
    fw = int((WIDTH - 168) * max(0.0, min(1.0, gp)))
    if fw > 6:
        draw_rounded_rect(draw, (84, bar_y, 84 + fw, bar_y + 6), radius=3, fill=EMERALD_LIGHT)


def draw_left_column(draw, badge: str, title_lines, bullets, p: float, accent=BLUE_LIGHT):
    e = ease_out_cubic(min(1.0, p * 2.5))
    y_off = int((1.0 - e) * 28)
    x0 = 88

    draw_pill(
        draw,
        x0,
        190 + y_off,
        badge,
        FONTS["xs_b"],
        bg=mix(BG_MAIN, accent, 0.16),
        fg=accent,
        border=mix(BG_MAIN, accent, 0.48),
    )

    ty = 254 + y_off
    for line in title_lines:
        draw.text((x0, ty), line, font=FONTS["h1"], fill=TEXT_WHITE)
        ty += 66

    by = ty + 34
    for idx, b in enumerate(bullets):
        bp = ease_out_cubic((p - 0.12 - idx * 0.12) * 3.0)
        if bp <= 0.01:
            continue
        bx = x0 + int((1.0 - bp) * 20)
        draw.ellipse((bx, by + 10, bx + 12, by + 22), fill=mix(BG_MAIN, accent, bp))
        draw.text((bx + 26, by), b, font=FONTS["body"], fill=mix(BG_MAIN, TEXT_MUTED, bp))
        by += 58


# =============================================================================
# SCENES (Total = 30.0s)
# =============================================================================

def scene_intro(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)
    cx = WIDTH // 2
    e = ease_out_cubic(min(1.0, p * 2.4))
    ys = int((1.0 - e) * 32)

    draw_pill(
        draw,
        cx - 180,
        195 + ys,
        "30-SECOND SETUP GUIDE",
        FONTS["sm_b"],
        bg=(17, 29, 54),
        fg=BLUE_LIGHT,
        border=BLUE,
        px=24,
        py=10,
    )

    t1 = "Auto-Import Statements &"
    t2 = "Sync Calendar Reminders"
    b1 = draw.textbbox((0, 0), t1, font=FONTS["hero"])
    b2 = draw.textbbox((0, 0), t2, font=FONTS["hero"])
    draw.text((cx - (b1[2] - b1[0]) // 2, 275 + ys), t1, font=FONTS["hero"], fill=TEXT_WHITE)
    draw.text((cx - (b2[2] - b2[0]) // 2, 360 + ys), t2, font=FONTS["hero"], fill=BLUE_LIGHT)

    sub = "No inbox passwords needed  •  No coding or typing filter rules  •  Done once"
    sb = draw.textbbox((0, 0), sub, font=FONTS["body"])
    draw.text((cx - (sb[2] - sb[0]) // 2, 468 + ys), sub, font=FONTS["body"], fill=TEXT_MUTED)

    # 3 Clean Milestone Cards
    steps = [
        ("STEP 1", "Add CardWise in Gmail", "1-click copy & open Gmail", BLUE_LIGHT),
        ("STEP 2", "Import Ready-Made Rule", "Upload our 1-click .xml file", EMERALD_LIGHT),
        ("STEP 3", "Sync Calendar Feed", "1-click Google Calendar link", AMBER_LIGHT),
    ]
    cw, gap = 460, 34
    sx0 = cx - (cw * 3 + gap * 2) // 2
    for idx, (st, hd, desc, col) in enumerate(steps):
        sp = ease_out_cubic((p - 0.18 - idx * 0.12) * 2.8)
        if sp <= 0.01:
            continue
        x0 = sx0 + idx * (cw + gap)
        y0 = 585 + int((1.0 - sp) * 24)
        draw_rounded_rect(draw, (x0, y0, x0 + cw, y0 + 210), radius=24, fill=CARD_BG, outline=BORDER_LIGHT, width=2)
        draw_pill(draw, x0 + 28, y0 + 28, st, FONTS["xs_b"], bg=mix(CARD_BG, col, 0.16), fg=col, px=14, py=6)
        draw.text((x0 + 28, y0 + 88), hd, font=FONTS["h3"], fill=TEXT_WHITE)
        draw.text((x0 + 28, y0 + 136), desc, font=FONTS["sm"], fill=TEXT_MUTED)

    draw_chrome(draw, "30s SETUP GUIDE", gp)
    return img


def scene_step1_gmail_forwarding(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_column(
        draw,
        "STEP 1 OF 3",
        ["Add Your CardWise", "Email in Gmail"],
        [
            "Click 'Copy Email & Open Gmail Forwarding'",
            "In Gmail, click 'Add a forwarding address'",
            "Press Ctrl+V to paste your CardWise address",
            "Click Next -> Proceed -> Confirm once",
        ],
        p,
        accent=BLUE_LIGHT,
    )

    # Right Mockup: CardWise Button -> Gmail Forwarding Screen
    rx, ry = 945, 175
    draw_rounded_rect(draw, (rx, ry, rx + 885, ry + 755), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)

    # Top strip: CardWise action button
    draw_rounded_rect(draw, (rx + 28, ry + 28, rx + 857, ry + 132), radius=18, fill=CARD_DARK, outline=BLUE, width=2)
    draw.text((rx + 52, ry + 44), "YOUR CARDWISE EMAIL (DEMO)", font=FONTS["xs_b"], fill=TEXT_DIM)
    draw.text((rx + 52, ry + 74), "u-demo1234abcd@import.cardwise.ae", font=FONTS["mono_b"], fill=BLUE_LIGHT)
    draw_pill(draw, rx + 560, ry + 52, "Copy & Open Gmail  ->", FONTS["xs_b"], bg=BLUE, fg=TEXT_WHITE, px=20, py=12)

    # Gmail Forwarding window mockup
    gy = ry + 168
    draw_rounded_rect(draw, (rx + 28, gy, rx + 857, gy + 555), radius=20, fill=(20, 24, 34), outline=BORDER_LIGHT, width=2)
    # Gmail header bar
    draw_rounded_rect(draw, (rx + 28, gy, rx + 857, gy + 64), radius=20, fill=(28, 34, 48))
    draw.ellipse((rx + 52, gy + 22, rx + 72, gy + 42), fill=RED_GMAIL)
    draw.text((rx + 86, gy + 18), "Gmail Settings  •  Forwarding and POP/IMAP", font=FONTS["sm_b"], fill=TEXT_WHITE)

    # Add a forwarding address button
    draw.text((rx + 56, gy + 92), "Forwarding:", font=FONTS["sm_b"], fill=TEXT_MUTED)
    draw_pill(draw, rx + 215, gy + 84, "Add a forwarding address", FONTS["xs_b"], bg=BORDER, fg=TEXT_WHITE, border=BORDER_LIGHT, px=18, py=10)

    # Popup dialog showing pasted email
    dlg_p = ease_out_cubic((p - 0.18) * 2.8)
    if dlg_p > 0.01:
        dx, dy = rx + 96, gy + 165 + int((1.0 - dlg_p) * 22)
        draw_rounded_rect(draw, (dx, dy, dx + 690, dy + 255), radius=18, fill=CARD_DARK, outline=BLUE_LIGHT, width=2)
        draw.text((dx + 32, dy + 26), "Add a forwarding address", font=FONTS["body_b"], fill=TEXT_WHITE)
        draw.text((dx + 32, dy + 68), "Please enter a new forwarding email address:", font=FONTS["xs"], fill=TEXT_MUTED)

        # Input field typing pasted address
        addr = "u-demo1234abcd@import.cardwise.ae"
        typed = addr[: int(len(addr) * ease_out_cubic((p - 0.28) * 3.0))]
        draw_rounded_rect(draw, (dx + 32, dy + 106, dx + 658, dy + 158), radius=10, fill=CARD_BG, outline=BLUE_LIGHT, width=2)
        draw.text((dx + 48, dy + 120), typed, font=FONTS["mono"], fill=TEXT_WHITE)

        confirmed = p > 0.70
        draw_pill(
            draw,
            dx + 495,
            dy + 182,
            "Confirmed" if confirmed else "Next  ->",
            FONTS["sm_b"],
            bg=EMERALD if confirmed else BLUE,
            fg=TEXT_WHITE,
            px=24,
            py=10,
        )
        if confirmed:
            draw_check_icon(draw, dx + 652, dy + 205, size=16, color=EMERALD_LIGHT, width=3)

    # Bottom confirmed toast
    if p > 0.72:
        draw_rounded_rect(draw, (rx + 56, gy + 455, rx + 829, gy + 522), radius=14, fill=(6, 46, 38), outline=EMERALD, width=2)
        draw_check_icon(draw, rx + 86, gy + 489, size=16, color=EMERALD_LIGHT, width=3)
        draw.text((rx + 114, gy + 474), "Step 1 done! Gmail can now forward bank statements to CardWise.", font=FONTS["sm_b"], fill=EMERALD_LIGHT)

    draw_chrome(draw, "STEP 1 / 3  •  GMAIL FORWARDING", gp)
    return img


def scene_step2_import_xml_filter(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_column(
        draw,
        "STEP 2 OF 3",
        ["Import Our", "Ready-Made Rule"],
        [
            "Click 'Download Ready-Made Gmail Rule'",
            "Click 'Open Gmail Filters' -> 'Import filters'",
            "Choose 'cardwise-gmail-auto-forward.xml'",
            "Click 'Create filters' — all 11 UAE banks ready!",
        ],
        p,
        accent=EMERALD_LIGHT,
    )

    rx, ry = 945, 175
    draw_rounded_rect(draw, (rx, ry, rx + 885, ry + 755), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)

    # Top strip: Download .xml button
    draw_rounded_rect(draw, (rx + 28, ry + 28, rx + 857, ry + 132), radius=18, fill=CARD_DARK, outline=EMERALD, width=2)
    draw_pill(draw, rx + 50, ry + 54, "XML", FONTS["xs_b"], bg=(6, 78, 59), fg=EMERALD_LIGHT, px=14, py=7)
    draw.text((rx + 136, ry + 44), "cardwise-gmail-auto-forward.xml", font=FONTS["mono_b"], fill=TEXT_WHITE)
    draw.text((rx + 136, ry + 78), "Pre-built with 11 UAE banks + your CardWise email", font=FONTS["xs"], fill=TEXT_MUTED)
    draw_pill(draw, rx + 628, ry + 52, "Downloaded", FONTS["xs_b"], bg=EMERALD, fg=TEXT_WHITE, px=20, py=10)

    # Gmail Filters Screen Mockup
    gy = ry + 168
    draw_rounded_rect(draw, (rx + 28, gy, rx + 857, gy + 555), radius=20, fill=(20, 24, 34), outline=BORDER_LIGHT, width=2)
    draw_rounded_rect(draw, (rx + 28, gy, rx + 857, gy + 64), radius=20, fill=(28, 34, 48))
    draw.ellipse((rx + 52, gy + 22, rx + 72, gy + 42), fill=RED_GMAIL)
    draw.text((rx + 86, gy + 18), "Gmail Settings  •  Filters and Blocked Addresses", font=FONTS["sm_b"], fill=TEXT_WHITE)

    # Action bar inside Gmail Filters
    draw_pill(draw, rx + 56, gy + 88, "Import filters", FONTS["sm_b"], bg=BLUE, fg=TEXT_WHITE, px=22, py=10)
    draw.text((rx + 258, gy + 98), "<- Click here & select the downloaded .xml file", font=FONTS["xs_b"], fill=AMBER_LIGHT)

    # Imported Rule Preview Card
    rp = ease_out_cubic((p - 0.25) * 2.8)
    if rp > 0.01:
        fy = gy + 170 + int((1.0 - rp) * 24)
        created = p > 0.68
        draw_rounded_rect(
            draw,
            (rx + 56, fy, rx + 829, fy + 245),
            radius=16,
            fill=CARD_DARK,
            outline=EMERALD if created else BLUE_LIGHT,
            width=2,
        )
        draw.text((rx + 84, fy + 24), "IMPORTED FILTER READY TO ACTIVATE", font=FONTS["xs_b"], fill=EMERALD_LIGHT if created else BLUE_LIGHT)
        draw.text((rx + 84, fy + 64), "Matches:  All 11 UAE Bank Statement PDFs (ADCB, HSBC, FAB, ENBD...)", font=FONTS["sm"], fill=TEXT_WHITE)
        draw.text((rx + 84, fy + 106), "Action:   Forward automatically to u-demo1234abcd@import.cardwise.ae", font=FONTS["sm"], fill=BLUE_LIGHT)

        draw_pill(
            draw,
            rx + 84,
            fy + 164,
            "Auto-Forward Rule Active" if created else "Create filters",
            FONTS["sm_b"],
            bg=EMERALD if created else BLUE,
            fg=TEXT_WHITE,
            px=24,
            py=11,
        )
        if created:
            draw_check_icon(draw, rx + 412, fy + 188, size=17, color=EMERALD_LIGHT, width=3)

    if p > 0.72:
        draw_rounded_rect(draw, (rx + 56, gy + 455, rx + 829, gy + 522), radius=14, fill=(6, 46, 38), outline=EMERALD, width=2)
        draw_check_icon(draw, rx + 86, gy + 489, size=16, color=EMERALD_LIGHT, width=3)
        draw.text((rx + 114, gy + 474), "Zero typing! Future monthly bank PDFs auto-forward to CardWise.", font=FONTS["sm_b"], fill=EMERALD_LIGHT)

    draw_chrome(draw, "STEP 2 / 3  •  IMPORT GMAIL RULE", gp)
    return img


def scene_step3_calendar_sync(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)

    draw_left_column(
        draw,
        "STEP 3 OF 3",
        ["1-Click Calendar", "Due Reminders"],
        [
            "Click 'Copy Link & Open Google Calendar'",
            "Press Ctrl+V in 'URL of calendar' & click Add",
            "Works on Google, Apple & Outlook Calendar",
            "Auto-updates when due dates or lead days change",
        ],
        p,
        accent=AMBER_LIGHT,
    )

    rx, ry = 945, 175
    draw_rounded_rect(draw, (rx, ry, rx + 885, ry + 755), radius=28, fill=CARD_BG, outline=BORDER_LIGHT, width=2)

    # Top strip: CardWise 1-click Calendar button
    draw_rounded_rect(draw, (rx + 28, ry + 28, rx + 857, ry + 132), radius=18, fill=CARD_DARK, outline=EMERALD, width=2)
    draw.text((rx + 52, ry + 44), "PRIVATE CALENDAR FEED (.ICS)", font=FONTS["xs_b"], fill=TEXT_DIM)
    draw.text((rx + 52, ry + 74), "https://app.cardwise.ae/api/calendar/demo-1234.ics", font=FONTS["mono_sm"], fill=EMERALD_LIGHT)
    draw_pill(draw, rx + 558, ry + 52, "Copy & Open Calendar ->", FONTS["xs_b"], bg=EMERALD, fg=TEXT_WHITE, px=18, py=12)

    # Google Calendar From URL mockup
    gy = ry + 168
    draw_rounded_rect(draw, (rx + 28, gy, rx + 857, gy + 555), radius=20, fill=(20, 24, 34), outline=BORDER_LIGHT, width=2)
    draw_rounded_rect(draw, (rx + 28, gy, rx + 857, gy + 64), radius=20, fill=(28, 34, 48))
    draw_rounded_rect(draw, (rx + 50, gy + 18, rx + 78, gy + 46), radius=6, fill=BLUE)
    draw.text((rx + 92, gy + 18), "Google Calendar  •  Add calendar from URL", font=FONTS["sm_b"], fill=TEXT_WHITE)

    draw.text((rx + 56, gy + 94), "URL of calendar", font=FONTS["sm_b"], fill=TEXT_MUTED)
    cal_url = "https://app.cardwise.ae/api/calendar/demo-1234.ics"
    typed = cal_url[: int(len(cal_url) * ease_out_cubic((p - 0.14) * 3.2))]
    draw_rounded_rect(draw, (rx + 56, gy + 130, rx + 829, gy + 186), radius=12, fill=CARD_DARK, outline=BLUE_LIGHT, width=2)
    draw.text((rx + 74, gy + 146), typed, font=FONTS["mono_sm"], fill=TEXT_WHITE)

    added = p > 0.56
    draw_pill(
        draw,
        rx + 56,
        gy + 210,
        "Calendar Added" if added else "Add calendar",
        FONTS["sm_b"],
        bg=EMERALD if added else BLUE,
        fg=TEXT_WHITE,
        px=24,
        py=11,
    )
    if added:
        draw_check_icon(draw, rx + 280, gy + 234, size=16, color=EMERALD_LIGHT, width=3)

    # Sample Calendar Reminder Event Preview
    if p > 0.45:
        ep = ease_out_cubic((p - 0.45) * 3.0)
        ey = gy + 292 + int((1.0 - ep) * 20)
        draw_rounded_rect(draw, (rx + 56, ey, rx + 829, ey + 218), radius=16, fill=CARD_DARK, outline=AMBER, width=2)
        draw_pill(draw, rx + 82, ey + 24, "AUTOMATIC REMINDER EVENT", FONTS["xs_b"], bg=(74, 48, 12), fg=AMBER_LIGHT, px=14, py=6)
        draw.text((rx + 82, ey + 74), "UAE Demo Bank Payment - AED 2,450.00", font=FONTS["h3"], fill=TEXT_WHITE)
        draw.text((rx + 82, ey + 122), "Alert fires 7 days before due date (or your custom 1–30 day setting)", font=FONTS["sm"], fill=TEXT_MUTED)
        draw.text((rx + 82, ey + 162), "Total Payment Due: AED 2,450.00  •  Due Date: Feb 15, 2026", font=FONTS["mono_sm"], fill=EMERALD_LIGHT)

    draw_chrome(draw, "STEP 3 / 3  •  CALENDAR SYNC", gp)
    return img


def scene_outro(p: float, gp: float) -> Image.Image:
    img = BASE_BG.copy()
    draw = ImageDraw.Draw(img)
    cx = WIDTH // 2
    e = ease_out_cubic(min(1.0, p * 2.5))

    title = "You're All Set!"
    tb = draw.textbbox((0, 0), title, font=FONTS["hero"])
    draw.text((cx - (tb[2] - tb[0]) // 2, 185), title, font=FONTS["hero"], fill=TEXT_WHITE)

    sub = "Every new bank statement now lands safely in your Pending Review Queue"
    sb = draw.textbbox((0, 0), sub, font=FONTS["h3"])
    draw.text((cx - (sb[2] - sb[0]) // 2, 285), sub, font=FONTS["h3"], fill=BLUE_LIGHT)

    # Preview of Review Queue Card
    bx0, by0 = cx - 540, 385 + int((1.0 - e) * 24)
    draw_rounded_rect(draw, (bx0, by0, bx0 + 1080, by0 + 250), radius=26, fill=CARD_BG, outline=EMERALD, width=2)
    draw.text((bx0 + 44, by0 + 34), "PENDING REVIEW QUEUE  •  1 NEW STATEMENT", font=FONTS["xs_b"], fill=AMBER_LIGHT)
    draw.text((bx0 + 44, by0 + 78), "Sample_Statement_Jan2026.pdf", font=FONTS["h2"], fill=TEXT_WHITE)
    draw.text((bx0 + 44, by0 + 136), "UAE Demo Bank (*1234)  •  25 transactions ready  •  Total Payment Due: AED 2,450.00", font=FONTS["sm"], fill=TEXT_MUTED)
    draw_pill(draw, bx0 + 44, by0 + 182, "1-Click Review & Import", FONTS["sm_b"], bg=BLUE, fg=TEXT_WHITE, px=22, py=10)
    draw_pill(draw, bx0 + 365, by0 + 182, "PDF Shredded After Approval", FONTS["sm_b"], bg=(6, 78, 59), fg=EMERALD_LIGHT, px=22, py=10)

    tip = "Prefer zero setup? Just hit Forward on any bank statement email whenever it arrives!"
    tp = draw.textbbox((0, 0), tip, font=FONTS["body"])
    draw.text((cx - (tp[2] - tp[0]) // 2, 710), tip, font=FONTS["body"], fill=TEXT_MUTED)

    draw_chrome(draw, "ALL SET  •  CARDWISE", gp)
    return img


def main():
    os.makedirs(os.path.dirname(PUBLIC_WEBM), exist_ok=True)
    os.makedirs(os.path.dirname(DOCS_OUT), exist_ok=True)
    if os.path.isfile(LEGACY_BIG_MP4):
        os.remove(LEGACY_BIG_MP4)

    # Total = 30.0 seconds exactly
    scenes = [
        (4.5, scene_intro),
        (7.5, scene_step1_gmail_forwarding),
        (8.0, scene_step2_import_xml_filter),
        (6.5, scene_step3_calendar_sync),
        (3.5, scene_outro),
    ]

    total_frames = sum(int(sec * FPS) for sec, _ in scenes)
    transition_frames = 8

    webm_writer = cv2.VideoWriter(
        PUBLIC_WEBM,
        cv2.VideoWriter_fourcc(*"VP80"),
        FPS,
        (OUT_W, OUT_H),
    )
    mp4_writer = cv2.VideoWriter(
        DOCS_OUT,
        cv2.VideoWriter_fourcc(*"mp4v"),
        FPS,
        (OUT_W, OUT_H),
    )
    if not webm_writer.isOpened() or not mp4_writer.isOpened():
        raise RuntimeError("Could not open VideoWriter for WebM / MP4")

    written = 0
    prev_bgr = None

    for sec, fn in scenes:
        n_frames = int(sec * FPS)
        for f in range(n_frames):
            local_p = f / max(1, n_frames - 1)
            global_p = written / max(1, total_frames - 1)
            pil_img = fn(local_p, global_p)
            bgr_hi = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
            bgr = cv2.resize(bgr_hi, (OUT_W, OUT_H), interpolation=cv2.INTER_AREA)

            if prev_bgr is not None and f < transition_frames:
                alpha = ease_in_out(f / float(transition_frames))
                bgr = cv2.addWeighted(prev_bgr, 1.0 - alpha, bgr, alpha, 0)

            webm_writer.write(bgr)
            mp4_writer.write(bgr)
            written += 1
        prev_bgr = bgr

    webm_writer.release()
    mp4_writer.release()
    webm_mb = os.path.getsize(PUBLIC_WEBM) / (1024 * 1024)
    mp4_mb = os.path.getsize(DOCS_OUT) / (1024 * 1024)
    print(f"Generated WebM: {PUBLIC_WEBM} ({written} frames, {written/FPS:.1f}s, {webm_mb:.2f} MB)")
    print(f"Generated MP4:  {DOCS_OUT} ({mp4_mb:.2f} MB)")


if __name__ == "__main__":
    main()
