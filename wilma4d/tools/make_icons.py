"""Generate the coloured section icons (pure Python, no dependencies).
Usage: python tools/make_icons.py   (run from the add-on folder; writes icons/*.png)"""
import math, os, struct, sys, zlib

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PKG)
import palette  # noqa: E402

S, SS = 64, 3
OUT = os.path.join(PKG, "icons")


def circ(x, y, cx, cy, r):
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def seg(x, y, ax, ay, bx, by, t):
    dx, dy = bx - ax, by - ay
    u = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return (x - ax - u * dx) ** 2 + (y - ay - u * dy) ** 2 <= t * t


def poly(x, y, pts):
    ins = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]; xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            ins = not ins
        j = i
    return ins


def hexpts(r):
    return [(0.5 + r * math.cos(math.radians(30 + 60 * k)), 0.5 + r * math.sin(math.radians(30 + 60 * k)))
            for k in range(6)]


def sym_cloner(x, y):
    return any(circ(x, y, 0.28 + 0.22 * i, 0.28 + 0.22 * j, 0.075) for i in range(3) for j in range(3))


BOLT = [(0.56, 0.14), (0.28, 0.54), (0.46, 0.54), (0.38, 0.86), (0.72, 0.42), (0.54, 0.42), (0.64, 0.14)]


def sym_effector(x, y):
    return poly(x, y, BOLT)


def sym_field(x, y):
    r = math.hypot(x - 0.5, y - 0.5)
    return abs(r - 0.33) < 0.045 or abs(r - 0.19) < 0.04 or r < 0.065


def sym_deformer(x, y):
    if not 0.17 <= x <= 0.83:
        return False
    return abs(y - (0.5 + 0.19 * math.sin((x - 0.17) / 0.66 * math.tau))) < 0.06


def sym_generator(x, y):
    o, i = hexpts(0.34), hexpts(0.24)
    ring = poly(x, y, o) and not poly(x, y, i)
    spokes = any(seg(x, y, 0.5, 0.5, 0.5 + 0.24 * math.cos(math.radians(a)), 0.5 + 0.24 * math.sin(math.radians(a)), 0.035)
                 for a in (90, 210, 330))
    return ring or spokes


def sym_camera(x, y):
    body = 0.17 <= x <= 0.63 and 0.36 <= y <= 0.68
    bump = 0.26 <= x <= 0.44 and 0.27 <= y <= 0.37
    lens = poly(x, y, [(0.63, 0.52), (0.84, 0.38), (0.84, 0.66)])
    return body or bump or lens


W = [(0.17, 0.26), (0.33, 0.70), (0.50, 0.40), (0.67, 0.70), (0.83, 0.26)]


def sym_logo(x, y):
    if any(seg(x, y, *W[k], *W[k + 1], 0.045) for k in range(4)):
        return True
    cols = [circ(x, y, 0.2 + 0.12 * k, 0.86, 0.04) for k in range(6)]
    return any(cols)


def mask(x, y):
    a, b, r = 0.03, 0.97, 0.2
    cx = min(max(x, a + r), b - r); cy = min(max(y, a + r), b - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def png(path, w, h, rgba):
    raw = b"".join(b"\x00" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    def ch(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + ch(b"IDAT", zlib.compress(raw, 9)) + ch(b"IEND", b""))


ICONS = {"cloner": sym_cloner, "effector": sym_effector, "field": sym_field, "deformer": sym_deformer,
         "generator": sym_generator, "camera": sym_camera}


def render(key):
    base = palette.rgb(key)
    buf = bytearray()
    for py in range(S):
        for px in range(S):
            n = a = 0
            rs = gs = bs = 0.0
            for sy in range(SS):
                for sx in range(SS):
                    x = (px + (sx + 0.5) / SS) / S
                    y = (py + (sy + 0.5) / SS) / S
                    n += 1
                    if not mask(x, y):
                        continue
                    a += 1
                    k = 1.12 - 0.24 * y
                    c = (1.0, 1.0, 1.0) if ICONS[key](x, y) else tuple(min(1.0, v * k) for v in base)
                    rs += c[0]; gs += c[1]; bs += c[2]
            if a:
                buf += bytes((int(rs / a * 255), int(gs / a * 255), int(bs / a * 255), int(a / n * 255)))
            else:
                buf += b"\x00\x00\x00\x00"
    return buf


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for k in ICONS:
        png(os.path.join(OUT, k + ".png"), S, S, render(k))
    print("icons written to", os.path.abspath(OUT))
