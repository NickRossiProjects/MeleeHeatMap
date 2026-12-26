"""Draw the reach heatmap on top of the Slippi Dolphin window. Offline play only.

  python overlay.py --check     # print what is read from the game, draw nothing
  python overlay.py             # run the overlay (Ctrl+C in this terminal to quit)
"""
if __name__ == "__main__":                         # first of all: the analyzer's processes start this same program
    import multiprocessing
    multiprocessing.freeze_support()

import argparse
import collections
import concurrent.futures
import os
import signal
import sys
import time

import melee
import numpy as np
import psutil

import align
import analyzer
import bubble
import combo
import common
import di
import learn
import memory
import panel
import presets
import reach
import stats
import styles
import trail
import waiting

CAMERA_ASPECT = 1.2173333          # the game camera's own aspect ratio
EARLY = 15                         # a heatmap this many frames ahead waits its turn; more means the game jumped


def project(cam, points, aspect):
    """World points (N, 3) to normalised screen coordinates, 0..1 from the top left."""
    eye = np.array(cam.eye)
    fwd = np.array(cam.interest) - eye
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, (0, 1, 0))
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    d = np.asarray(points) - eye
    half = (d @ fwd) * np.tan(np.radians(cam.fov) / 2)
    return np.stack([0.5 + (d @ right) / (half * aspect) / 2,
                     0.5 - (d @ up) / half / 2], 1)


def fit(width, height, aspect):
    """The game picture inside a window with black bars: x, y, w, h."""
    w, h = min(width, height * aspect), min(height, width / aspect)
    return (width - w) / 2, (height - h) / 2, w, h


def view_aspect(cam):
    """The shape of what the game's camera sees. Only the widescreen code shows more; without it,
    a wide picture is the usual view, stretched."""
    return CAMERA_ASPECT * 320 / 219 if cam.wide else CAMERA_ASPECT


def adjust(rect, args):
    """Apply the manual size and position corrections to the detected picture."""
    x, y, w, h = rect
    new_w, new_h = w * args.scale * args.stretch, h * args.scale
    return (x + (w - new_w) / 2 + w * args.shift_x / 100,
            y + (h - new_h) / 2 + h * args.shift_y / 100, new_w, new_h)


def window_rect(base, args):
    """The overlay window itself: the followed rectangle, resized about its centre and moved."""
    x, y, w, h = base
    new_w, new_h = w * args.window_width / 100, h * args.window_height / 100
    return (round(x + (w - new_w) / 2 + args.window_x), round(y + (h - new_h) / 2 + args.window_y),
            round(new_w), round(new_h))


def move_window(hwnd, rect):
    """Windows only: put a window on top at a rectangle in physical pixels. Returns success."""
    import ctypes
    from ctypes import wintypes
    set_pos = ctypes.WinDLL("user32", use_last_error=True).SetWindowPos
    # Declare the types: the "always on top" handle (-1) must be passed at full pointer width.
    set_pos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, ctypes.c_int, wintypes.UINT]
    set_pos.restype = wintypes.BOOL
    if set_pos(hwnd, wintypes.HWND(-1), *rect, 0x0010):            # 0x0010: do not take focus
        return True
    print(f"Windows refused to move the overlay (error {ctypes.get_last_error()}).")
    return False


def screen_rect(near):
    """Windows only: the whole monitor that holds most of the rectangle `near`."""
    import ctypes
    from ctypes import wintypes

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.windll.user32
    user32.MonitorFromRect.restype = ctypes.c_void_p
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    x, y, w, h = near
    area = wintypes.RECT(x, y, x + w, y + h)
    info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    user32.GetMonitorInfoW(user32.MonitorFromRect(ctypes.byref(area), 2), ctypes.byref(info))
    r = info.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def corners(player):
    """World position of the heatmap's corners: top left, top right, bottom right, bottom left."""
    x0, x1 = reach.X_MIN, reach.X_MAX
    y0, y1 = reach.Y_MIN, reach.Y_MAX
    px, py = player.position.x, player.position.y
    return [(px + x, py + y, 0) for x, y in ((x0, y1), (x1, y1), (x1, y0), (x0, y0))]


def find_dolphin():
    """Process id and name of a running Dolphin (Slippi uses non-default names)."""
    for p in psutil.process_iter(["pid", "name"]):
        name = p.info["name"] or ""
        if "dolphin" in name.lower() and "launcher" not in name.lower():
            return p.info["pid"], name
    raise SystemExit("Dolphin is not running. Start Slippi Dolphin and a match first.")


# Vanilla, and UnclePunch's Training Mode and its Community Edition, which are patched 1.02.
GAME_IDS = (b"GALE01", b"GTME01")


def check_game(read):
    game, revision = read(0x80000000, 6), read(0x80000007, 1)[0]
    if game not in GAME_IDS or revision != 2:
        raise SystemExit("This needs Melee NTSC 1.02 or a Training Mode build of it. Running now: "
                         f"{game.decode('ascii', 'replace')}, revision {revision}.")


def connect():
    pid, name = find_dolphin()
    os.environ["DME_DOLPHIN_PROCESS_NAME"] = name      # must be set before hooking
    import dolphin_memory_engine as dme
    dme.hook()
    if not dme.is_hooked():
        raise SystemExit(f"Found {name} but could not read it. Is a game running? "
                         "If one is, run Bubble Theory as administrator too.")
    check_game(dme.read_bytes)
    return pid, memory.Melee(dme.read_bytes)


def use_real_pixels():
    """Windows only: stop display scaling from shrinking the sizes we are told."""
    import ctypes
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


def grab(rect):
    """The pixels of a screen rectangle, without the overlay itself."""
    from PIL import ImageGrab
    x, y, w, h = rect
    return np.asarray(ImageGrab.grab((x, y, x + w, y + h), all_screens=True))


