"""Icons for the shell. The design and geometry belong to build/make-icons.py (visual); this
script runs it, copies the runtime images the app loads into assets/, and adds the small red
taskbar overlay dot. Run: python3 scripts/make-icons.py  (needs Pillow)."""
import runpy
import shutil
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
BUILD, ASSETS = ROOT / "build", ROOT / "assets"
RED, OUTLINE = "#ff4d5e", "#0a0d1a"

runpy.run_path(str(BUILD / "make-icons.py"), run_name="__main__")
ASSETS.mkdir(exist_ok=True)
for name in ("icon.png", "tray.png", "tray@2x.png", "tray-unread.png", "tray-unread@2x.png"):
    shutil.copyfile(BUILD / name, ASSETS / name)


def dot(size):
    ss = 8
    s = size * ss
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([ss, ss, s - ss, s - ss], fill=OUTLINE)
    d.ellipse([3 * ss, 3 * ss, s - 3 * ss, s - 3 * ss], fill=RED)
    return im.resize((size, size), Image.LANCZOS)


dot(16).save(ASSETS / "overlay-dot.png")
dot(32).save(ASSETS / "overlay-dot@2x.png")
print("assets:", sorted(p.name for p in ASSETS.iterdir()))
