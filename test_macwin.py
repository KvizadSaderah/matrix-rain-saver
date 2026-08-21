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


def test_monitors_are_pixels():
    """monitors() reports device pixels: points * content scale."""
    glfw.init()
    handles, mons = glfw.get_monitors(), monitors()
    assert len(handles) == len(mons), (len(handles), len(mons))
    for handle, mon in zip(handles, mons):
        mode = glfw.get_video_mode(handle)
        sx, sy = glfw.get_monitor_content_scale(handle)
        assert mon.width == round(mode.size.width * sx), (mon, mode.size.width, sx)
        assert mon.height == round(mode.size.height * sy), (mon, mode.size.height, sy)
    assert world_bbox(mons)[2:] >= (mons[0].width, mons[0].height)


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
        assert (win.width, win.height) == (mon.width, mon.height), \
            f"framebuffer {win.width}x{win.height} != monitor {mon.width}x{mon.height}"
        lib = _objc()
        level = _send(lib, glfw.get_cocoa_window(win.win), b"level", ctypes.c_long, [])
        assert level >= 1000, f"window level {level} is below the menu bar"
    finally:
        win.close()
    after = monitors()[0]        # re-reads through monitors(), which re-initialises GLFW
    assert (after.width, after.height) == (mon.width, mon.height), \
        "the display mode changed"


def test_windowed_geometry_is_pixels():
    """A --geometry rect is in device pixels, whatever the display's scale."""
    win = GLWindow(100, 100, 800, 600, override_redirect=True)
    try:
        assert not glfw.get_window_monitor(win.win), "should not be fullscreen"
        assert (win.width, win.height) == (800, 600), (win.width, win.height)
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