def hide_covered(pixels, visible, cells=24):
    """Black out whatever is not the game, so that a window on top is not taken for the picture.

    visible(x, y): whether the game is what shows at that pixel.
    """
    height, width = pixels.shape[:2]
    xs, ys = (np.linspace(0, size, cells + 1).astype(int) for size in (width, height))
    covered = np.array([[not visible((x0 + x1) // 2, (y0 + y1) // 2) for x0, x1 in zip(xs, xs[1:])]
                        for y0, y1 in zip(ys, ys[1:])])
    if not covered.any():
        return pixels
    pixels = pixels.copy()
    for row, col in zip(*np.nonzero(covered)):           # and the cells around it, for its edges
        pixels[ys[max(row - 1, 0)]:ys[min(row + 2, cells)], xs[max(col - 1, 0)]:xs[min(col + 2, cells)]] = 0
    return pixels


def grab_game(rect, pid):
    """Windows only: the pixels of the game picture, black where another window is on top of it."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    game = game_window_rect(pid, handle=True)

    def visible(x, y):
        return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(rect[0] + x, rect[1] + y)), 2) == game

    return hide_covered(grab(rect), visible)


def picture_panel(window, children):
    """The part of Dolphin's window the game is drawn in: its biggest panel, or the window itself.

    Slippi's replay Dolphin has a toolbar above the game and a seek bar below, all in one window.
    window, children: (x, y, width, height).
    """
    inside = [c for c in children if c[2] > 200 and c[3] > 150 and c[2] * c[3] > 0.3 * window[2] * window[3]]
    return max(inside, key=lambda c: c[2] * c[3]) if inside else window


def game_window_rect(pid, whole=False, handle=False):
    """Windows only: screen rectangle (physical pixels) the game is drawn in, or with `whole` Dolphin's window.

    With `handle`, that window's handle instead."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")                       # our own copy, so the types below stay ours
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [kind, wintypes.LPARAM]
    user32.EnumChildWindows.argtypes = [wintypes.HWND, kind, wintypes.LPARAM]
    for name in ("IsWindowVisible", "IsIconic"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]

    def area(hwnd):
        r, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        user32.GetClientRect(hwnd, ctypes.byref(r))
        user32.ClientToScreen(hwnd, ctypes.byref(origin))
        return origin.x, origin.y, r.right, r.bottom

    found = []

    @kind
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, 256)
            rect = area(hwnd)
            if rect[2] > 200 and rect[3] > 150:
                # The render window's title has "|" separators; prefer it.
                found.append(("|" in title.value, rect[2] * rect[3], rect, hwnd))
        return True

    user32.EnumWindows(visit, 0)
    if not found:
        return None
    _, _, window, hwnd = max(found)
    if handle:
        return hwnd
    if whole:
        return window
    children = []

    @kind
    def look(child, _):
        if user32.IsWindowVisible(child):
            children.append(area(child))
        return True

    user32.EnumChildWindows(hwnd, look, 0)
    return picture_panel(window, children)


def try_window_finding():
    """Windows only: build a window like Dolphin's, find the picture in it and measure its shape."""
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance()

    class Picture(QtWidgets.QWidget):
        def paintEvent(self, _):
            p = QtGui.QPainter(self)
            p.fillRect(self.rect(), QtGui.QColor(0, 0, 0))
            p.fillRect(QtCore.QRectF(*fit(self.width(), self.height(), 73 / 60)), QtGui.QColor(90, 140, 200))
            # Slippi's replay controls, which reach over the black bars
            p.fillRect(QtCore.QRectF(0, self.height() * 0.93, self.width(), self.height() * 0.04), QtGui.QColor(255, 255, 255))

    window = QtWidgets.QWidget(None, QtCore.Qt.WindowStaysOnTopHint)
    window.setWindowTitle("Pretend Dolphin | game")
    column = QtWidgets.QVBoxLayout(window)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    parts = [QtWidgets.QLabel("toolbar"), Picture(), QtWidgets.QLabel("seek bar")]
    for part, height in zip(parts, (40, 0, 55)):
        part.setAttribute(QtCore.Qt.WA_NativeWindow)
        if height:
            part.setFixedHeight(height)
        column.addWidget(part, 0 if height else 1)
    window.resize(800, 560)
    window.show()
    until = time.monotonic() + 2
    while time.monotonic() < until:
        app.processEvents()
    ratio = window.devicePixelRatioF()
    corner = parts[1].mapToGlobal(QtCore.QPoint(0, 0))
    want = [corner.x() * ratio, corner.y() * ratio, parts[1].width() * ratio, parts[1].height() * ratio]
    found, whole = game_window_rect(os.getpid()), game_window_rect(os.getpid(), whole=True)
    placed = bool(found) and all(abs(a - b) <= 2 for a, b in zip(found, want)) and whole[3] > found[3] + 80
    shape = align.detect_shape(grab_game(found, os.getpid())) if found else None
    # A bright window over all of the picture's width must not look like a wide picture,
    # and neither must one that clicks pass through, like the overlay, count as covering it.
    wrong = []
    for flags in (QtCore.Qt.WindowStaysOnTopHint, QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.WindowTransparentForInput):
        cover = QtWidgets.QWidget(None, flags | QtCore.Qt.FramelessWindowHint | QtCore.Qt.Tool)
        if flags & QtCore.Qt.WindowTransparentForInput:
            cover.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        else:
            cover.setStyleSheet("background: white")
        cover.setGeometry(corner.x() - 20, corner.y() + 60, parts[1].width() + 40, 200)
        cover.show()
        cover.raise_()
        until = time.monotonic() + 1
        while time.monotonic() < until:
            app.processEvents()
        if found:
            pixels = grab_game(found, os.getpid())
            wrong.append(align.detect_shape(pixels) not in (None, 73 / 60))
            blacked = not pixels[pixels.shape[0] // 3, pixels.shape[1] // 2].any()
            wrong.append(blacked == bool(flags & QtCore.Qt.WindowTransparentForInput))
        cover.close()
    window.close()
    return placed, shape == 73 / 60 and not any(wrong)


class Bubble:
    """One player's bubble: the first is on --me, the second (if any) on --second."""

    def __init__(self, args, second=False):
        self.args, self.second = args, second
        self.threats = {}                       # opponent -> reach within a quick and a typical reaction
        self.kind = "time"                      # which bubble is shown: "habits" or "time"
        self.load()
        self.clear()

    def wanted(self):
        return self.args.player2 if self.second else self.args.player

    def load(self):
        """Read what analyzing replays has saved for this player."""
        self.player = self.wanted()             # "me" or a connect code
        data = bubble.players().get(self.player, {})
        self.habits, self.data = bubble.habits_in(data), data
        self.said, self.loaded = None, getattr(self.args, "loaded", 0)

    def clear(self):
        self.threats = {}
        self.size, self.eased = None, None      # the bubble as drawn, and when it last moved
        self.bubble = None                      # (inner outline, outer outline, state)
        self.sizes = []                         # labels of the rings: (which, x, y, radius)
        self.notes, self.said = [], None        # lines of text, and the last response shown
        self.were = {}                          # port -> action last seen
        self.me = None                          # where to put it
        self.flash = None                       # (words, colour) of the attack just labelled
        self.style = styles.Styles()
        self.zones = []                         # how my attacks go: [(level, inner outline, outer outline, opponent in it)]
        self.mix = None                         # ({style: share this game}, attacks, {style: usual share}, name)

    def port(self):
        """The port it sits on, or 0 for none."""
        if self.second:
            return 0 if self.args.second == self.args.me else self.args.second
        return self.args.me

    def spans(self):
        """Frames to look ahead: (quick, typical) reactions, the same for everyone."""
        return self.args.react_first, self.args.react

    def update(self, current, count=0):
        """Move the bubble towards its newest shape and see where the opponent stands. count: the game's frame."""
        now, a = time.monotonic(), self.args
        passed = 1 / 60 if self.eased is None else now - self.eased
        self.eased, self.bubble, self.notes, self.flash, self.mix = now, None, [], None, None
        self.sizes, self.zones = [], []
        if self.wanted() != self.player:             # changed in the settings window
            self.load()
            self.style.reset()
        elif self.loaded != getattr(a, "loaded", 0):         # replays were analyzed meanwhile
            self.load()
        me = current.get((self.port(), 0))
        others = {k: p for k, p in current.items() if k[0] != self.port()}
        habits, borrowed = bubble.habits_for(self.habits, me.character.value) if me else (None, None)
        self.kind = (a.bubble if a.bubble in ("style", "payoff") else "habits" if a.bubble == "habits" and habits else "time")
        if a.display == "heatmap" or me is None or not (others or self.kind == "habits"):
            self.size, self.said, self.were = None, None, {}
            return
        port = bubble.nearest(me, others)
        if self.kind == "habits":
            self.follow_habits(habits, me, others, port, now)
            if borrowed is not None:
                self.notes.append(f"No habits saved for {me.character.name} yet: using "
                                  f"{melee.Character(borrowed).name} habits")
            return
        if self.kind == "payoff":
            self.follow_payoff(me, others[port])
            return
        if self.kind == "style":
            self.follow_style(me, others, now, count)
            return
        if a.bubble == "habits":
            self.notes = ["No spacing habits saved yet, press Analyze Replays in the settings: showing Reaction Time"]
        others = {k: p for k, p in others.items() if k in self.threats}
        if not others:
            self.size = None
            return
        port = bubble.nearest(me, others)
        self.size = bubble.blend(self.size, self.threats[port], passed)
        quick, typical = (bubble.around_me(r, me) if r.max() > bubble.GONE else None
                          for r in self.size)
        spot = others[port].position.x, others[port].position.y + bubble.CHEST
        inside = [shape is not None and bubble.contains(shape, spot) for shape in (quick, typical)]
        self.bubble = quick, typical, inside.index(True) if any(inside) else 2
        self.sizes = [(i, *bubble.spot_on(r, me, spot)) for i, r in enumerate(self.size) if r.max() > bubble.GONE]

    def follow_payoff(self, me, them):
        """How my attacks from each distance have gone, as zones around me. For the first player only."""
        if self.second:
            return
        found = bubble.payoff_in(self.data, me.character, them.character, self.args.matchups)
        if found is None:
            self.notes.append(f"No attack results saved for {me.character.name} yet: press Analyze Replays in the settings")
            return
        bands, step, which = found
        away = float(np.hypot(them.position.x - me.position.x, them.position.y - me.position.y))
        self.zones = [(level, bubble.ring(low, me) if low else None, bubble.ring(high, me), low <= away < high)
                      for level, low, high in bubble.zones(bands, step)]
        self.bubble = None, None, None
        k = int(away // step)
        level, hit, lost, n = bands[k] if k < len(bands) else (None, 0, 0, 0)
        self.notes = [f"{away:.0f} units: " + ("too few attacks from here to tell" if level is None else
                                               f"your attacks hit {hit:.0%}, punished {lost:.0%}"), which]
        if level is not None and self.player != bubble.ME:
            self.notes[0] = self.notes[0].replace("your", "their")

    def follow_style(self, me, others, now, count):
        """How I bring my attacks: a label on each, and this game's mix next to my usual one."""
        self.style.update(now, count, me, others)
        kind = self.style.shown(now)
        if kind:
            self.flash, self.me = (styles.NAMES[kind].upper(), styles.COLOURS[kind]), me
        usual = bubble.styles_in(self.data, me.character.value)
        self.mix = *self.style.mix(), usual, f"P{self.port()} {me.character.name}"
        if not usual:
            self.notes.append(f"No usual play style saved for {me.character.name} yet: press Analyze Replays in the settings")

    def follow_habits(self, habits, me, others, port, now):
        """Rings at my own distances, with what I usually do and how I usually respond."""
        which = None
        if port is not None and self.args.matchups:
            habits, which = bubble.against(habits, others[port].character)
        lines = habits["commit"], habits.get("mixed")
        rings = [line and bubble.ring(line, me) for line in lines]
        self.sizes = [(i, *bubble.spot_on(np.full(len(bubble.RAYS), float(line)), me)) for i, line in enumerate(lines) if line]
        if port is None:                             # nobody to measure to, e.g. between stocks
            self.bubble, self.said, self.were = (*rings, None), None, {}
            return
        them = others[port]
        away = float(np.hypot(them.position.x - me.position.x, them.position.y - me.position.y))
        who = "you" if self.player == bubble.ME else "they"
        state = next((i for i, line in enumerate(lines) if line and away < line), 2)
        self.bubble = *rings, state
        self.notes = [f"{away:.0f} units, usually: {bubble.usually(habits, away)}"]
        if which:
            self.notes.append(which)
        for key, p in others.items():
            if key == port and key in self.were:
                kind = bubble.option(p, self.were[key], me)
                if kind:
                    self.said = now, (f"{p.character.name} {bubble.HAPPENS[kind]}: "
                                      f"{bubble.response(habits, kind, away, who)}")
            self.were[key] = p.action.value
        if self.said and now - self.said[0] < bubble.NOTE:
            self.notes.append(self.said[1])


class Source:
    """Turns game memory into (camera, [(port, image, player)]), or None to draw nothing.

    With background=True the maths runs on a worker thread, so the overlay keeps following
    the camera while a new heatmap is being worked out.
    """

    def __init__(self, game, args, background=False):
        self.game, self.args = game, args
        self.history = collections.deque()      # (time read, snapshot)
        self.pool = concurrent.futures.ThreadPoolExecutor(1) if background else None
        self.checker = concurrent.futures.ThreadPoolExecutor(1) if background else None
        self.workers = concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1))
        self.job, self.drawn, self.cache = None, [], {}      # job: (frame it is for, the work)
        self.before = None                      # the game's frame at the reading before this one
        self.ready = collections.deque()        # heatmaps for frames that are not drawn yet: (frame, heatmap)
        self.checking = None                    # the follow-up check being worked out
        self.falling = {}                       # projectile -> (time, speed, gravity)
        self.areas = []                         # where DI could take them: [(di.area(), whether it is still open, lift)]
        self.plains = []                        # their paths without DI, once it is decided: [(port, world points, whether it KOs, lift)]
        self.lifts = {}                         # how far above their feet to draw it: {port: units}
        self.sticks = {}                        # the last few frames of each stick: {port: {frame: (x, y)}}
        self.hits = {}                          # the last reading in hitlag: {port: (launch, frame, area once released)}
        self.lines = []                         # DI paths: [(kind, world points, frames of hitstun)]
        self.marks = []                         # (position, collision box) in hitstun
        self.learner = learn.Learner()          # fills gaps in the hitbox data from the game
        self.trail = trail.Trail()              # true combos that happened
        self.contacts = {}                      # attacker -> (move, its frame when it last connected)
        self.verdicts = {}                      # stunned character -> (verdict, words)
        self.stuns = []                         # (port, player, frames left, kind)
        self.overlap = None                     # the last overlap or exclusion drawn: (what it was made from, pictures)
        self.overlapping = None                 # whether there is any, or None when it is not asked for
        self.view = None                        # what the camera and the characters were last seen doing
        self.one, self.two = Bubble(args), Bubble(args, second=True)

    def close(self):
        if self.pool:
            self.pool.shutdown(cancel_futures=True)
            self.checker.shutdown(cancel_futures=True)
        self.workers.shutdown(cancel_futures=True)

    def snapshot(self):
        g = self.game
        if g.mode() not in memory.OFFLINE_MODES:
            return None
        began = g.frames()
        cam = g.camera()
        players, launches, boxes = [], {}, {}
        live = {}
        # The bubble needs both players, so the port ticks only choose whose heatmap is drawn.
        shown = set(self.args.ports)
        a = self.args
        flying = set(a.di_ports) if a.di_lines else set()
        only_ticked = a.display == "heatmap" and not (a.stun or a.combo or a.trail)
        for port in sorted(shown | flying if only_ticked else {1, 2, 3, 4}):
            p = g.player(port)
            if p and p.character in stats.CHARACTERS:
                values = g.stats_at(g.fighter(port))
                players.append(((port, 0), p, values,
                                self.flying(g.projectiles(port), p, live),
                                self.edges(port, p), g.shield_stun(port)))
                nana = g.player(port, follower=True)
                if nana:
                    values = g.stats_at(g.fighter(port, follower=True))
                    players.append(((port, 1), nana, values, (), self.edges(port, nana, True),
                                    g.shield_stun(port, True)))
                launch = None
                ranged = a.di_range and port in flying or a.trail and a.trail_range
                if a.combo or a.trail or port in flying:
                    launch = g.launch(port, sliding=ranged)
                if ranged:
                    now, last = g.sticks(port) or ((0.0, 0.0),) * 2
                    sticks = self.sticks.setdefault(port, {})
                    sticks.update({began: now, began - 1: last})
                    for frame in [f for f in sticks if not began - 2 * di.SOON < f <= began]:
                        del sticks[frame]
                    since = di.flown(launch) if launch and g.frames() == began else 0
                    if since and began - since in sticks:      # thrown: no hitlag to see it coming in
                        launch = launch._replace(before=di.undone(launch, since, sticks[began - since]))
                if launch:
                    launches[port] = launch
                if a.trail or a.check_hitboxes or p.action.value >= learn.FIRST_STATE:
                    boxes[port, 0] = g.hitboxes(port)
                    if nana:
                        boxes[port, 1] = g.hitboxes(port, follower=True)
        self.falling = live
        count = g.frames()
        self.steady = began == count           # the game did not move on while it was being read
        return (cam, players, launches, boxes, count) if cam and players else None

    def edges(self, port, p, follower=False):
        """The surface underfoot, relative to the character."""
        ends = self.game.floor_edges(port, follower)
        return ends and tuple(end - p.position.x for end in ends)

    def flying(self, items, p, live):
        """Projectiles relative to their owner, one entry per hitbox.

        Gravity is not stored in one place, so it is measured from how the speed changes.
        """
        now = time.monotonic()
        out = []
        for ident, x, y, vx, vy, life, boxes in items:
            then, old_vy, fall = self.falling.get(ident, (now, vy, 0.0))
            frames = round((now - then) * 60)
            if frames >= 1:
                change = (vy - old_vy) / frames
                fall = change if -0.5 <= change <= 0 else 0.0      # a bounce is not gravity
                then, old_vy = now, vy
            live[ident] = (then, old_vy, fall)
            out += [(bx - p.position.x, by - p.position.y, vx, vy, 99 if life is None else life,
                     radius, fall) for bx, by, radius in boxes]
        return tuple(out)

    def settings(self):
        a = self.args
        return (a.window, common.enabled(a), common.cell(a), a.contrast, a.alpha, a.show,
                common.line_width(a), a.grab_colour, common.moves_off(a),
                common.detail(a), a.display, "all" if a.display == "bubble" else a.region, frozenset(a.ports),
                tuple((b, b.port(), b.spans()) for b in (self.one, self.two)
                      if b.port() and b.kind == "time"))

    def choices(self, launch):
        """The paths to draw. In hitlag: as they hold the stick now, and without DI if that is asked for or the same."""
        paths = di.paths(launch)
        if launch.hitlag <= 0:
            return paths
        none, held = paths[0], paths[3:]                   # between them, the strongest DI: di.area() covers it
        return [none, *held] if self.args.di_none or not held else held

    def ranges(self, launches, count):
        """Where DI could take each of them, and the path without any, for those who are flying.

        Both stay until the stun is over, to compare with where they went. A combo can keep them for longer.
        """
        out, plains, a = [], [], self.args
        keep = a.trail and a.trail_range
        if not a.di_lines and not keep:
            return out, plains
        for port in set(self.hits) - set(launches):
            del self.hits[port]                            # they can act again
        for port, launch in launches.items():
            if launch and launch.before and port not in self.hits:     # thrown: their DI was decided as it let go
                self.hits[port] = launch.before, count - round(launch.before.hitstun - launch.hitstun), None
            if launch is None:
                self.hits.pop(port, None)
            elif launch.hitlag > 0:
                self.hits[port] = launch, count, None
                if a.di_lines and port in a.di_ports and a.di_range:
                    out.append((di.area(launch), True, self.lifts[port]))
            elif port in self.hits:
                hit, since, area = self.hits[port]
                if not 0 <= count - since <= hit.hitstun + 5:      # the replay jumped
                    del self.hits[port]
                    continue
                if area is None and (a.di_lines and a.di_range or keep):
                    area = di.area(di.released(hit))
                    self.hits[port] = hit, since, area
                victim = self.trail.victims.get((port, 0))
                if keep and victim and victim.combo and victim.combo.hits and victim.combo.hits[-1].area is None:
                    victim.combo.hits[-1].area = area
                if a.di_lines and port in a.di_ports and a.di_range:
                    out.append((area, False, self.lifts[port]))
                if a.di_lines and port in a.di_ports and a.di_none:
                    plains.append((port, *di.trace(hit, hit.kbx, hit.kby), self.lifts[port]))
        return [shown for shown in out if shown[0]], plains

    def note_contacts(self, players):
        """Remember which hit of a move has connected, so it is not counted as its own follow-up."""
        for key, p, *_ in players:
            action, frame = p.action.value, p.action_frame
            if p.hitlag_left > 0 and not combo.stun(p)[0] and any(
                    q.hitlag_left > 0 and combo.stun(q)[0] for k, q, *_ in players if k[0] != key[0]):
                self.contacts[key] = action, frame
            elif key in self.contacts and (self.contacts[key][0] != action or frame < self.contacts[key][1]):
                del self.contacts[key]          # another move, or the same one again

    def judge(self, players, launches, settings):
        """Whether the nearest opponent can hit each stunned character in time."""
        enabled, off = settings[1], settings[8]
        out = {}
        for key, p, _, _, _, shield in players:
            left, kind = combo.stun(p, shield)
            others = {k: q for k, q, *_ in players if k[0] != key[0]}
            if not left or not others:
                continue
            by = bubble.nearest(p, others)
            _, foe, values, shots, edges, stun = next(q for q in players if q[0] == by)
            launch = launches.get(key[0]) if key[1] == 0 else None
            launch = None if launch and launch.ground else launch
            paths, spent = combo.flights(p, launch), self.contacts.get(by, (0, None))[1]
            shots = combo.counted_shots(foe.character, shots, off)
            # A true follow-up is nearly always an early one, so look a short way first: it is much quicker.
            full = min(left + combo.SHORT, combo.LONGEST)
            for ahead in sorted({min(full, combo.SOON), full}):
                grid = common.select(*reach.compute(foe, ahead, values, enabled, combo.CELL, split_grabs=True, off=off,
                                                    projectiles=shots, edges=edges, stun=stun, spent=spent),
                                     False)[0]
                # They can act, and so shield, on the frame their stun is up: a hit has to land before it.
                verdict, frames = combo.judge(
                    combo.reachable(grid), (foe.position.x, foe.position.y), paths,
                    reach.frozen(p), min(left - (kind == "hit"), combo.LONGEST), grounded=launch is None)
                if verdict == combo.TRUE:
                    break
            out[key] = verdict, combo.describe(verdict, frames, kind)
        return out

    def render(self, players, launches, settings):
        window, enabled, cell, contrast, alpha, show, width, purple, off, detail, *rest = settings
        display, region, shown, timed = rest
        several = len({k[0] for k, *_ in players if k[0] in shown}) > 1

        def one(player):
            port, p, values, shots, edges, stun = player
            key = (p.character, p.action.value, p.action_frame, p.hitlag_left, round(p.position.x, 1),
                   round(p.position.y, 1), p.facing, p.on_ground, p.jumps_left, several,
                   tuple(tuple(round(v, 1) for v in s) for s in shots), stun,
                   edges and tuple(round(e, 1) for e in edges), settings)
            cached = self.cache.get(port)
            if not cached or cached[0] != key:
                facing = [(b, spans) for b, at, spans in timed if at != port[0]]
                skip = bubble.harmless(p.character)
                if display != "heatmap" and facing:
                    grid = reach.compute(p, max(s for _, spans in facing for s in spans), values, enabled, bubble.CELL,
                                         off=off | skip, projectiles=() if skip else shots, edges=edges, stun=stun)
                    for b, spans in facing:
                        b.threats[port] = np.stack([bubble.radii(grid, span) for span in spans])
                if display == "bubble" or port[0] not in shown:
                    cached = self.cache[port] = (key, np.zeros((0, 0, 4), np.uint8), (0, 0, 0, 0))
                    return port, cached[1], p, cached[2]
                grid, grabs = reach.compute(p, window, values, enabled, cell, split_grabs=True,
                                            off=off, projectiles=shots, edges=edges, stun=stun)
                if region != "all":                               # put together below, once everyone's is known
                    kept = common.select(grid, grabs, purple and region == "exclusion")
                    cached = self.cache[port] = (key, np.zeros((0, 0, 4), np.uint8), (0, 0, 0, 0), *kept)
                    return port, cached[1], p, cached[2]
                grid, grabs = common.select(grid, grabs, purple)
                image, *place = common.heat_rgba(grid, window, contrast,
                                                 port[0] if several else None, alpha,
                                                 show, width, grabs, detail, crop_only=True,
                                                 soft=common.soft(window))
                cached = self.cache[port] = (key, image, place)
            return port, cached[1], p, cached[2]

        # One after the other: side by side they keep waiting for each other, which takes longer.
        drawn = [one(player) for player in players]
        if region == "all":
            self.overlapping = None
            return drawn
        held = [(port, p, *self.cache[port][3:]) for port, _, p, _ in drawn if port[0] in shown]
        self.overlapping = False
        if not held or region == "overlap" and len({port[0] for port, *_ in held}) < 2:
            return drawn
        key = [(self.cache[port][0], p.position.x, p.position.y) for port, p, *_ in held]
        if not self.overlap or self.overlap[0] != key:
            whole = [grid if grabs is None else np.minimum(grid, grabs) for _, _, grid, grabs in held]
            reaches = [(port[0], p.position.x, p.position.y, g) for (port, p, *_), g in zip(held, whole)]
            look = dict(alpha=alpha, show=show, width=width, detail=detail, crop_only=True, soft=common.soft(window))
            if region == "overlap":                               # one picture, drawn from the first one's position
                pictures = {held[0][0]: common.heat_rgba(common.overlap(reaches, cell), window, contrast, None, **look)}
            else:
                def left_over(k):
                    port, _, *grids = held[k]
                    shared = common.contested(reaches, k, window, cell)
                    grid, grabs = (g if g is None else np.where(shared, reach.NEVER, g).astype(g.dtype) for g in grids)
                    return port, common.heat_rgba(grid, window, contrast, port[0] if several else None, grabs=grabs, **look)
                pictures = dict(self.workers.map(left_over, range(len(held))))
            self.overlap = key, pictures
        pictures = self.overlap[1]
        self.overlapping = any(image.size for image, *_ in pictures.values())
        return [(port, pictures[port][0], p, pictures[port][1:]) if port in pictures else (port, empty, p, at)
                for port, empty, p, at in drawn]

    def delayed(self, now, read_at):
        """The newest reading that is at least `delay` game frames old.

        Goes by the game's own frame count: by the clock, a frame was now and then shown twice and the next one
        skipped, which looked like jitter. The clock only decides when the game stands still.
        """
        if (self.args.trail or self.args.di_lines) and not self.history:
            self.trail.update(read_at, *now[1:4])
        self.history.append((read_at, now))
        delay = self.args.delay
        # One reading behind the count, which keeps the timing that Delay has always had.
        count, self.before = (now[4] if not delay or self.before is None else self.before), now[4]
        waited = read_at - (delay + 2) / 60 if delay else read_at
        while len(self.history) > 1 and (self.history[1][1][4] <= count - delay or self.history[1][0] <= waited):
            self.history.popleft()
            if self.args.trail or self.args.di_lines:      # every reading, so that no hit is missed
                self.trail.update(self.history[0][0], *self.history[0][1][1:4])
        return self.history[0][1]

    def next(self):
        now = self.snapshot()
        if now is None:                      # never leave a heatmap up in a blocked mode
            self.history.clear()
            self.ready.clear()
            self.before = None
            self.drawn, self.job, self.checking, self.lines, self.marks, self.areas, self.plains = [], None, None, [], [], [], []
            self.stuns, self.verdicts, self.hits, self.lifts = [], {}, {}, {}
            self.trail.reset()
            self.one.clear()
            self.two.clear()
            return None
        if self.steady:
            self.learner.see(now[1], now[3], self.args.check_hitboxes)
        newest = now
        cam, players, launches, _, count = self.delayed(now, time.monotonic())
        if not (self.args.trail or self.args.di_lines):
            self.trail.reset()
        flying = [(port, l) for port, l in launches.items() if self.args.di_lines and port in self.args.di_ports
                  and (self.args.di_range or not l.ground)]
        # All of it is worked out for the point the game moves, at their feet, and drawn through the middle of the body.
        # How far up that is stays the same for as long as they are stunned: the body turns, which would shake the lines.
        self.lifts = {port: self.lifts.get(port, di.middle(l)) for port, l in launches.items()}
        flying = [(l, self.lifts[port]) for port, l in flying]
        self.lines = [(kind, [(x, y + up) for x, y in points], l.hitstun) for l, up in flying
                      for k, (kind, points) in enumerate(self.choices(l))]
        self.areas, self.plains = self.ranges(launches, count)
        self.marks = [((l.x, l.y + up), di.box(l)) for l, up in flying]
        self.stuns = []
        if self.args.stun or self.args.combo:
            for key, p, _, _, _, shield in players:
                left, kind = combo.stun(p, shield)
                if left:
                    self.stuns.append((key, p, left, kind))
        self.note_contacts(players)
        if not self.args.combo:
            self.verdicts, self.checking = {}, None
        elif self.pool is None:
            self.verdicts = self.judge(players, launches, self.settings())
        else:                                # on its own, so that it never holds up the heatmap
            if self.checking and self.checking.done():
                self.verdicts, self.checking = self.checking.result(), None
            if self.checking is None:
                self.checking = self.checker.submit(self.judge, players, launches, self.settings())
        if self.pool is None:
            self.drawn = self.render(players, launches, self.settings())
        else:
            # Worked out from the newest reading, so that it is ready by the time that frame is drawn.
            if self.job and self.job[1].done():
                self.ready.append((self.job[0], self.job[1].result()))
                self.job = None
            if self.job is None:
                self.job = newest[4], self.pool.submit(self.render, *newest[1:3], self.settings())
            while self.ready and not 0 < self.ready[0][0] - count <= EARLY:
                self.drawn = self.ready.popleft()[1]
        # The shape may be a few milliseconds old, but it is placed where the character is now.
        current = {port: p for port, p, *_ in players}
        self.view = (*cam.eye, *cam.interest, cam.fov, *((k, p.action.value, p.action_frame, p.position.x, p.position.y,
                                                          p.hitlag_left) for k, p in current.items()))
        self.one.update(current, count)
        self.two.update(current, count)
        shown = [(port, image, current[port], place)
                 for port, image, _, place in self.drawn if port in current]
        return (cam, shown) if shown else None


def make_widget(source, args, pid=None):
    from PySide6 import QtCore, QtGui, QtWidgets

    class Overlay(QtWidgets.QWidget):
        frame = None
        seen = None                        # last picture shape detected
        game_closed = False
        placed = None                      # last window rectangle reported
        painted = None                     # when it was last drawn, and what of
        looking, looked = None, 0.0        # screen grab in progress, and when it started
        watcher = concurrent.futures.ThreadPoolExecutor(1)

        def __init__(self):
            flags = (QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint
                     | QtCore.Qt.Tool | QtCore.Qt.WindowTransparentForInput)
            super().__init__(None, flags)
            self.sheet = None             # the see-through lines as last drawn: (what they were made from, picture, place)
            self.setAttribute(QtCore.Qt.WA_TranslucentBackground)

        def tick(self):
            try:
                self.frame = source.next()
            except RuntimeError:
                self.game_closed = True
                QtWidgets.QApplication.exit()          # quit() would close the settings window too
            # The game is read more often than it moves on, and drawing the same picture again takes time
            # from working out the next one. A few times a second anyway, for what fades or moves by itself.
            now, view = time.monotonic(), (source.view, source.drawn, self.frame is None)
            if self.painted is None or now - self.painted[0] > 0.03 or not (
                    view[0] == self.painted[1][0] and view[1] is self.painted[1][1] and view[2] == self.painted[1][2]):
                self.painted = now, view
                self.update()

        def follow(self):
            if args.rect:
                self.setGeometry(*window_rect(args.rect, args))
                return
            base = game_window_rect(pid, whole=args.cover == "window")
            if base and args.cover == "screen":
                base = screen_rect(base)
            if not base:
                if self.placed is None:
                    print("Dolphin's game window was not found yet.")
                    self.placed = ()
                return
            target = window_rect(base, args)
            if not move_window(int(self.winId()), target):
                return
            if target != self.placed:
                print(f"Game area {base}, overlay window {target} (x, y, width, height)")
                self.placed = target
            if args.auto_shape:
                self.check_shape(base)

        def check_shape(self, base):
            """Screen grabs are slow, so take one a second, away from the drawing thread."""
            if self.looking and self.looking.done():
                self.match_shape(self.looking.result())
                self.looking = None
            if self.looking is None and time.monotonic() - self.looked >= 1:
                self.looked = time.monotonic()
                self.looking = self.watcher.submit(grab_game, base, pid)

        def match_shape(self, pixels):
            shape = align.detect_shape(pixels)
            if shape and shape == self.seen:       # twice in a row, to skip odd frames
                args.picture_aspect = shape
            self.seen = shape

        def paintEvent(self, _):
            if args.show_frame:            # yellow: the overlay window itself
                edge = QtGui.QPainter(self)
                edge.setPen(QtGui.QPen(QtGui.QColor(255, 230, 0), 3))
                edge.drawRect(self.rect().adjusted(1, 1, -2, -2))
                edge.end()
            if self.frame is None:
                return
            cam, layers = self.frame
            x, y, pw, ph = adjust(fit(self.width(), self.height(), args.picture_aspect), args)
            camera_aspect = args.camera_aspect or view_aspect(cam)
            painter = QtGui.QPainter(self)
            if args.show_frame:            # where the overlay thinks the game picture is
                painter.setPen(QtGui.QPen(QtGui.QColor(0, 255, 0), 3))
                painter.drawRect(QtCore.QRectF(x, y, pw, ph).adjusted(1, 1, -2, -2))
            painter.setClipRect(QtCore.QRectF(x, y, pw, ph))
            painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            kept = source.trail.current(time.monotonic(), args.trail_keep) if args.trail else []
            for port, image, player, (left, top, w, h) in layers:
                if not image.size or args.trail_alone and kept:
                    continue
                pts = project(cam, corners(player), camera_aspect) * (pw, ph) + (x, y)
                src = QtGui.QPolygonF([QtCore.QPointF(*c)
                                       for c in ((0, 0), (w, 0), (w, h), (0, h))])
                dst = QtGui.QPolygonF([QtCore.QPointF(*c) for c in pts])
                transform = QtGui.QTransform()
                if not QtGui.QTransform.quadToQuad(src, dst, transform):
                    continue
                painter.setTransform(transform)
                high, wide = image.shape[:2]   # only the used part of the picture is sent
                painter.drawImage(QtCore.QPointF(left, top), QtGui.QImage(
                    image.data, wide, high, 4 * wide, QtGui.QImage.Format_RGBA8888))
            painter.resetTransform()           # key: which ports are being drawn
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            showing = [b for b in (source.one, source.two) if b.bubble]
            solid = common.ALPHA * args.bubble_opacity / 100
            painter.setOpacity(min(1.0, args.bubble_opacity / 100))       # the rings; the inside goes by `solid`
            for b in showing:
                for level, inner, outer, here in b.zones:
                    zone = QtGui.QPainterPath()                # odd-even, so the inside is left out
                    for points in (inner, outer):
                        if points is not None:
                            flat = project(cam, [(px, py, 0) for px, py in points], camera_aspect) * (pw, ph) + (x, y)
                            zone.addPolygon(QtGui.QPolygonF([QtCore.QPointF(*c) for c in flat]))
                            zone.closeSubpath()
                    tint = bubble.COLOURS[2 if level > 0 else 0 if level < 0 else 1]
                    strength = solid * (.45, .4, .7, 1)[abs(level)] / max(painter.opacity(), 0.01)
                    painter.fillPath(zone, QtGui.QColor(*tint, min(255, int(strength))))
                    if here:                                   # the shade means how much, so an edge says where they are
                        edge = zone, tint
                if any(here for *_, here in b.zones):
                    for colour, thick in (((0, 0, 0, 150), 6), (edge[1], 3)):
                        painter.setPen(QtGui.QPen(QtGui.QColor(*colour), thick))
                        painter.drawPath(edge[0])
                quick, typical, state = b.bubble
                # Two bubbles are told apart by port colour, one keeps red and amber.
                colours = (bubble.COLOURS if len(showing) == 1 else [common.PORT_COLOURS[b.port()]] * 2)
                paths = []
                for points in (quick, typical):
                    path = QtGui.QPainterPath()
                    if points is not None:
                        world = [(px, py, 0) for px, py in points]
                        flat = project(cam, world, camera_aspect) * (pw, ph) + (x, y)
                        path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(*c) for c in flat]))
                        path.closeSubpath()
                    paths.append(path)
                # Amber is only the band between the two; the part the opponent is in is stronger.
                for i, path in ((1, paths[1].subtracted(paths[0])), (0, paths[0])):
                    strength = solid * (7 if state == i else 3) / 10
                    if len(showing) == 2:
                        strength = solid * (5 if state == i else 2 if i == 0 else 1) / 10
                    strength /= max(painter.opacity(), 0.01)
                    painter.fillPath(path, QtGui.QColor(*colours[i], min(255, int(strength + 1e-6))))
                for i in (1, 0):
                    line = QtCore.Qt.DashLine if i == 1 and len(showing) == 2 else QtCore.Qt.SolidLine
                    for tint, thick in (((0, 0, 0, 150), 5), (colours[i], 2 + 2 * (state == i))):
                        painter.setPen(QtGui.QPen(QtGui.QColor(*tint), thick, line))
                        painter.drawPath(paths[i])
            place = lambda points, up=0.0: [QtCore.QPointF(*c) for c in project(
                cam, [(px, py + up, 0) for px, py in points], camera_aspect) * (pw, ph) + (x, y)]
            for b in showing if args.radius else ():
                for i, at_x, at_y, size in b.sizes:            # on the ring itself, kept inside the picture
                    font = QtGui.QFont(painter.font())
                    font.setBold(True)
                    font.setPixelSize(max(12, int(ph * 0.024)))
                    text = QtGui.QPainterPath()
                    text.addText(0, 0, font, f"{size:.0f} units")
                    box, (at,) = text.boundingRect(), place([(at_x, at_y)])
                    text.translate(at - box.center())
                    box = text.boundingRect().adjusted(-4, -4, 4, 4)
                    text.translate(max(x - box.left(), 0) + min(x + pw - box.right(), 0),
                                   max(y - box.top(), 0) + min(y + ph - box.bottom(), 0))
                    tint = bubble.COLOURS[i] if len(showing) == 1 else common.PORT_COLOURS[b.port()]
                    painter.strokePath(text, QtGui.QPen(QtGui.QColor(0, 0, 0), 5, QtCore.Qt.SolidLine,
                                                        QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                    painter.fillPath(text, QtGui.QColor(*(round(c + (255 - c) * .35) for c in tint)))

            painter.setOpacity(1)
            body = lambda combo_: trail.BODY if combo_ is None or combo_.lift is None else combo_.lift
            # Those of a combo first, one for each move (a drill's last kick), and not the one that is drawn anyway.
            ranges = [(hit.area, 0.45, body(done)) for done in kept if args.trail_range
                      for hit in {hit.number: hit for hit in done.hits}.values()
                      if hit.area and not any(hit.area is shown for shown, *_ in source.areas)]
            # Fainter once their DI is decided: under the path they took.
            ranges += [(area, 1 if still else 0.6, up) for area, still, up in source.areas]
            for area, strong, up in ranges if args.range_opacity else ():
                strong *= args.range_opacity / 100
                curves = [line for frame in di.ticks([0, *area.marks], args.di_step) for line in area.marks[frame]]
                parts = [*area.safe, *area.ko, *curves]
                flat, at = place([point for part in parts for point in part], up), 0      # all at once is much quicker
                shapes = QtGui.QPainterPath(), QtGui.QPainterPath(), QtGui.QPainterPath()
                for i, part in enumerate(parts):
                    which = 0 if i < len(area.safe) else 1 if i < len(area.safe) + len(area.ko) else 2
                    shapes[which].addPolygon(QtGui.QPolygonF(flat[at:at + len(part)]))
                    if which < 2:                          # odd-even, so that a hole stays one
                        shapes[which].closeSubpath()
                    at += len(part)
                # Gray stands for no port. The fill shows on dark stages, its darker edge on light ones.
                for shape, kind, fill, edge in zip(shapes, ("max", "ko"), (100, 70), ((62, 66, 78), common.DI_COLOURS["ko"])):
                    if not shape.isEmpty():
                        painter.setPen(QtGui.QPen(QtGui.QColor(*edge, min(255, int(200 * strong))), 1))
                        painter.setBrush(QtGui.QColor(*common.DI_COLOURS[kind], min(255, int(fill * strong))))
                        painter.drawPath(shape)
                painter.setBrush(QtCore.Qt.NoBrush)
                # The curves of a frame: light over dark, to stand out from the gray and from any stage.
                # Lines of one pixel are much quicker to draw than wider ones.
                for colour, dense, lower in (((20, 22, 30), 200, 1), ((250, 252, 255), 255, 0)):
                    painter.setPen(QtGui.QPen(QtGui.QColor(*colour, min(255, int(dense * strong))), 1))
                    painter.drawPath(shapes[2].translated(0, lower))
            # Drawn apart and laid over the game as one, when it is see-through: the pieces of a line overlap.
            screen, layer, fresh = painter, None, True
            layer_wanted = args.di_opacity < 100 and (kept or source.lines or source.marks)
            if layer_wanted:
                dense = self.devicePixelRatioF()
                # Only as large as what goes on it, as laying it over the game takes longest: room for the marks and words.
                hits = [hit for done in kept for hit in done.hits] + (source.trail.latest(args.di_ports) if args.di_lines else [])
                # The screen is drawn more often than the game moves: nothing new, no need to draw it all again.
                made_from = (cam, (x, y, pw, ph, dense, camera_aspect), source.lines, source.marks, source.plains, len(kept),
                             (args.di_lines, args.di_none, args.di_step, tuple(args.di_ports)),
                             [(hit, len(hit.path), len(hit.plain), hit.length, hit.stick, hit.strength, body(hit.combo))
                              for hit in hits])
                fresh = not self.sheet or self.sheet[0] != made_from
            if layer_wanted and not fresh:
                _, layer, corner_at = self.sheet
            elif layer_wanted:
                spots = [(px, py + body(hit.combo)) for hit in hits for px, py in (*hit.path, *hit.plain)]
                spots += [(px, py + up) for _, points, _, up in source.plains for px, py in points]
                spots += [spot for _, points, _ in source.lines for spot in points]
                spots += [spot for at, ecb in source.marks for spot in (at, *ecb)]
                flat = place(spots or [(0.0, 0.0)])
                room, words = 30 + ph * 0.05, ph * 0.8 if hits else 0
                left, top = (max(min(v) - room, 0) for v in ([p.x() - x for p in flat], [p.y() - y for p in flat]))
                right = min(max(p.x() for p in flat) - x + room + words, pw)
                under = min(max(p.y() for p in flat) - y + room + words / 2, ph)
                left = int((x + left) * dense) / dense - x                                # whole pixels, or it would blur
                top = int((y + top) * dense) / dense - y
                layer = QtGui.QImage(max(int((right - left) * dense) + 1, 1), max(int((under - top) * dense) + 1, 1),
                                     QtGui.QImage.Format_ARGB32_Premultiplied)
                layer.setDevicePixelRatio(dense)
                layer.fill(0)
                painter = QtGui.QPainter(layer)
                painter.setRenderHint(QtGui.QPainter.Antialiasing)
                painter.setFont(screen.font())
                painter.translate(-x - left, -y - top)
                corner_at = QtCore.QPointF(x + left, y + top)
                self.sheet = made_from, layer, corner_at

            def graded(line, kind, left):
                """A line whose colour follows the stun left at each point."""
                painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 190), 6, QtCore.Qt.SolidLine,
                                          QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                painter.drawPolyline(QtGui.QPolygonF(line))
                for i in range(1, len(line)):
                    colour = QtGui.QColor(*common.path_colour(kind, left[i]))
                    painter.setPen(QtGui.QPen(colour, 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                    painter.drawLine(line[i - 1], line[i])

            def stick_gate(dot, hit):
                """A small picture of the stick as the victim held it for their DI."""
                size = max(9.0, ph * 0.02)
                middle = dot - QtCore.QPointF(size * 1.7, -size * 0.6)
                knob = middle + QtCore.QPointF(hit.stick[0], -hit.stick[1]) * size
                painter.setBrush(QtGui.QColor(12, 14, 20, 215))
                painter.setPen(QtGui.QPen(QtGui.QColor(235, 235, 235), 1.5))
                painter.drawEllipse(middle, size, size)
                painter.setPen(QtGui.QPen(QtGui.QColor(*common.DI_COLOURS["stick"]), 3,
                                          QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                painter.drawLine(middle, knob)
                painter.setBrush(QtGui.QColor(*common.DI_COLOURS["stick"]))
                painter.setPen(QtCore.Qt.NoPen)
                painter.drawEllipse(knob, size * 0.3, size * 0.3)
                painter.setBrush(QtCore.Qt.NoBrush)

            def tag(dot, words, taken):
                """Words beside a point, moved down clear of the ones already there."""
                font = QtGui.QFont(painter.font())
                font.setBold(True)
                font.setPixelSize(max(11, int(ph * 0.022)))
                text = QtGui.QPainterPath()
                text.addText(dot + QtCore.QPointF(9, font.pixelSize() * 1.3), font, words)
                while any(text.boundingRect().intersects(other) for other in taken):
                    text.translate(0, font.pixelSize() * 0.4)
                taken.append(text.boundingRect().adjusted(-3, -3, 3, 3))
                painter.strokePath(text, QtGui.QPen(QtGui.QColor(0, 0, 0), 4))
                painter.fillPath(text, QtGui.QColor(255, 255, 255))

            if fresh:
                for done in kept:
                    for hit in done.hits:           # where they really went, over where no DI would have led
                        if args.di_none and len(hit.plain) > 1:
                            line = QtGui.QPolygonF(place(hit.plain, body(done)))
                            painter.setPen(QtGui.QPen(QtGui.QColor(*common.DI_COLOURS["none"], 110), 1.5, QtCore.Qt.DashLine))
                            painter.drawPolyline(line)
                        if len(hit.path) > 1:
                            full = hit.length or next((v for v in hit.left if v), 0)      # still in hitlag
                            graded(place(hit.path, body(done)), "path", [full if v is None else v for v in hit.left])
                    final, taken = {hit.number: hit for hit in done.hits}, []      # a drill's last kick decides
                    for hit in done.hits:
                        painter.setBrush(QtGui.QColor(255, 255, 255))
                        painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 2))
                        dot, = place(hit.path[:1], body(done))
                        painter.drawEllipse(dot, 4, 4)
                        painter.setBrush(QtCore.Qt.NoBrush)
                        if hit is final[hit.number]:
                            words = f"{hit.number} {hit.name}"
                            if hit.stick is not None:
                                stick_gate(dot, hit)
                                words += f", {trail.di_words(hit)}"
                            tag(dot, words, taken)
                drawn = {key[0] for key, v in source.trail.victims.items() if v.combo in kept}      # by their combo
                for port, points, ko, up in source.plains:
                    if port not in drawn:
                        tint = common.DI_COLOURS["ko" if ko else "none"]
                        painter.setPen(QtGui.QPen(QtGui.QColor(*tint, 170), 1.5, QtCore.Qt.DashLine))
                        painter.drawPolyline(QtGui.QPolygonF(place(points, up)))
                for kind, points, stun in source.lines:
                    line, left = place(points), [max(stun - i, 0) for i in range(len(points))]
                    graded(line, kind, left)
                    for colour, thick in (((0, 0, 0), 5), (common.path_colour(kind, left[-1]), 2)):
                        painter.setPen(QtGui.QPen(QtGui.QColor(*colour), thick))
                        painter.drawEllipse(line[-1], 3, 3)                 # where hitstun ends
                    for i in di.ticks(points, args.di_step):
                        at, before = line[i], line[i - 1]
                        dx, dy = at.x() - before.x(), at.y() - before.y()
                        size = max((dx * dx + dy * dy) ** 0.5, 1e-6)
                        across = QtCore.QPointF(-dy / size * 6, dx / size * 6)
                        for colour, thick in (((0, 0, 0), 4), (common.path_colour(kind, left[i]), 2)):
                            painter.setPen(QtGui.QPen(QtGui.QColor(*colour), thick))
                            painter.drawLine(at - across, at + across)
                        text = at + QtCore.QPointF(5, -5)
                        painter.setPen(QtGui.QColor(0, 0, 0))
                        painter.drawText(text + QtCore.QPointF(1, 1), str(i))
                        painter.setPen(QtGui.QColor(*common.DI_COLOURS[kind]))
                        painter.drawText(text, str(i))
                for spot, ecb in source.marks:      # on top: the ECB, and where the lines start
                    world = [(px, py, 0) for px, py in ecb + [spot]]
                    flat = project(cam, world, camera_aspect) * (pw, ph) + (x, y)
                    *corner, dot = [QtCore.QPointF(*c) for c in flat]
                    painter.setBrush(QtCore.Qt.NoBrush)
                    for colour, thick in (((0, 0, 0), 4), (common.ECB_COLOUR, 2)):
                        painter.setPen(QtGui.QPen(QtGui.QColor(*colour), thick))
                        painter.drawPolygon(QtGui.QPolygonF(corner))
                    painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 2))
                    painter.setBrush(QtGui.QColor(255, 255, 255))
                    painter.drawEllipse(dot, 4.5, 4.5)
                    painter.setBrush(QtCore.Qt.NoBrush)
                if args.di_lines:                   # the DI on the hit they are flying from
                    shown = [hit for done in kept for hit in done.hits]
                    for hit in source.trail.latest(args.di_ports):
                        if hit.stick is not None and hit not in shown:
                            dot, = place(hit.path[:1], body(hit.combo))
                            stick_gate(dot, hit)
                            tag(dot, trail.di_words(hit), [])
            if layer:
                if fresh:
                    painter.end()
                painter = screen
                painter.setOpacity(args.di_opacity / 100)
                painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, False)      # it fits the pixels: a plain copy
                painter.drawImage(corner_at, layer)
                painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                painter.setOpacity(1)
            def sign(player, rows):
                """Lines of (text, size, colour) on a dark panel above a character's head."""
                spot = [(player.position.x, player.position.y + 19, 0)]
                at = QtCore.QPointF(*(project(cam, spot, camera_aspect) * (pw, ph) + (x, y))[0])
                bottom, texts, back = at.y(), [], QtCore.QRectF()
                for text, size, tint in reversed(rows):           # upwards from just above the head
                    font = QtGui.QFont(painter.font())
                    font.setBold(True)
                    font.setPixelSize(max(12, int(ph * size)))
                    wide = QtGui.QFontMetricsF(font).horizontalAdvance(text)
                    shape = QtGui.QPainterPath()
                    shape.addText(QtCore.QPointF(at.x() - wide / 2, bottom), font, text)
                    texts.append((shape, tint))
                    back = back.united(shape.boundingRect())
                    bottom -= font.pixelSize() * 1.1
                if texts:                    # a dark panel, so the game's own player marker does not show through
                    pad = max(5.0, ph * 0.01)
                    panel = QtGui.QPainterPath()
                    panel.addRoundedRect(back.adjusted(-pad * 1.4, -pad, pad * 1.4, pad), pad, pad)
                    painter.fillPath(panel, QtGui.QColor(12, 14, 20, 215))
                for shape, tint in texts:
                    painter.strokePath(shape, QtGui.QPen(QtGui.QColor(0, 0, 0), 4))
                    painter.fillPath(shape, QtGui.QColor(*tint))
            for key, player, left, kind in source.stuns:
                verdict, words = source.verdicts.get(key, (None, "")) if args.combo else (None, "")
                caption = "SHIELDSTUN REMAINING" if kind == "shield" else "STUN REMAINING"
                white = (255, 255, 255)
                number = combo.COLOURS[verdict] if words else white
                rows = [(f"{left}f", 0.05, number), (caption, 0.02, white)] if args.stun else []
                if words:
                    rows.append((f"Follow-up: {words}", 0.026, combo.COLOURS[verdict]))
                sign(player, rows)
            for b in (source.one, source.two):
                if b.flash:
                    words, tint = b.flash
                    sign(b.me, [(words, 0.03, tuple(min(255, c + 60) for c in tint))])
            on = {b.port(): b for b in showing}
            named = [l for l in layers if l[0][0] in args.ports or l[0][0] in on]
            for row, ((port, _), _, player, _) in enumerate(named):
                text, tint = f"P{port} {player.character.name}", common.PORT_COLOURS[port]
                if args.display != "bubble" and port in args.ports:
                    text += f"  {args.window}f"
                if port in on and on[port].bubble[2] is not None:
                    b, state = on[port], on[port].bubble[2]
                    text += "" if b.player == bubble.ME or b.kind == "time" else f" ({b.player})"
                    text += f"  {bubble.label(b.kind, state, b.bubble[1] is not None)}"
                    tint = tint if len(on) > 1 else bubble.COLOURS[state]
                at = QtCore.QPointF(x + 10, y + 22 + 18 * row)
                painter.setPen(QtGui.QColor(0, 0, 0))
                painter.drawText(at + QtCore.QPointF(1, 1), text)
                painter.setPen(QtGui.QColor(*tint))
                painter.drawText(at, text)
            notes = [f"P{b.port()}: {note}" if len(showing) > 1 else note
                     for b in (source.one, source.two) for note in b.notes]
            if source.overlapping is not None and args.region != "all" and args.display != "bubble":
                some, none = (("Both can hit here", "No overlap") if args.region == "overlap" else
                              ("Only one can hit here", "Nothing only one can hit"))
                notes.insert(0, f"{some if source.overlapping else none} within {args.window}f")
            for row, text in enumerate(notes, len(named)):
                at = QtCore.QPointF(x + 10, y + 26 + 18 * row)
                painter.setPen(QtGui.QColor(0, 0, 0))
                painter.drawText(at + QtCore.QPointF(1, 1), text)
                painter.setPen(QtGui.QColor(255, 255, 255))
                painter.drawText(at, text)
            mixes = [b.mix for b in (source.one, source.two) if b.mix]
            if mixes:
                self.play_style(painter, mixes, x + 10, y + 26 + 18 * (len(named) + len(notes)))

        def play_style(self, painter, mixes, left, top):
            """A small table: each style's share this game, with a tick at the usual share."""
            names, bar, row = 114, 92, 17
            block = names + bar + 88
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor(12, 14, 20, 200))
            painter.drawRoundedRect(QtCore.QRectF(left - 4, top - 10, block + 8, len(mixes) * (row * 6 + 10) + 4), 6, 6)
            painter.setBrush(QtCore.Qt.NoBrush)
            most = max([0.5] + [v for share, _, usual, _ in mixes for v in (*share.values(), *usual.values())])
            for share, n, usual, who in mixes:
                painter.setPen(QtGui.QColor(255, 255, 255))
                painter.drawText(QtCore.QPointF(left + 2, top + 5), f"{who}: {n} attack{'' if n == 1 else 's'}")
                painter.setPen(QtGui.QColor(170, 176, 190))
                painter.drawText(QtCore.QPointF(left + names + bar + 6, top + 5), "now")
                if usual:
                    painter.drawText(QtCore.QPointF(left + names + bar + 44, top + 5), "usual")
                for i, kind in enumerate(styles.STYLES, 1):
                    y0, begin = top + 5 + row * i, left + names
                    colour = QtGui.QColor(*styles.COLOURS[kind])
                    painter.fillRect(QtCore.QRectF(left + 2, y0 - 9, 9, 9), colour)
                    painter.setPen(QtGui.QColor(255, 255, 255))
                    painter.drawText(QtCore.QPointF(left + 16, y0), styles.NAMES[kind])
                    painter.fillRect(QtCore.QRectF(begin, y0 - 9, bar, 9), QtGui.QColor(255, 255, 255, 26))
                    painter.fillRect(QtCore.QRectF(begin, y0 - 9, bar * share[kind] / most, 9), colour)
                    painter.drawText(QtCore.QPointF(begin + bar + 6, y0), f"{share[kind]:.0%}" if n else "–")
                    if kind in usual:
                        painter.fillRect(QtCore.QRectF(begin + bar * usual[kind] / most - 1, y0 - 11, 2, 13),
                                         QtGui.QColor(255, 255, 255))
                        painter.setPen(QtGui.QColor(170, 176, 190))
                        painter.drawText(QtCore.QPointF(begin + bar + 44, y0), f"{usual[kind]:.0%}")
                top += row * 6 + 10

    return Overlay()


