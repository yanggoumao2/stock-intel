"""生成股票情报电脑版图标：icon.ico（16/24/32/48/64/128/256）、icon.png、托盘 png。

几何照搬 visual 的定稿源图 shell-ui/icon.svg、tray.svg、tray-unread.svg（规格见 r2-visual 第一节第 6 点）。
源图改了就同步改这里的坐标；build/icon.svg 是从 shell-ui/icon.svg 复制的。
用法（只需 Pillow）：python3 desktop/build/make-icons.py
"""
import shutil
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
SRC = OUT.parent.parent / "shell-ui" / "icon.svg"
BG, EDGE, CYAN, MAGENTA, RED, RING = "#0a0d1a", "#2a3352", "#22e4f5", "#ff3dbb", "#ff4d5e", "#05060d"
SS = 8  # 超采样倍数


class Pen:
    def __init__(self, size, view):
        self.S = size * SS
        self.k = self.S / view
        self.im = Image.new("RGBA", (self.S, self.S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def p(self, pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def poly(self, pts, fill, edge, w):
        self.d.polygon(self.p(pts), fill=fill)
        q = self.p(pts + pts[:1])
        self.d.line(q, fill=edge, width=max(1, round(w * self.k)), joint="curve")

    def line(self, pts, color, w, cap=True):
        q = self.p(pts)
        lw = max(1, round(w * self.k))
        self.d.line(q, fill=color, width=lw, joint="curve")
        if cap:
            for x, y in (q[0], q[-1]):
                self.d.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=color)

    def dot(self, cx, cy, r, fill, ring=None, rw=0):
        x, y, rr = cx * self.k, cy * self.k, r * self.k
        if ring:
            o = rw * self.k / 2
            self.d.ellipse((x - rr - o, y - rr - o, x + rr + o, y + rr + o), fill=ring)
            rr -= o
        self.d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill)

    def done(self, size):
        return self.im.resize((size, size), Image.LANCZOS)


def app_icon(size):  # shell-ui/icon.svg，viewBox 64
    g = Pen(size, 64)
    g.poly([(1, 1), (51, 1), (63, 13), (63, 63), (13, 63), (1, 51)], BG, EDGE, 2)
    g.line([(1, 1), (16, 1)], CYAN, 2.5, cap=False)
    g.line([(12, 43), (24, 31), (33, 38), (49, 20)], CYAN, 4.5)
    g.dot(49, 20, 4.5, MAGENTA)
    g.line([(14, 51), (50, 51)], EDGE, 2.5)
    return g.done(size)


def tray_icon(size, unread=False):  # shell-ui/tray.svg / tray-unread.svg，viewBox 32
    g = Pen(size, 32)
    g.poly([(1, 1), (25, 1), (31, 7), (31, 31), (7, 31), (1, 25)], BG, EDGE, 1.5)
    g.line([(6, 22), (12, 15), (17, 19), (25, 10)], CYAN, 3)
    if unread:
        # 规格：16px 图直径 6px、32px 图直径 10px，1px 深色描边；源图 r=6 含描边
        r = (3 if size <= 16 else 5) * 32 / size + 0.5 * 32 / size
        g.dot(31 - r, r + 0.5, r, RED, RING, 32 / size)
    return g.done(size)


def main():
    if SRC.exists():
        shutil.copyfile(SRC, OUT / "icon.svg")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = {s: app_icon(s) for s in sizes}
    imgs[256].save(OUT / "icon.png")
    imgs[256].save(OUT / "icon.ico", sizes=[(s, s) for s in sizes], append_images=[imgs[s] for s in sizes[:-1]])
    for s in (16, 32):
        tray_icon(s).save(OUT / f"tray-{s}.png")
        tray_icon(s, True).save(OUT / f"tray-unread-{s}.png")
    # Electron 按 @2x 后缀自动选高分屏图
    tray_icon(16).save(OUT / "tray.png")
    tray_icon(32).save(OUT / "tray@2x.png")
    tray_icon(16, True).save(OUT / "tray-unread.png")
    tray_icon(32, True).save(OUT / "tray-unread@2x.png")
    print("ok", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
