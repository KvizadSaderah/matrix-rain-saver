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


def test_fullscreen_keeps_the_display_mode():
    """Regression: a point-sized fullscreen request used to switch the display mode.

    macOS reports the current mode in points but enumerates modes in pixels, so
    asking for the point size matched no mode exactly and GLFW resized the display
    (3024x1964 -> 1920x1200). The framebuffer must come back at the monitor's pixels.
    """
    mon = monitors()[0]
    win = GLWindow(mon.x, mon.y, mon.width, mon.height, override_redirect=True)
    try:
        # NB: a non-fullscreen window yields a NULL pointer object, not None —
        # `is None` is always False here, so test truthiness.
        assert bool(glfw.get_window_monitor(win.win)), "not fullscreen"
        assert (win.width, win.height) == (mon.width, mon.height), \
            f"framebuffer {win.width}x{win.height} != monitor {mon.width}x{mon.height}"
    finally:
        win.close()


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