def parse(argv=None, start=None):
    """start: settings to begin with instead of the usual ones, from a preset. Options given still win."""
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"Bubble Theory v{common.VERSION}")
    ap.add_argument("--self-test", metavar="FILE", help=argparse.SUPPRESS)
    ap.add_argument("--check", action="store_true", help="print readings instead of drawing")
    common.add_arguments(ap)
    ap.add_argument("--no-panel", action="store_true", help="do not show the settings window")
    ap.add_argument("--delay", type=int, default=1, help="frames to lag, to match the picture")
    ap.add_argument("--alpha", type=int, default=round(common.ALPHA * common.USUAL["alpha"] / 100), help="opacity of the heatmap, 0-255")
    ap.add_argument("--picture-aspect", type=float,
                    help="shape of the game picture (default: detected from the window)")
    ap.add_argument("--camera-aspect", type=float, help="set 1.2173 if you stretch to 4:3")
    ap.add_argument("--scale", type=float, default=1.0, help="resize the drawing, e.g. 1.05")
    ap.add_argument("--stretch", type=float, default=1.0, help="widen or narrow the drawing only")
    ap.add_argument("--shift-x", type=float, default=0.0, help="move right, percent of width")
    ap.add_argument("--shift-y", type=float, default=0.0, help="move down, percent of height")
    ap.add_argument("--show-frame", action="store_true", help="outline the assumed game picture")
    ap.add_argument("--cover", choices=("game", "window", "screen"), default="game",
                    help="follow the game picture, Dolphin's whole window with its bars, or the whole monitor")
    ap.add_argument("--window-width", type=float, default=100, help="overlay width, percent")
    ap.add_argument("--window-height", type=float, default=100, help="overlay height, percent")
    ap.add_argument("--window-x", type=int, default=0, help="move the overlay right, pixels")
    ap.add_argument("--window-y", type=int, default=0, help="move the overlay down, pixels")
    ap.add_argument("--rect", type=lambda s: [int(v) for v in s.split(",")],
                    help="x,y,width,height of the game picture (needed outside Windows)")
    if start:
        ap.set_defaults(**start)
    args = ap.parse_args(argv)
    if args.window < 1 or args.window > 60 or not 0.15 <= args.cell <= 3:
        ap.error("--window must be 1-60 and --cell 0.15-3")
    if not (0 <= args.di_opacity <= 100 and 0 <= args.range_opacity <= 200 and 0 <= args.bubble_opacity <= 200):
        ap.error("--di-opacity must be 0-100, --range-opacity and --bubble-opacity 0-200")
    if not 0 <= args.di_step <= 60:
        ap.error("--di-step must be 0-60")
    if not 0.1 <= args.outline_cell <= 3:
        ap.error("--outline-cell must be 0.1-3")
    if not (1 <= args.outline_width <= 12 and 0.3 <= args.scale <= 3 and 0.3 <= args.stretch <= 3):
        ap.error("--outline-width must be 1-12, --scale and --stretch 0.3-3")
    if not all(25 <= v <= 300 for v in (args.window_width, args.window_height)):
        ap.error("--window-width and --window-height must be 25-300")
    known = bubble.players()                   # measured from replays, if any were analyzed
    args.player = next((k for k in known if k.upper() == args.player.upper()), None)
    if args.player is None:
        ap.error("--player must be one of: " + ", ".join(known)
                 + ". Analyze Replays in the settings adds someone.")
    if args.player2 is None:                   # whoever else has been measured, if anyone
        args.player2 = next((k for k in known if k != args.player), args.player)
    found = next((k for k in known if k.upper() == args.player2.upper()), None)
    if found is None:
        ap.error("--player2 must be one of: " + ", ".join(known))
    args.player2 = found
    if not (1 <= args.react_first <= 60 and 1 <= args.react <= 60):
        ap.error("--react-first and --react must be 1-60")
    args.react_first = min(args.react_first, args.react)
    args.auto_shape = args.picture_aspect is None
    args.picture_aspect = args.picture_aspect or 73 / 60
    args.choices = {a.dest: a.choices for a in ap._actions if a.choices}
    args.choices["player"] = args.choices["player2"] = list(known)
    args.usual = presets.current(args) if argv == [] and not start else parse([]).usual
    return args


