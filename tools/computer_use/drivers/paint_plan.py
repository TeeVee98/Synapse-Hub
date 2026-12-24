# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Plan bounded, editable Paint artwork. No model text becomes executable code."""
import re
from tools.computer_use.grounding.ax_matcher import fold_diacritics

_PREFIX = re.compile(
    r"^(?:(?:hay|please|ban hay) )?(?:(?:(?:mo|open|launch|start|dung|su dung) (?:microsoft |ms ?)?paint"
    r"(?:,? (?:roi |va |sau do |and |then |de |to )?)|(?:trong|in) paint,? ))?"
    r"(?:ve|draw|paint) (?:cho (?:toi|minh|t) )?(?:(?:mot|1|a|the) )?(.+)$")


def subject(goal: str) -> str:
    text = fold_diacritics(goal)
    if re.search(r"https?://|[;&|`<>]|\b(?:email|upload|gui|luu|save|xoa|delete|then open)\b", text):
        return ""
    match = _PREFIX.fullmatch(text)
    return match[1] if match else ""


FORMAT = """For visual artwork, directly use action=draw, target=canvas (creates a new editable PNG in Paint).
Do not open a blank Paint first. value must be a single string of 1-120 layered commands separated by semicolons,
with no code or trailing punctuation. White 800x600 canvas, integer coordinates, top left origin, fully inside canvas.
Use these primitives, replacing each #RRGGBB with a six-digit color:
rect #RRGGBB x y width height
circle #RRGGBB centerX centerY radius
line #RRGGBB x1 y1 x2 y2
poly #RRGGBB x1 y1 x2 y2 x3 y3 (3 to 16 vertices)
grid #RRGGBB #RRGGBB x y cellSize columns rows (alternating tile colors; size 8..160)
row #RRGGBB x y cellSize symbols (one Unicode symbol centered per cell, underscore means blank)
text #RRGGBB x y size words (size 8..80)
Prefer 10-24 commands for simple scenes. Use compact rows and grids instead of many repeated shapes. Use actual Unicode glyphs when useful. Check positions, totals and bounds before rendering. Use done=true for a complete drawing.
"""


def validate(value: object) -> str:
    """Bound the visual vocabulary and coordinates before passing data to the native renderer."""
    if not isinstance(value, str) or not value or len(value) > 12000:
        raise ValueError("Invalid scene size")
    parts = [s.strip() for s in value.split(";")]
    if not 1 <= len(parts) <= 120:
        raise ValueError("Invalid primitive count")
    for part in parts:
        if not part.isprintable():
            raise ValueError("Invalid characters")
        if re.fullmatch(r"grid #[0-9a-fA-F]{6} #[0-9a-fA-F]{6}(?: [0-9]{1,3}){5}", part):
            x, y, size, cols, rows = map(int, part.split()[3:])
            if 8 <= size <= 160 and 1 <= cols <= 32 and 1 <= rows <= 32 and x+size*cols <= 800 and y+size*rows <= 600:
                continue
            raise ValueError("Invalid grid dimensions")
        if re.fullmatch(r"(?:row|text) #[0-9a-fA-F]{6}(?: [0-9]{1,3}){3} [^;]{1,80}", part):
            kind, _, a, b, c, label = part.split(" ", 5)
            x, y, size = int(a), int(b), int(c)
            if not label.strip() or any(ord(ch)>65535 for ch in label):
                raise ValueError("Invalid label")
            if kind == "row" and 8 <= size <= 160 and x+size*len(label) <= 800 and y+size <= 600:
                continue
            if kind == "text" and 8 <= size <= 80 and x<800 and y+size <= 600:
                continue
            raise ValueError("Invalid text bounds")
        if not re.fullmatch(r"(?:rect|circle|line|poly) #[0-9a-fA-F]{6}(?: [0-9]{1,3}){3,32}", part):
            raise ValueError("Unsupported primitive")
        kind, _, *coords = part.split()
        v = [int(n) for n in coords]
        if kind == "rect" and len(v) == 4 and v[2] and v[3] and v[0]+v[2] <= 800 and v[1]+v[3] <= 600:
            continue
        if kind == "circle" and len(v) == 3 and 0 < v[2] <= min(v[0], v[1], 800-v[0], 600-v[1]):
            continue
        if ((kind == "line" and len(v) == 4 and v[:2] != v[2:]) or
                (kind == "poly" and len(v) >= 6 and len(v) % 2 == 0)):
            if max(v[::2]) < 800 and max(v[1::2]) < 600:
                continue
        raise ValueError("Invalid coordinates")
    return ";".join(parts)
