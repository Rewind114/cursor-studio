"""Shared row-major cell mapping for prompts, quality checks and slicing."""
from typing import NamedTuple


class Sheet(NamedTuple):
    layout: str
    cols: int
    rows: int
    ids: tuple[int, ...]  # The extra classic sheet3 cell is a blink, not a cursor.

    @property
    def reuse_pilot(self):
        return self.layout not in ("classic", "panorama")

    @property
    def blink_cell(self):
        return len(self.ids) < self.cols * self.rows

    @property
    def aspect(self):
        from math import gcd
        factor = gcd(self.cols, self.rows)
        return f"{self.cols // factor}:{self.rows // factor}"


PILOT_IDS = (1, 4)
REST = tuple(i for i in range(1, 18) if i not in PILOT_IDS)
SHEETS = {
    "sheet1": Sheet("classic", 3, 2, tuple(range(1, 7))),
    "sheet2": Sheet("classic", 3, 2, tuple(range(7, 13))),
    "sheet3": Sheet("classic", 3, 2, tuple(range(13, 18))),
    "rest15": Sheet("full", 5, 3, REST),
    "rest9": Sheet("split", 3, 3, REST[:9]),
    "rest6": Sheet("split", 3, 2, REST[9:]),
    "quad1": Sheet("quad", 2, 2, REST[:4]),
    "quad2": Sheet("quad", 2, 2, REST[4:8]),
    "quad3": Sheet("quad", 2, 2, REST[8:12]),
    "quad4": Sheet("quad", 3, 1, REST[12:]),
    "dozen1": Sheet("dozen", 4, 3, REST[:12]),
    "dozen2": Sheet("dozen", 3, 1, REST[12:]),
    "all17": Sheet("panorama", 6, 3, tuple(range(1, 18))),
}
