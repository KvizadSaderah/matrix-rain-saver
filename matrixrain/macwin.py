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

import ctypes
import ctypes.util
import sys
import time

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
    """All displays in POINTS, origin at the primary display's top-left.

    Points, not device pixels. Pixels are per-display: a 2x built-in screen next to a
    1x external one has no single pixel space, and scaling each display's origin by its
    own factor produces rectangles that overlap instead of tiling. Points are the one
    coordinate space the whole arrangement shares.

    Points are also the right unit for the glyph grid, which is world / cell_size:
    measuring in backing pixels would double the column count on a Retina display and
    halve the apparent glyph size against the Linux build.
    """
    _init()
    result = []
    for i, m in enumerate(glfw.get_monitors()):
        px, py = glfw.get_monitor_pos(m)
        mode = glfw.get_video_mode(m)
        name = glfw.get_monitor_name(m)
        name = name.decode() if isinstance(name, bytes) else (name or f"display-{i}")
        result.append(Monitor(name, px, py, mode.size.width, mode.size.height))
    return result


# NSScreenSaverWindowLevel. The menu bar sits at 24 and the Dock at 20, so a plain
# floating window (level 3) leaves both on top of the rain.
_SAVER_WINDOW_LEVEL = 1000


def _objc():
    """The ObjC runtime, via ctypes — the same approach glx.py uses for Xlib, and a
    whole pyobjc dependency avoided for three message sends."""
    lib = ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.sel_registerName.argtypes = [ctypes.c_char_p]
    lib.objc_getClass.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = [ctypes.c_char_p]
    return lib


def _send(lib, receiver, selector, restype, argtypes, *args):
    """One objc_msgSend call. Its prototype must be redeclared per call site: the real
    function is variadic and ctypes has to know the exact signature to marshal correctly."""
    fn = ctypes.CDLL(ctypes.util.find_library("objc")).objc_msgSend
    fn.restype = restype
    fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + list(argtypes)
    return fn(ctypes.c_void_p(receiver), ctypes.c_void_p(lib.sel_registerName(selector)), *args)


def _raise_to_saver_level(window):
    """Show the window above everything, and make this process the active app.

    Two separate problems. setLevel: puts us over the menu bar (24) and Dock (20), which
    a plain FLOATING window (3) does not clear. activateIgnoringOtherApps: is what
    actually gets the window on screen: a renderer spawned from a terminal is not the
    active application, and without activating, macOS composites the window only
    sometimes — the saver would appear on one run and silently not on the next.
    """
    try:
        lib = _objc()
        ns_window = glfw.get_cocoa_window(window)
        if not ns_window:
            return
        _send(lib, ns_window, b"setLevel:", None, [ctypes.c_long], _SAVER_WINDOW_LEVEL)
        app_class = lib.objc_getClass(b"NSApplication")
        app = _send(lib, app_class, b"sharedApplication", ctypes.c_void_p, [])
        # Assert activation a few times over the first moments. The terminal we were
        # launched from is the active application and re-asserts itself while our process
        # is still registering with the WindowServer; a single activate loses that race
        # often enough that the saver appears on some runs and not others.
        for _ in range(5):
            if app:
                _send(lib, app, b"activateIgnoringOtherApps:", None, [ctypes.c_bool], True)
            _send(lib, ns_window, b"makeKeyAndOrderFront:", None, [ctypes.c_void_p], None)
            glfw.poll_events()
            time.sleep(0.06)
    except Exception as e:  # not fatal — the rain still runs, just maybe not on top
        print(f"warning: could not raise window level ({e})", file=sys.stderr)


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

        # A borderless window, never GLFW's fullscreen mode. GLFW fullscreen on macOS
        # creates a window that stays invisible unless the process is the active
        # application — which a renderer spawned from a terminal is not — so the saver
        # ran with nothing on screen. A borderless window shows regardless; the level
        # bump below then puts it over the menu bar and Dock.
        glfw.window_hint(glfw.DECORATED, False)
        glfw.window_hint(glfw.FLOATING, True)
        self.win = glfw.create_window(max(1, width), max(1, height), title, None, None)
        if not self.win:
            raise RuntimeError("failed to create a GL 3.3 core window")
        glfw.set_window_pos(self.win, x, y)
        if override_redirect:
            _raise_to_saver_level(self.win)
            glfw.focus_window(self.win)

        glfw.make_context_current(self.win)
        glfw.swap_interval(1)
        glfw.set_input_mode(self.win, glfw.CURSOR, glfw.CURSOR_HIDDEN)

        # Geometry in, framebuffer out: callers speak points, the engine allocates its
        # FBOs in real pixels, and on Retina those differ by the display's scale.
        self.width, self.height = glfw.get_framebuffer_size(self.win)
        got = glfw.get_window_size(self.win)
        if got != (width, height):
            print(f"warning: asked for {width}x{height}pt, got {got[0]}x{got[1]}pt",
                  file=sys.stderr)
        self._input = False
        self._pointer_origin = None
        glfw.set_key_callback(self.win, self._on_key)
        glfw.set_mouse_button_callback(self.win, self._on_button)
        glfw.set_cursor_pos_callback(self.win, self._on_motion)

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
