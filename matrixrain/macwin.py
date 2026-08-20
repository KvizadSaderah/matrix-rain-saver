# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Black Triangle and contributors. See LICENSE for terms.
"""macOS backend: GLFW window with a GL 3.3 core context, mirroring glx.GLWindow.

X11's glx.py is replaced rather than adapted — macOS has no GLX and XQuartz tops out
at OpenGL 2.1, while the renderer needs 3.3 core. Everything above the window (engine,
shaders, text) is unchanged.

Coordinates: this module speaks DEVICE PIXELS to the rest of the package, exactly like
the X11 backend does, and converts to/from Cocoa points internally. On Retina the two
differ by the display's content scale.
"""

import sys

import glfw

from .geom import Monitor, world_bbox  # noqa: F401  (re-exported like xwindow does)

__all__ = ["Monitor", "world_bbox", "monitors", "GLWindow"]

_initialised = False


def _init():
    global _initialised
    if not _initialised:
        if not glfw.init():
            raise RuntimeError("glfw.init() failed")
        _initialised = True


def monitors() -> list[Monitor]:
    """All displays, in device pixels, origin at the primary display's top-left."""
    _init()
    result = []
    for i, m in enumerate(glfw.get_monitors()):
        px, py = glfw.get_monitor_pos(m)
        mode = glfw.get_video_mode(m)
        sx, sy = glfw.get_monitor_content_scale(m)
        name = glfw.get_monitor_name(m)
        name = name.decode() if isinstance(name, bytes) else (name or f"display-{i}")
        result.append(Monitor(
            name,
            round(px * sx), round(py * sy),
            round(mode.size.width * sx), round(mode.size.height * sy),
        ))
    # ponytail: mixed-DPI multi-monitor puts each display in its own pixel scale, so the
    # world bbox is only approximate there. Uniform-scale setups are exact. Revisit if
    # anyone actually runs 1x and 2x displays side by side.
    return result


def _monitor_handle_for(x, y, width, height):
    """The GLFW monitor whose pixel rect is exactly (x, y, width, height), or None."""
    for handle, mon in zip(glfw.get_monitors(), monitors()):
        if (mon.x, mon.y, mon.width, mon.height) == (x, y, width, height):
            return handle
    return None


class GLWindow:
    """A GLFW window with a current GL 3.3 core context.

    Same surface as glx.GLWindow: .width/.height (device px), .win, swap(),
    poll_resize(), close(), raise_(). Extra: input_seen(), should_close() — on macOS
    there are no display-wide input grabs, so each window reports its own input and
    the supervisor exits when any child does.
    """

    def __init__(self, x, y, width, height, parent=None, override_redirect=True,
                 title="matrix-rain", argb=False, fill_parent=True):
        if parent is not None:
            raise RuntimeError("embedded mode is X11/xsecurelock only")
        _init()
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
        glfw.window_hint(glfw.COCOA_RETINA_FRAMEBUFFER, True)
        glfw.window_hint(glfw.DOUBLEBUFFER, True)
        glfw.window_hint(glfw.ALPHA_BITS, 8 if argb else 0)
        glfw.window_hint(glfw.DEPTH_BITS, 0)
        glfw.window_hint(glfw.STENCIL_BITS, 0)

        # Covering a whole display: go real fullscreen. That is the only way to get
        # above the menu bar and Dock without pyobjc — a borderless window sits at
        # NSFloatingWindowLevel (3), the menu bar at 24, and would draw over us.
        target = _monitor_handle_for(x, y, width, height) if override_redirect else None
        if target is not None:
            # Ask in PIXELS, not points. macOS reports the current mode in points
            # (1512x982) but enumerates available modes in pixels (…3024x1964), so a
            # point-sized request matches nothing exactly and GLFW switches the display
            # to the nearest listed mode. The pixel size is an exact hit on the mode
            # already in use, so the resolution stays put and we get a borderless
            # fullscreen window above the menu bar and Dock.
            mode = glfw.get_video_mode(target)
            glfw.window_hint(glfw.RED_BITS, mode.bits.red)
            glfw.window_hint(glfw.GREEN_BITS, mode.bits.green)
            glfw.window_hint(glfw.BLUE_BITS, mode.bits.blue)
            glfw.window_hint(glfw.REFRESH_RATE, mode.refresh_rate)
            self.win = glfw.create_window(width, height, title, target, None)
        else:
            sx, sy = self._scale_at(x, y)
            glfw.window_hint(glfw.DECORATED, False)
            glfw.window_hint(glfw.FLOATING, True)
            self.win = glfw.create_window(max(1, round(width / sx)),
                                          max(1, round(height / sy)), title, None, None)
        if not self.win:
            raise RuntimeError("failed to create a GL 3.3 core window")
        if target is None:
            sx, sy = self._scale_at(x, y)
            glfw.set_window_pos(self.win, round(x / sx), round(y / sy))

        glfw.make_context_current(self.win)
        glfw.swap_interval(1)
        glfw.set_input_mode(self.win, glfw.CURSOR, glfw.CURSOR_HIDDEN)

        self.width, self.height = glfw.get_framebuffer_size(self.win)
        if (self.width, self.height) != (width, height):
            # The engine renders at the real framebuffer size, but the multi-monitor
            # world/viewport math upstream assumes the requested rect — say so instead
            # of drawing a silently misaligned crop.
            print(f"warning: asked for {width}x{height}px, got "
                  f"{self.width}x{self.height}px", file=sys.stderr)
        self._input = False
        self._pointer_origin = None
        glfw.set_key_callback(self.win, self._on_key)
        glfw.set_mouse_button_callback(self.win, self._on_button)
        glfw.set_cursor_pos_callback(self.win, self._on_motion)

    @staticmethod
    def _scale_at(x, y):
        """Content scale of the display containing pixel (x, y); primary's as fallback."""
        for handle, mon in zip(glfw.get_monitors(), monitors()):
            if mon.x <= x < mon.x + mon.width and mon.y <= y < mon.y + mon.height:
                return glfw.get_monitor_content_scale(handle)
        primary = glfw.get_primary_monitor()
        return glfw.get_monitor_content_scale(primary) if primary else (1.0, 1.0)

    # --- input: any key, any click, or a pointer nudge ends the saver ---

    def _on_key(self, win, key, scancode, action, mods):
        if action == glfw.PRESS:
            self._input = True

    def _on_button(self, win, button, action, mods):
        if action == glfw.PRESS:
            self._input = True

    def _on_motion(self, win, xpos, ypos, ignore_pixels=10):
        if self._pointer_origin is None:
            self._pointer_origin = (xpos, ypos)
        elif (abs(xpos - self._pointer_origin[0]) > ignore_pixels
              or abs(ypos - self._pointer_origin[1]) > ignore_pixels):
            self._input = True

    def input_seen(self) -> bool:
        return self._input

    def should_close(self) -> bool:
        return bool(glfw.window_should_close(self.win))

    def raise_(self):
        glfw.focus_window(self.win)

    def swap(self):
        glfw.swap_buffers(self.win)

    def poll_resize(self):
        """Pump events; return (w, h) in device px if the framebuffer changed."""
        glfw.poll_events()
        w, h = glfw.get_framebuffer_size(self.win)
        if (w, h) != (self.width, self.height) and w > 0 and h > 0:
            self.width, self.height = w, h
            return (w, h)
        return None

    def close(self):
        if getattr(self, "win", None):
            glfw.destroy_window(self.win)
            self.win = None
        glfw.terminate()
        global _initialised
        _initialised = False
