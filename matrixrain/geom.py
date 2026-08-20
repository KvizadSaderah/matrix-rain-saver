# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Black Triangle and contributors. See LICENSE for terms.
"""Platform-free monitor geometry, shared by the X11 and macOS backends."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Monitor:
    name: str
    x: int
    y: int
    width: int
    height: int

    @property
    def geometry(self) -> str:
        return f"{self.width}x{self.height}+{self.x}+{self.y}"


def world_bbox(mons: list[Monitor]) -> tuple[int, int, int, int]:
    """Bounding box (x, y, w, h) of all monitors — the shared rain's world."""
    x0 = min(m.x for m in mons)
    y0 = min(m.y for m in mons)
    x1 = max(m.x + m.width for m in mons)
    y1 = max(m.y + m.height for m in mons)
    return x0, y0, x1 - x0, y1 - y0
