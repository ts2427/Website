"""Regenerate the retention playbook's 1200x630 share card (static/retention-card.png).

    pip install pillow
    python scripts/make_card.py                       # Georgia, from C:/Windows/Fonts
    python scripts/make_card.py --font path/to/serif.ttf

Navy #0d1b2a background, the page title in white serif, the byline in gold #e2c84b.
Pillow is not in requirements.txt: the site build and CI don't need it.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1200, 630
NAVY, WHITE, GOLD = "#0d1b2a", "#ffffff", "#e2c84b"
TITLE_LINES = ["Who leaves, who to save,", "and what it costs"]
BYLINE = "Timothy D. Spivey"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", default="C:/Windows/Fonts/georgia.ttf")
    ap.add_argument("--out", default=str(ROOT / "static" / "retention-card.png"))
    a = ap.parse_args()

    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    title_font = ImageFont.truetype(a.font, 72)
    name_font = ImageFont.truetype(a.font, 36)
    x, y = 90, 150
    for line in TITLE_LINES:
        d.text((x, y), line, font=title_font, fill=WHITE)
        y += 96
    d.rectangle([x, y + 34, x + 90, y + 37], fill=GOLD)
    d.text((x, y + 70), BYLINE, font=name_font, fill=GOLD)
    img.save(a.out, optimize=True)
    print(f"Wrote {a.out} ({W}x{H})")


if __name__ == "__main__":
    main()
