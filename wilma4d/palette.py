"""Section colours (Cinema 4D inspired). Change here, then re-run tools/make_icons.py."""

HEX = {
    "cloner": "#2FB86B",     # MoGraph green
    "effector": "#A862E8",   # purple
    "field": "#F2A33A",      # orange
    "deformer": "#3C8DEB",   # blue
    "generator": "#1FB5AD",  # teal
    "camera": "#E5575B",     # red
}


def rgb(key):
    h = HEX[key].lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
