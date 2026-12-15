"""Web copies of the school logos for the About card, from the official brand files in static/img/.

    pip install pillow
    python scripts/make_logo_copies.py

Brand rules (USA: "may not be altered in any way"; PSC: authorized artwork only) allow a proportional resize and
nothing else: no recolouring, cropping or effects. Each copy is a LANCZOS downscale, alpha kept, at 56 px tall (1x)
and 112 px tall (2x); never enlarged. The script checks that each copy keeps its original's aspect ratio (within
0.5%) and colours (alpha-weighted mean colour within 2 levels per channel), and stops otherwise. The mean is
weighted by alpha because downscaling turns thin strokes partly transparent: a mean over fully opaque pixels only
would then measure a different set of pixels, not a colour change.
Pillow is not in requirements.txt: the site build and CI don't need it.
"""
from pathlib import Path

from PIL import Image

IMG = Path(__file__).resolve().parents[1] / "static" / "img"
SOURCES = {"usa": "usa-logo-horizontal.png", "psc": "psc-logo-horizontal.png"}   # official files, kept as sources
HEIGHTS = (56, 112)


def mean_colour(im: Image.Image) -> tuple[float, float, float]:
    px = list(im.getdata())
    total = sum(p[3] for p in px)
    return tuple(sum(p[i] * p[3] for p in px) / total for i in range(3))


def main():
    for key, name in SOURCES.items():
        # A palette image (PSC) is expanded to RGBA first: LANCZOS needs it, and it changes no colour.
        src = Image.open(IMG / name).convert("RGBA")
        w, h = src.size
        for th in HEIGHTS:
            if th > h:
                raise SystemExit(f"{name}: {th} px would enlarge a {h} px original")
            tw = round(w * th / h)
            out = src.resize((tw, th), Image.LANCZOS)
            ratio_err = abs((tw / th) / (w / h) - 1)
            if ratio_err > 0.005:
                raise SystemExit(f"{key}-logo-{th}h.png: aspect ratio off by {ratio_err:.2%}")
            colour_err = max(abs(a - b) for a, b in zip(mean_colour(out), mean_colour(src)))
            if colour_err > 2:
                raise SystemExit(f"{key}-logo-{th}h.png: mean colour moved by {colour_err:.1f} levels")
            path = IMG / f"{key}-logo-{th}h.png"
            out.save(path, optimize=True)
            print(f"Wrote {path.name}: {tw}x{th}, aspect off by {ratio_err:.3%}, colour off by "
                  f"{colour_err:.2f} levels, {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
