# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Black Triangle and contributors. See LICENSE for terms.
"""macOS backend self-check. Run: .venv/bin/python test_macwin.py

Needs a real display (it opens a window for a moment). No-op elsewhere.
"""

import sys

if sys.platform != "darwin":
    print("skip: macOS-only backend")
    raise SystemExit(0)

import glfw  # noqa: E402

from matrixrain.window import GLWindow, monitors, world_bbox  # noqa: E402


def test_monitors_are_points_and_tile():
    """monitors() reports points, and the rectangles tile instead of overlapping.

    Scaling each display's origin by its own content scale — which an earlier version
    did to report pixels — makes a 2x screen next to a 1x one produce overlapping
    rectangles, and the shared world is then wrong for every display.
    """
    glfw.init()
    handles, mons = glfw.get_monitors(), monitors()
    assert len(handles) == len(mons), (len(handles), len(mons))
    for handle, mon in zip(handles, mons):
        mode = glfw.get_video_mode(handle)
        assert (mon.width, mon.height) == (mode.size.width, mode.size.height), mon
    for i, a in enumerate(mons):
        for b in mons[i + 1:]:
            overlap = (min(a.x + a.width, b.x + b.width) > max(a.x, b.x)
                       and min(a.y + a.height, b.y + b.height) > max(a.y, b.y))
            assert not overlap, f"{a.name} overlaps {b.name}"
    wx, wy, ww, wh = world_bbox(mons)
    assert ww >= max(m.width for m in mons) and wh >= max(m.height for m in mons)


def test_geometry_round_trips_with_negative_origin():
    """A display left of or above the primary has a negative origin.

    "+{x}" rendered that as "+-1169", which parse_geometry rejects — the launcher
    handed its children geometry they refused to parse, so multi-monitor died at
    startup. X11 never sees this: the RandR root always starts at (0, 0).
    """
    from matrixrain.__main__ import parse_geometry

    for mon in monitors():
        assert parse_geometry(mon.geometry) == (mon.width, mon.height, mon.x, mon.y)
    wx, wy, ww, wh = world_bbox(monitors())
    assert parse_geometry(f"{ww}x{wh}{wx:+d}{wy:+d}") == (ww, wh, wx, wy)


def test_full_display_window_covers_and_sits_above_the_menu_bar():
    """A saver window covers the display in pixels and sits at the screen-saver level.

    Regressions this guards, both of which made the saver silently invisible:
      - GLFW's fullscreen mode. It only composites when the process is the active
        application, which a renderer launched from a terminal is not, so the rain ran
        with nothing on screen. We use a borderless window instead.
      - Window level. A plain FLOATING window is level 3, under the menu bar (24) and
        Dock (20), so both stayed on top of the rain.
    """
    import ctypes

    from matrixrain.macwin import _objc, _send

    mon = monitors()[0]
    win = GLWindow(mon.x, mon.y, mon.width, mon.height, override_redirect=True)
    try:
        assert not glfw.get_window_monitor(win.win), "must not use GLFW fullscreen"
        assert glfw.get_window_size(win.win) == (mon.width, mon.height), \
            f"window {glfw.get_window_size(win.win)} != monitor {mon.width}x{mon.height}pt"
        sx, sy = glfw.get_monitor_content_scale(glfw.get_monitors()[0])
        assert (win.width, win.height) == (round(mon.width * sx), round(mon.height * sy)), \
            f"framebuffer {win.width}x{win.height} != {mon.width}x{mon.height}pt at {sx}x"
        lib = _objc()
        level = _send(lib, glfw.get_cocoa_window(win.win), b"level", ctypes.c_long, [])
        assert level >= 1000, f"window level {level} is below the menu bar"
    finally:
        win.close()
    after = monitors()[0]        # re-reads through monitors(), which re-initialises GLFW
    assert (after.width, after.height) == (mon.width, mon.height), \
        "the display mode changed"


def test_windowed_geometry_is_points():
    """A --geometry rect is in points; .width/.height report backing pixels."""
    win = GLWindow(100, 100, 800, 600, override_redirect=True)
    try:
        assert glfw.get_window_size(win.win) == (800, 600), glfw.get_window_size(win.win)
        sx, sy = glfw.get_monitor_content_scale(glfw.get_primary_monitor())
        assert (win.width, win.height) == (round(800 * sx), round(600 * sy)), \
            (win.width, win.height)
    finally:
        win.close()


def test_gl_is_33_core():
    """The renderer needs 3.3 core; a legacy 2.1 context fails every shader."""
    import moderngl

    win = GLWindow(100, 100, 320, 240, override_redirect=True)
    try:
        ctx = moderngl.create_context()
        assert ctx.version_code >= 330, ctx.info["GL_VERSION"]
    finally:
        win.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
    print("all passed")
