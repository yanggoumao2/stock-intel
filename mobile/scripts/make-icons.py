"""Android launcher/splash and web (PWA, favicon) icons, all from the desktop icon design.

The drawing and its geometry belong to desktop/build/make-icons.py (source: shell-ui/icon.svg,
same as desktop/build/icon.svg and BrandMark in web/src/components/ui.tsx). This script reuses its
app_icon() renderer, so a change there flows here on the next run.
Run from anywhere: python3 mobile/scripts/make-icons.py  (needs Pillow only)."""
import re
import runpy
from pathlib import Path
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
ICONS = runpy.run_path(str(REPO / "desktop" / "build" / "make-icons.py"), run_name="icons")
app_icon, BG = ICONS["app_icon"], ICONS["BG"]
SVG_SRC = REPO / "shell-ui" / "icon.svg"
RES = REPO / "mobile" / "android" / "app" / "src" / "main" / "res"
WEB = REPO / "web" / "public" / "icons"
SPLASH_BG = "#07090C"  # values/styles.xml shellBackground, the window colour behind the splash
SS = 8

# The cut-corner plate's two square corners sit at (1,1) and (63,63) of the 64 viewBox, i.e.
# 31*sqrt(2) = 43.84 units from the centre. Fitting the whole design inside a circle of radius r
# therefore needs a rendered size of at most r * 64 / 43.84 (stroke adds ~1 unit; leave slack).
CORNER = 31 * 2 ** 0.5 + 1


def fit_in_circle(radius):
    return radius * 64 / CORNER


def disc(size, color):
    s = size * SS
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, s - 1, s - 1), fill=color)
    return im.resize((size, size), Image.LANCZOS)


def centered(canvas, glyph_size):
    g = app_icon(glyph_size)
    canvas.alpha_composite(g, ((canvas.width - glyph_size) // 2, (canvas.height - glyph_size) // 2))
    return canvas


def android():
    # dp base: legacy 48, adaptive layer 108
    for dens, k in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
        d = RES / f"mipmap-{dens}"
        n, fg = round(48 * k), round(108 * k)
        app_icon(n).save(d / "ic_launcher.png")
        # round legacy: dark disc, whole plate inside it
        centered(disc(n, BG), round(fit_in_circle(n / 2) * 0.96)).save(d / "ic_launcher_round.png")
        # adaptive foreground: the whole plate inside the 66dp safe circle (radius 33dp of 108dp);
        # the plate fill equals the background colour, so masks only ever cut plain background
        canvas = Image.new("RGBA", (fg, fg), (0, 0, 0, 0))
        centered(canvas, round(fit_in_circle(33 * k) * 0.97)).save(d / "ic_launcher_foreground.png")
    (RES / "values" / "ic_launcher_background.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
        f'    <color name="ic_launcher_background">{BG.upper()}</color>\n</resources>\n', encoding="utf-8")
    # splash: same window colour as before, the full plate at a quarter of the short side
    for p in sorted(RES.glob("drawable*/splash.png")):
        w, h = Image.open(p).size
        canvas = Image.new("RGBA", (w, h), SPLASH_BG)
        centered(canvas, round(min(w, h) * 0.25)).save(p)


def svg_body():
    text = SVG_SRC.read_text(encoding="utf-8")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    inner = text[text.index(">", text.index("<svg")) + 1: text.rindex("</svg>")]
    return "\n".join("  " + ln.strip() for ln in inner.strip().splitlines() if ln.strip())


def web():
    body = svg_body()
    (WEB / "icon.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">\n{body}\n</svg>\n', encoding="utf-8")
    # maskable: full-bleed background, whole plate inside the 80% safe circle (radius 0.4)
    scale = fit_in_circle(0.4 * 64) * 0.97 / 64
    inner = "\n".join("  " + ln for ln in body.splitlines())
    (WEB / "maskable.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">\n'
        f'  <rect width="64" height="64" fill="{BG}"/>\n'
        f'  <g transform="translate(32 32) scale({scale:.4f}) translate(-32 -32)">\n{inner}\n  </g>\n</svg>\n',
        encoding="utf-8")
    app_icon(32).save(WEB / "favicon-32.png")
    app_icon(192).save(WEB / "icon-192.png")
    app_icon(512).save(WEB / "icon-512.png")
    m = Image.new("RGBA", (512, 512), BG)
    centered(m, round(512 * scale)).convert("RGB").save(WEB / "maskable-512.png")
    # iOS fills transparency with black and rounds the corners itself: opaque, plate with margin
    a = Image.new("RGBA", (180, 180), BG)
    centered(a, 148).convert("RGB").save(WEB / "apple-touch-icon.png")


if __name__ == "__main__":
    android()
    web()
    print("ok")
