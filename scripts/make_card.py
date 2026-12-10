"""Regenerate a 1200x630 share card (og:image). With no options it rebuilds the retention playbook's card.

    pip install pillow
    python scripts/make_card.py                       # retention playbook: static/retention-card.png
    python scripts/make_card.py --card home           # home page: static/home-card.png (headshot + name + role)
    python scripts/make_card.py --card portfolio      # /portfolio: static/portfolio-card.png
    python scripts/make_card.py --font path/to/serif.ttf --sans path/to/sans.ttf   # on other systems

Navy #0d1b2a background, white serif title, gold #e2c84b byline (the site's colours).
Pillow is not in requirements.txt: the site build and CI don't need it.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
W, H = 1200, 630
NAVY, WHITE, GOLD, MUTED = "#0d1b2a", "#ffffff", "#e2c84b", "#c9d1d9"
BYLINE = "Timothy D. Spivey"

CARDS = {
    # title lines (white serif), byline (gold), out file
    "retention": {"title": ["Who leaves, who to save,", "and what it costs"], "byline": BYLINE,
                  "out": "static/retention-card.png"},
    "portfolio": {"title": ["Data portfolio:", "public data, honest tests"], "byline": BYLINE,
                  "out": "static/portfolio-card.png"},
    "home": {"title": [BYLINE], "byline": None, "out": "static/home-card.png", "photo": "headshot.jpg",
             "lines": ["PhD candidate in Business Administration", "(Business Analytics)",
                       "University of South Alabama"]},
}


def text_card(img, d, spec, serif):
    title_font = ImageFont.truetype(serif, 72)
    name_font = ImageFont.truetype(serif, 36)
    x, y = 90, 150
    for line in spec["title"]:
        d.text((x, y), line, font=title_font, fill=WHITE)
        y += 96
    d.rectangle([x, y + 34, x + 90, y + 37], fill=GOLD)
    d.text((x, y + 70), spec["byline"], font=name_font, fill=GOLD)


def photo_card(img, d, spec, serif, sans):
    size = 360
    photo = ImageOps.fit(Image.open(ROOT / spec["photo"]).convert("RGB"), (size, size), centering=(0.5, 0.35))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    px, py = 90, (H - size) // 2
    d.ellipse([px - 6, py - 6, px + size + 5, py + size + 5], fill=GOLD)
    img.paste(photo, (px, py), mask)
    x = px + size + 70
    name_font = ImageFont.truetype(serif, 64)
    line_font = ImageFont.truetype(sans, 30)
    y = 200
    d.text((x, y), spec["title"][0], font=name_font, fill=WHITE)
    y += 100
    d.rectangle([x, y, x + 90, y + 3], fill=GOLD)
    y += 34
    for i, line in enumerate(spec["lines"]):
        d.text((x, y), line, font=line_font, fill=GOLD if i == len(spec["lines"]) - 1 else MUTED)
        y += 44


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", choices=sorted(CARDS), default="retention")
    ap.add_argument("--font", default="C:/Windows/Fonts/georgia.ttf")
    ap.add_argument("--sans", default="C:/Windows/Fonts/segoeui.ttf")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    spec = CARDS[a.card]
    out = a.out or str(ROOT / spec["out"])

    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    if spec.get("photo"):
        photo_card(img, d, spec, a.font, a.sans)
    else:
        text_card(img, d, spec, a.font)
    img.save(out, optimize=True)
    print(f"Wrote {out} ({W}x{H})")


if __name__ == "__main__":
    main()
