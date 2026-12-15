"""Regenerate favicon.ico (16, 32 and 48 px) from the design of static/favicon.svg, for browsers and crawlers that
ask for /favicon.ico rather than reading the page's SVG icon.

    pip install pillow
    python scripts/make_favicon.py                         # uses Georgia Bold from C:/Windows/Fonts
    python scripts/make_favicon.py --font path/to/serif-bold.ttf   # on other systems

Pillow cannot render SVG, so this redraws the SVG's design (site.py FAVICON_SVG): a navy #0d1b2a rounded square
(corner radius 12 of 64) with "TS" in gold #e2c84b, bold serif. It is drawn at 256 px and scaled down.
Pillow is not in requirements.txt: the site build and CI don't need it.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
NAVY, GOLD = "#0d1b2a", "#e2c84b"
BIG = 256                       # drawing size; the SVG's viewBox is 64, so 1 unit = 4 px
SIZES = [(16, 16), (32, 32), (48, 48)]


def draw(font_path: str) -> Image.Image:
    img = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, BIG - 1, BIG - 1), radius=12 * 4, fill=NAVY)
    font = ImageFont.truetype(font_path, 30 * 4)          # font-size 30 in the SVG
    # The SVG anchors the text's baseline at y = 43 and centres it at x = 32.
    d.text((32 * 4, 43 * 4), "TS", font=font, fill=GOLD, anchor="ms")
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", default="C:/Windows/Fonts/georgiab.ttf")
    a = ap.parse_args()
    out = ROOT / "favicon.ico"
    draw(a.font).save(out, sizes=SIZES)
    print("Wrote", out)


if __name__ == "__main__":
    main()
