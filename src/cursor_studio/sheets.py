"""Shared row-major cell mapping for prompts, quality checks and slicing."""
from typing import NamedTuple


class Sheet(NamedTuple):
    layout: str
    cols: int
    rows: int
    ids: tuple[int, ...]  # The extra classic sheet3 cell is a blink, not a cursor.

    @property
    def aspect(self):
        return "1:1" if self.cols == self.rows else f"{self.cols}:{self.rows}"


PILOT_IDS = (1, 4)
REST = tuple(i for i in range(1, 18) if i not in PILOT_IDS)
SHEETS = {
    "sheet1": Sheet("classic", 3, 2, tuple(range(1, 7))),
    "sheet2": Sheet("classic", 3, 2, tuple(range(7, 13))),
    "sheet3": Sheet("classic", 3, 2, tuple(range(13, 18))),
    "rest15": Sheet("full", 5, 3, REST),
    "rest9": Sheet("split", 3, 3, REST[:9]),
    "rest6": Sheet("split", 3, 2, REST[9:]),
}