def parse_with_preset(argv=None):
    """The options, on top of the preset that was chosen last."""
    args, data = parse(argv), presets.read()
    values = data["presets"].get(data["chosen"])
    return parse(argv, presets.usable(values, args)) if values else args


def g_values(game, port):
    s = game.stats_at(game.fighter(port))
    return (f"dash {s.dash:.2f} jumpsquat {s.squat} full/short hop {s.full_vy:.2f}/{s.hop_vy:.2f} "
            f"gravity {s.gravity:.3f} fastfall {s.fast_fall:.2f} landing {s.land}")


def check(game, args, pid):
    while True:
        if sys.platform == "win32":
            r = game_window_rect(pid)
            if r:
                shape = align.detect_shape(grab_game(r, pid))
                print(f"window x,y,w,h {r} picture shape {shape and round(shape, 3)}")
            else:
                print("game window not found")
        mode = game.mode()
        print(f"mode {mode:#04x} ({memory.OFFLINE_MODES.get(mode, 'blocked')})")
        if mode in memory.OFFLINE_MODES:
            cam = game.camera()
            print("  camera", cam and tuple(np.round(cam.eye, 1)), "fov", cam and round(cam.fov, 1))
            for port in (1, 2, 3, 4):
                p = game.player(port)
                if p:
                    print(f"  P{port} {p.character.name} {p.action.name} frame {p.action_frame} "
                          f"x {p.position.x:.1f} y {p.position.y:.1f} "
                          f"{'right' if p.facing else 'left'} "
                          f"{'ground' if p.on_ground else 'air'} jumps {p.jumps_left} "
                          f"{p.percent:.0f}%")
                    print("     ", g_values(game, port))
        time.sleep(1)


