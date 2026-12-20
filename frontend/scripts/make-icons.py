"""Draws the app icons (FE-04) from the favicon's design: a white cross on the app's blue.

    python frontend/scripts/make-icons.py

The PNGs it writes to public/icons are committed, so a build does not need Pillow; run this only to change the design.
"""

from pathlib import Path

from PIL import Image, ImageDraw

BLUE = (43, 108, 176, 255)  # the theme's primaryBg: white on it passes WCAG AA
WHITE = (255, 255, 255, 255)
OUT = Path(__file__).resolve().parent.parent / "public" / "icons"
SUPERSAMPLE = 4  # draw large, shrink: smooth edges without a drawing library


def draw(size: int, cross: float, ring: bool) -> Image.Image:
    """`cross` is the cross's arm length as a share of the icon; a maskable icon keeps it inside the central 80 %."""
    big = size * SUPERSAMPLE
    image = Image.new("RGBA", (big, big), BLUE)
    pen = ImageDraw.Draw(image)
    middle = big / 2
    half = big * cross / 2
    thick = big * cross / 6
    if ring:
        radius = big * 0.40
        pen.ellipse((middle - radius, middle - radius, middle + radius, middle + radius), outline=WHITE, width=round(big * 0.03))
    pen.rectangle((middle - thick / 2, middle - half, middle + thick / 2, middle + half), fill=WHITE)
    pen.rectangle((middle - half, middle - thick / 2, middle + half, middle + thick / 2), fill=WHITE)
    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    draw(192, 0.46, ring=True).save(OUT / "icon-192.png", optimize=True)
    draw(512, 0.46, ring=True).save(OUT / "icon-512.png", optimize=True)
    # Maskable: the phone crops it to a circle or a squircle, so nothing but the background may reach the edge.
    draw(512, 0.36, ring=False).save(OUT / "icon-maskable-512.png", optimize=True)


if __name__ == "__main__":
    main()
