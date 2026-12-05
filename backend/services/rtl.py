"""Visual order for one line of right-to-left text, for drawing in a PDF.

PDF text is drawn in visual order, so Hebrew mixed with numbers, English and
brackets must be reordered by the Unicode Bidirectional Algorithm first.
python-bidi (LGPL-3.0, pinned in pyproject.toml) resolves the levels correctly,
including bracket pairs, but its `get_display` does not mirror brackets: "(א)"
would come out as ")א(". So this module takes the resolved levels and applies
rules L2 (reordering) and L4 (mirroring) itself.

Limitation: python-bidi exposes the levels only through its `debug=True` output,
which is not a documented API. The version is pinned and tests/test_pdf.py covers
mixed text, numbers, dates, brackets and placeholders, so a change in that output
fails the tests instead of producing wrong text.
"""

import re

from bidi import get_display

# Bracket pairs (and guillemets) that are mirrored at right-to-left levels.
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")
_LEVEL = re.compile(r"Level\(\s*(\d+),?\s*\)")


def _levels(line: str) -> list[int]:
    """The resolved embedding level of each character, with a right-to-left base."""
    info = get_display(line, base_dir="R", debug=True)
    per_byte = [
        int(n) for n in _LEVEL.findall(info[info.index("levels:") : info.index("paragraphs:")])
    ]
    levels, position = [], 0  # python-bidi reports a level per UTF-8 byte
    for char in line:
        levels.append(per_byte[position])
        position += len(char.encode("utf-8"))
    if position != len(per_byte):
        raise RuntimeError("Unexpected python-bidi debug output")
    return levels


def to_visual(line: str) -> str:
    """One line in visual (left-to-right drawing) order, with brackets mirrored."""
    if not line:
        return line
    levels = _levels(line)
    order = list(range(len(line)))
    # L2: from the highest level down to the lowest odd level, reverse every run at or above it.
    for level in range(max(levels), 0, -1):
        start = 0
        while start < len(order):
            if levels[order[start]] < level:
                start += 1
                continue
            end = start
            while end < len(order) and levels[order[end]] >= level:
                end += 1
            order[start:end] = reversed(order[start:end])
            start = end
    # L4: mirror brackets at right-to-left (odd) levels.
    return "".join(line[i].translate(_MIRROR) if levels[i] % 2 else line[i] for i in order)