def self_test(out):
    """Exercise every part a packaged copy needs, without a game. Used by the build."""
    from PySide6 import QtWidgets
    import dolphin_memory_engine as dme
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    args = parse([])
    panel.make_panel(args, app.quit).close()
    fox = melee.PlayerState(character=melee.Character.FOX, action=melee.Action.STANDING, action_frame=1,
                            position=melee.gamestate.Position(0, 0), on_ground=True, jumps_left=1, facing=True)
    grid, grabs = reach.compute(fox, 7, cell=common.cell(args), split_grabs=True)
    image, *_ = common.heat_rgba(grid, 7, args.contrast, 1, args.alpha, args.show, 1, grabs, common.detail(args),
                                 crop_only=True)
    parts = {"heatmap": bool(image.any()), "panel": True, "memory reader": not dme.is_hooked(),
             "replay analyzer": analyzer_works()}
    from PIL import ImageGrab                                          # used to find the picture's shape
    parts["screen"] = callable(ImageGrab.grab)
    if sys.platform == "win32":
        parts["window finder"], parts["picture shape"] = try_window_finding()
    with open(out, "w", encoding="utf-8") as f:
        f.write(f"Bubble Theory v{common.VERSION}: " + ", ".join(f"{k} {'ok' if v else 'FAILED'}"
                                                                for k, v in parts.items()) + "\n")
    return all(parts.values())


