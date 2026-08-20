# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Black Triangle and contributors. See LICENSE for terms.
"""Windowing backend selection: X11/GLX on Linux, GLFW/Cocoa on macOS."""

import sys

from .geom import Monitor, world_bbox  # noqa: F401

if sys.platform == "darwin":
    from .macwin import GLWindow, monitors
else:
    from .glx import GLWindow
    from .xwindow import monitors

__all__ = ["GLWindow", "Monitor", "monitors", "world_bbox"]
