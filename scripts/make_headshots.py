"""Make the About card's headshot files from headshot.jpg: 330 px and 660 px (2x), WebP and JPEG.

    pip install pillow
    python scripts/make_headshots.py

headshot.jpg itself stays: the JSON-LD `image` and the home share card (scripts/make_card.py) use it.
Pillow is not in requirements.txt: the site build and CI don't need it.
"""
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "headshot.jpg"
OUT = ROOT / "static" / "img"
SIZES = (330, 660)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    img = Image.open(SRC).convert("RGB")
    for size in SIZES:
        # the card crops to a circle centred near the top (object-position: center top)
        sq = ImageOps.fit(img, (size, size), method=Image.LANCZOS, centering=(0.5, 0.35))
        sq.save(OUT / f"headshot-{size}.jpg", quality=82, optimize=True, progressive=True)
        sq.save(OUT / f"headshot-{size}.webp", quality=80, method=6)
    for f in sorted(OUT.glob("headshot-*")):
        print(f"{f.relative_to(ROOT)}  {f.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