def main():
    args = parse_with_preset()
    if sys.platform == "win32":
        use_real_pixels()
    if args.self_test:
        raise SystemExit(0 if self_test(args.self_test) else 1)
    if sys.platform != "win32" and not (args.rect or args.check):
        raise SystemExit("Outside Windows, pass --rect x,y,width,height")
    print(f"Bubble Theory v{common.VERSION}")
    if args.check:
        pid, game = connect()
        try:
            check(game, args, pid)
        except KeyboardInterrupt:
            pass
        finally:
            unhook()
        return
    from PySide6 import QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    app.setWindowIcon(QtGui.QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), "packaging", "overlay.png")))
    app.setQuitOnLastWindowClosed(False)       # its windows close and open again between games
    title, again, controls = f"Bubble Theory v{common.VERSION}", False, None

    def saved():
        """New results from replays: use them at once, and offer any new player."""
        new_results(args)
        if controls:
            controls.refill()

    tool = analyzer.Tool(saved)
    try:
        while True:                            # the settings, and their window, stay from one game to the next
            found = (waiting.wait_for_next(connect, controls) if again and controls else
                     waiting.wait_for_game(connect, title, at_once=not again, tool=tool.open))
            if not found:
                break
            if not args.no_panel and controls is None:
                controls = panel.make_panel(args, app.exit, tool.open)
                controls.show()
            pid, game = found
            try:
                again = run(game, args, pid, tool)
            except KeyboardInterrupt:
                again = False
            finally:
                tool.playing(False)
                unhook()
            if not again:
                break
            print("The game closed. Waiting for the next one.")
    finally:
        tool.close()
        if controls:
            import shiboken6
            controls.hide()
            shiboken6.delete(controls)         # on this thread, not whichever cleans up first
    print("Closed.")


def unhook():
    import dolphin_memory_engine as dme
    dme.un_hook()


def analyzer_works():
    """Whether replays can be read, by other processes. A damaged one has to be told apart, not end it."""
    import tempfile
    import analyze
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "Game_20260101T000000.slp"), "wb") as f:
            f.write(b"not a replay")
        args = analyze.parser().parse_args([folder, "--code", "ABCD#123"])
        work, told = analyzer.Work(args), []
        for signal_ in (work.said, work.failed):
            signal_.connect(told.append)
        end = time.monotonic() + 90
        while work.timer.isActive() and time.monotonic() < end:
            work.listen()
            time.sleep(.05)
        if work.timer.isActive():
            work.stop()
            work.finish()
    works = any("1 unreadable" in t for t in told)
    if not works:
        print("Replay analyzer:", told)
    return works


def new_results(args):
    """Replays were analyzed: every bubble loads again, and there may be more players to choose from."""
    args.loaded = getattr(args, "loaded", 0) + 1
    args.choices["player"] = args.choices["player2"] = list(bubble.players())


def match_on(game, before):
    """(whether a match is being played, the game's frame count). Online too: nothing is drawn, only counted."""
    try:
        count = game.frames()
        return count != before and any(game.fighter(port) for port in (1, 2, 3, 4)), count
    except (RuntimeError, OSError):
        return False, before


def run(game, args, pid, tool=None):
    """Show the overlay until the settings window or the game closes. Returns whether it was the game."""
    import shiboken6
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    source = Source(game, args, background=True)
    widget = make_widget(source, args, pid)
    widget.show()
    widget.follow()
    for interval, fn in ((8, widget.tick), (300, widget.follow)):
        timer = QtCore.QTimer(widget)
        timer.setTimerType(QtCore.Qt.PreciseTimer)
        timer.timeout.connect(fn)
        timer.start(interval)
    if tool:
        seen = [None]

        def look():
            on, seen[0] = match_on(game, seen[0])
            tool.playing(on)
        timer = QtCore.QTimer(widget)
        timer.timeout.connect(look)
        timer.start(500)
    # Ask Qt to stop on Ctrl+C. The frequent timer above lets Python notice the signal.
    previous = signal.signal(signal.SIGINT, lambda *_: app.exit())
    try:
        app.exec()
    finally:
        signal.signal(signal.SIGINT, previous)
        widget.close()
        source.close()
        closed = widget.game_closed
        shiboken6.delete(widget)               # on this thread, not whichever cleans up first
    return closed


if __name__ == "__main__":
    if sys.stderr is not None:
        main()
    else:                                      # the standalone program has no console to print to
        try:
            main()
        except SystemExit as e:
            if isinstance(e.code, str):
                waiting.report(e, "Bubble Theory")
            raise SystemExit(0 if e.code is None else e.code if isinstance(e.code, int) else 1)
        except Exception as e:
            waiting.report(e, "Bubble Theory")
            raise SystemExit(1)
