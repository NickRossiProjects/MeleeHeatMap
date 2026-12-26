"""Tests with fake game memory. They cannot show that the addresses are right in a real game."""
import os
import struct

import melee
import numpy as np
import pytest

import common
import di
import memory
import moves
import overlay
import panel
import presets
import lasers
import reach
import stats


def fake(mode=0x02, fighters=((1, melee.Character.FOX, 10.0),), action=14):
    ram = bytearray(0x1800000)

    def put(a, fmt, *v):
        struct.pack_into(">" + fmt, ram, a - 0x80000000, *v)

    put(memory.SCENE, "B", mode)
    put(memory.CAMERA, "I", 0x80700000)
    put(memory.CAMERA + 0x14, "3f", 0, 10, 0)
    put(memory.CAMERA + 0x2C, "3f", 0, 10, 200)
    put(memory.CAMERA + 0x44, "f", 30)
    for port, char, x in fighters:
        gobj, fp = 0x80500000 + port * 0x100, 0x80600000 + port * 0x4000
        put(memory.SLOTS + memory.SLOT_SIZE * (port - 1) + 0xB0, "I", gobj)
        put(gobj + 0x2C, "I", fp)
        put(fp, "I", gobj)
        put(fp + 4, "I", char.value)
        put(fp + 0x10, "I", action)
        put(fp + 0x2C, "f", 1.0)
        put(fp + 0xB0, "2f", x, 0.0)
        put(fp + 0x2340, "f", 82.0)     # leftover value that must be ignored when not damaged
        s = stats.FALLBACK[char]
        for name, offset in memory.ATTRIBUTES.items():
            value = getattr(s, name)
            put(fp + offset, "I" if name == "max_jumps" else "f", value)
    return memory.Melee(lambda a, n: bytes(ram[a - 0x80000000:a - 0x80000000 + n]))


def player(char, action=14, ground=True, x=0.0, y=0.0, **kw):
    values = dict(character=char, action=melee.Action(action), action_frame=1,
                  position=melee.gamestate.Position(x, y), on_ground=ground,
                  jumps_left=1, facing=True)
    values.update(kw)
    return melee.PlayerState(**values)


def area(p, window=25, **kw):
    return int((reach.compute(p, window, **kw) <= window).sum())


def test_reads_fighter_and_stats():
    game = fake()
    p = game.player(1)
    assert (p.character, p.position.x, p.facing, p.on_ground) == (melee.Character.FOX, 10, True, True)
    assert p.hitstun_frames_left == 0 and p.jumps_left == 2
    s = game.stats_at(game.fighter(1))
    assert s.squat == 3 and s.full_vy == pytest.approx(3.68)
    assert game.player(2) is None


@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_every_character(char):
    assert area(player(char)) > area(player(char), enabled=()) > 0
    assert area(player(char, 29, False, y=30)) > 0
    for chain in moves.SPECIALS[char]["ground"] + moves.SPECIALS[char]["air"]:
        assert reach.chain_arrays(char, tuple(chain)) is not None, chain


@pytest.mark.parametrize("option, state", [
    ("dash", {}), ("wavedash", {}), ("specials", {}), ("doublejump", {}),
    ("fastfall", dict(action=29, ground=False, y=80, speed_y_self=-0.1, jumps_left=0)),
    ("platformdrop", dict(y=27.2)), ("ledge", dict(action=253, ground=False, x=-88, y=-10,
                                                    off_stage=True)),
])
def test_disabling_an_option_shrinks_reach(option, state):
    p = player(melee.Character.FOX, **state)
    with_it = reach.compute(p, 25)
    without = reach.compute(p, 25, enabled=reach.ALL - {option})
    assert not np.array_equal(with_it, without)


def test_shield_and_landing_lag_delay_attacks():
    fox = melee.Character.FOX
    for state, option in ((dict(action=179), "shield"), (dict(action=74), "landinglag")):
        p = player(fox, **state)
        assert area(p, 12) < area(p, 12, enabled=reach.ALL - {option})


def test_modes_and_ports():
    two = ((1, melee.Character.FOX, -20.0), (3, melee.Character.MARTH, 20.0))
    args = overlay.parse([])
    assert overlay.Source(fake(mode=0x08, fighters=two), args).next() is None
    assert [l[0] for l in overlay.Source(fake(fighters=two), args).next()[1]] == [(1, 0), (3, 0)]
    only = overlay.parse(["--ports", "3"])
    assert [l[0] for l in overlay.Source(fake(fighters=two), only).next()[1]] == [(3, 0)]


def test_contrast_styles():
    first_last = {}
    for style in ("normal", "high", "bands"):
        lut = common.colour_table(20, style).astype(int)
        first_last[style] = np.abs(lut[1] - lut[20]).sum()
        assert lut[0, 3] == 0 and lut[21, 3] == 0
    assert first_last["high"] > first_last["normal"]
    assert len({tuple(c) for c in common.colour_table(20, "bands")[1:21]}) == 4


def test_projection():
    cam = fake().camera()
    mid, right, up = overlay.project(cam, [(0, 10, 0), (10, 10, 0), (0, 20, 0)], 1.2173)
    assert np.allclose(mid, (0.5, 0.5))
    assert right[0] > 0.5 and np.isclose(up[1], 0.5 - 10 / (200 * np.tan(np.radians(15))) / 2)


@pytest.mark.parametrize("style", ["normal", "high", "bands", "border"])
def test_widget_draws_at_the_right_place(style):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--delay", "0", "--contrast", style])
    game = fake(fighters=((1, melee.Character.FOX, -30.0), (2, melee.Character.MARTH, 30.0)))
    source = overlay.Source(game, args)
    w = overlay.make_widget(source, args)
    w.resize(730, 600)
    w.frame = source.next()
    img = QtGui.QImage(730, 600, QtGui.QImage.Format_ARGB32)
    img.fill(0)
    w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
    img.save(f"/tmp/claude-0/overlay_{style}.png")
    for x in (-27, 33):
        at = overlay.project(w.frame[0], [(x, 8, 0)], args.picture_aspect)[0] * (730, 600)
        assert img.pixelColor(int(at[0]), int(at[1])).alpha() > 0
    assert img.pixelColor(5, 595).alpha() == 0


def test_panel_changes_apply_live():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6 import QtWidgets
    import panel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    two = ((1, melee.Character.FOX, -20.0), (2, melee.Character.MARTH, 20.0))
    args = overlay.parse(["--delay", "0"])
    source = overlay.Source(fake(fighters=two), args)
    controls = panel.make_panel(args, lambda: None)
    find = lambda kind, name: controls.findChild(kind, name)
    before = source.next()[1][0][1].copy()
    find(QtWidgets.QSpinBox, "window").setValue(35)
    assert args.window == 35 and not np.array_equal(source.next()[1][0][1], before)
    find(QtWidgets.QCheckBox, "dash").setChecked(False)
    assert "dash" not in common.enabled(args)
    find(QtWidgets.QCheckBox, "port1").setChecked(False)
    assert [layer[0] for layer in source.next()[1]] == [(2, 0)]
    find(QtWidgets.QCheckBox, "port2").setChecked(False)
    assert source.next() is None
    find(QtWidgets.QSpinBox, "delay").setValue(3)
    assert args.delay == 3


@pytest.mark.parametrize("window", [(1600, 900), (800, 800), (730, 600)])
@pytest.mark.parametrize("shape", [73 / 60, 4 / 3, 16 / 9])
def test_picture_shape_is_detected(window, shape):
    import align
    width, height = window
    x, y, w, h = (int(round(v)) for v in overlay.fit(width, height, shape))
    pixels = np.zeros((height, width, 3), np.uint8)
    pixels[y:y + h, x:x + w] = 90
    assert align.detect_shape(pixels) == shape
    pixels[y:y + h, x:x + w // 3] = 0          # part dark or covered: do not guess
    assert align.detect_shape(pixels) is None


def test_contrast_high_has_no_white():
    for port in (None, 1, 2, 3, 4):
        lut = common.colour_table(20, "high", port)[1:8, :3].astype(int)     # earliest frames
        assert lut.min(axis=1).max() < 120


def test_strong_border_is_bright_inside_and_black_outside():
    grid = np.full((60, 60), reach.NEVER, np.uint16)
    grid[20:40, 20:40] = 3
    for port, show in ((None, "both"), (1, "fill"), (2, "outline"), (4, "both")):
        img = common.heat_rgba(grid, 7, "border", port, 110, show, 1).astype(int)
        assert img[30, 19, :3].max() == 0 and img[30, 19, 3] == 255 and not img[30, 18].any()
        assert img[30, 20, :3].max() > 200 and img[30, 20, :3].mean() > 100 and img[30, 20, 3] == 255
        cropped, x, y, *_ = common.heat_rgba(grid, 7, "border", port, 110, show, 1, crop_only=True)
        assert (cropped == img[y:y + cropped.shape[0], x:x + cropped.shape[1]]).all()
        assert (cropped[..., 3] > 0).sum() == (img[..., 3] > 0).sum()              # the dark edge is not cut off


def test_soft_outline_only_blends_the_edge():
    y, x = np.mgrid[:120, :120]
    away = np.hypot(x - 60, y - 60)
    grid = np.where(away <= 40, 3, reach.NEVER).astype(np.uint16)
    for style in ("normal", "border"):
        for port in (None, 2):
            hard, soft = (common.heat_rgba(grid, 11, style, port, 110, "both", 2, soft=s)[::-1].astype(int) for s in (False, True))
            far = (away < 35) | (away > 46)
            assert (hard[far] == soft[far]).all()                        # the fill keeps its colour, and nothing spills out
            ring = np.abs(away - 39.2) < .4
            assert np.abs(hard[ring] - soft[ring]).mean() < 45           # the line keeps its colour and strength
            opacity = lambda img: img[..., 3].sum()
            assert abs(opacity(soft) - opacity(hard)) < .02 * opacity(hard)
            steps = len(np.unique(soft[(away > 38) & (away < 45), 3]))
            assert steps > 10 > len(np.unique(hard[(away > 38) & (away < 45), 3]))
    assert [common.soft(w) for w in (7, 10, 11, 12, 13, 20)] == [False, False, True, True, False, False]


def test_circles_drawn_together_look_like_circles_drawn_one_by_one():
    import cv2
    rng = np.random.default_rng(5)
    canvas = reach.Canvas(11, 0.2)
    x, y = rng.uniform(-111, 111, 500), rng.uniform(-61, 101, 500)              # also over the edges
    r, t = rng.choice([0.2, 1.0, 2.6, 3.9, 5.1, 9.0], 500), rng.integers(1, 12, 500)
    canvas.add(x, y, r, t)
    want = np.full(canvas.shape, reach.NEVER, np.uint16)
    for i in np.argsort(-t, kind="stable"):
        px, py = int(np.rint((x[i] - reach.X_MIN) / 0.2)), int(np.rint((y[i] - reach.Y_MIN) / 0.2))
        if 0 <= px < want.shape[1] and 0 <= py < want.shape[0]:
            cv2.circle(want, (px * 16, py * 16), int(np.rint(r[i] / 0.2)) * 16, int(t[i]), -1, cv2.LINE_8, 4)
    assert (canvas.grid() == want)[1:-1, 1:-1].all()          # circles cut off by the very edge are rounded differently


def test_the_same_picture_is_not_drawn_again_at_once(monkeypatch):
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    source = overlay.Source(fake(), overlay.parse(["--delay", "0"]))
    w = overlay.make_widget(source, source.args)
    clock, drawn = [100.0], []
    monkeypatch.setattr(overlay.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(w, "update", lambda: drawn.append(clock[0]))
    source.drawn = still = [((1, 0), np.zeros((0, 0, 4), np.uint8), None, (0, 0, 0, 0))]
    monkeypatch.setattr(source, "render", lambda *_: source.drawn)
    for clock[0] in (100.0, 100.008, 100.016):
        w.tick()
    assert drawn == [100.0]
    source.drawn = list(still)                       # a new heatmap
    w.tick()
    assert len(drawn) == 2
    monkeypatch.setattr(source.game, "player", lambda port, follower=False: player(melee.Character.FOX, x=11.0) if port == 1 and not follower else None)
    w.tick()                                         # they moved
    assert len(drawn) == 3
    clock[0] += 0.05                                 # nothing new, but something may be fading
    w.tick()
    assert len(drawn) == 4 and app


def test_outline_is_only_the_border():
    grid = reach.compute(player(melee.Character.FOX), 20)
    fill, outline = (common.heat_rgba(grid, 20, "normal", show=s)[..., 3] > 0
                     for s in ("fill", "outline"))
    assert 0 < outline.sum() < fill.sum() / 3 and np.all(outline <= fill)
    thick = common.heat_rgba(grid, 20, "normal", show="outline", width=8)[..., 3] > 0
    assert thick.sum() > outline.sum()


def test_manual_alignment():
    args = overlay.parse([])
    assert overlay.adjust((0, 0, 100, 100), args) == (0, 0, 100, 100)
    args = overlay.parse(["--scale", "1.2", "--shift-x", "10", "--shift-y", "-5"])
    assert overlay.adjust((0, 0, 100, 100), args) == pytest.approx((0, -15, 120, 120))


def test_window_resizing():
    base = (100, 200, 800, 600)
    full = ["--window-height", "100", "--window-y", "0"]
    assert overlay.window_rect(base, overlay.parse(full)) == base
    args = overlay.parse(["--window-width", "150", "--window-height", "50", "--window-x", "10",
                          "--window-y", "0"])
    assert overlay.window_rect(base, args) == (-90, 350, 1200, 300)


def test_defaults():
    args = overlay.parse([])
    assert (args.contrast, args.show, args.outline_width, args.cell, args.window) == (
        "normal", "both", 1, 0.15, 7)


def test_delay_counts_game_frames():
    for delay in (0, 1, 2, 5):
        source = overlay.Source(fake(), overlay.parse(["--delay", str(delay)]))
        clock = [i * 0.008 + 0.003 * (i % 3) for i in range(200)]                # about one reading every 8 ms
        read = [(None, (), {}, {}, int(t * 60)) for t in clock]
        seen = [source.delayed(now, t)[4] for now, t in zip(read, clock)]
        steps = {b - a for a, b in zip(seen[20:], seen[21:])}
        assert steps <= {0, 1}                                                   # no frame skipped or gone back to
        assert {now[4] - s for now, s in zip(read[20:], seen[20:])} <= {delay, delay + 1 if delay else 0}
        still = [source.delayed(read[-1], clock[-1] + i * 0.008) for i in range(1, 20)]
        assert still[-1][4] == read[-1][4]                                       # paused: catches up


def test_a_heatmap_waits_for_its_own_frame(monkeypatch):
    from concurrent.futures import Future
    source = overlay.Source(fake(), overlay.parse(["--delay", "1"]), background=True)
    player_ = player(melee.Character.FOX)
    frame, clock, made = [0], [50.0], []
    monkeypatch.setattr(overlay.time, "monotonic", lambda: clock[0])
    cam = source.game.camera()
    monkeypatch.setattr(source, "snapshot", lambda: (cam, [((1, 0), player_, None, (), None, 0)], {}, {}, frame[0]))
    source.steady = False

    class Now:                                                                   # finishes at once
        def submit(self, work, *_):
            done = Future()
            made.append(frame[0])
            done.set_result([((1, 0), frame[0], player_, (0, 0, 0, 0))])
            return done

        def shutdown(self, **_):
            pass

    source.pool.shutdown()
    source.pool = Now()
    for step in range(40):
        frame[0], clock[0] = 100 + step // 2, 50 + step / 120
        source.next()
        if step > 6:
            assert source.drawn[0][1] == source.history[0][1][4]                 # the shape and the place agree
    frame[0] = 20                                                                # the replay was rewound
    for step in range(12):
        clock[0] += 1 / 120
        source.next()
    assert source.drawn[0][1] == 20 and made[-1] == 20
    source.close()


def test_heatmap_follows_the_newest_position():
    args = overlay.parse(["--delay", "0"])
    source = overlay.Source(fake(), args, background=True)
    while source.next() is None:
        pass
    source.game = fake(fighters=((1, melee.Character.FOX, 40.0),))
    assert source.next()[1][0][2].position.x == 40.0
    source.close()


@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_grabs_are_separated(char):
    p = player(char)
    strikes, grabs = reach.compute(p, 20, split_grabs=True)
    assert (grabs <= 20).any()
    both = np.minimum(strikes, grabs)
    assert np.array_equal(both, reach.compute(p, 20))          # same total reach as before
    for show in ("fill", "outline", "both"):
        img = common.heat_rgba(strikes, 20, "normal", show=show, width=1, grabs=grabs)[::-1]
        purple = (img[..., :3] == common.GRAB_COLOUR).all(axis=2) & (img[..., 3] > 0)
        assert purple.any() and not (purple & (grabs > 20)).any()


# First active frame of (standing grab, dash grab).
GRAB_FRAMES = {"FOX": (7, 12), "FALCO": (7, 12), "MARTH": (7, 10), "SHEIK": (7, 8),
               "JIGGLYPUFF": (7, 11), "CPTFALCON": (7, 11), "PEACH": (7, 7),
               "LUIGI": (7, 11), "DOC": (7, 11),
               # Not checked against published frame data: recorded frame plus one, like the rest.
               "MARIO": (7, 11), "DK": (8, 10), "KIRBY": (7, 11), "BOWSER": (9, 10), "LINK": (11, 12),
               "YLINK": (11, 14), "NESS": (8, 10), "POPO": (7, 7), "NANA": (7, 7), "PIKACHU": (7, 11),
               "PICHU": (7, 11), "SAMUS": (18, 18), "YOSHI": (18, 11), "MEWTWO": (7, 9),
               "ZELDA": (13, 13), "GAMEANDWATCH": (7, 11), "GANONDORF": (7, 11), "ROY": (7, 10)}


@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_grabs_start_on_the_right_frame(char):
    first = tuple(int(reach.chain_arrays(char, (a,))[0][reach.chain_arrays(char, (a,))[6].any(1)][0])
                  for a in moves.STANDARD_GRABS)
    assert first == GRAB_FRAMES[char.name]
    _, grabs = reach.compute(player(char), 6, split_grabs=True)
    assert not (grabs <= 6).any()


def test_the_ticks_choose_between_grabs_and_other_attacks():
    fox = player(melee.Character.FOX)
    strikes, grabs = reach.compute(fox, 18, split_grabs=True)
    def shown(*without, purple=True):
        pair = reach.compute(fox, 18, split_grabs=True, off=moves.expand(without))
        g, h = common.select(*pair, purple)
        return common.heat_rgba(g, 18, "normal", show="both", width=1, grabs=h)[::-1, :, 3] > 0
    others = [k for k in moves.CATEGORY_KEYS if k != "grabs"]
    assert np.array_equal(shown("grabs"), strikes <= 18)
    assert np.array_equal(shown(*others), grabs <= 18)
    assert np.array_equal(shown(*others, purple=False), grabs <= 18)
    assert np.array_equal(shown(), np.minimum(strikes, grabs) <= 18)


@pytest.mark.parametrize("show", ["outline", "both"])
def test_fine_outline_keeps_the_shape(show):
    strikes, grabs = reach.compute(player(melee.Character.MARTH), 12, split_grabs=True)
    coarse = common.heat_rgba(strikes, 12, "normal", show=show, width=1, grabs=grabs)
    fine = common.heat_rgba(strikes, 12, "normal", show=show, width=1, grabs=grabs, detail=2)
    assert fine.shape[:2] == (coarse.shape[0] * 2, coarse.shape[1] * 2)
    for image, k in ((coarse, 1), (fine, 2)):
        rows, cols = np.nonzero(image[..., 3])
        box = np.array([rows.min(), rows.max() + 1, cols.min(), cols.max() + 1]) / k
        if k == 1:
            expected = box
    assert np.abs(box - expected).max() <= 1


def test_hitboxes_are_round():
    canvas = reach.Canvas(10, 0.3)
    canvas.add(np.array([0.0]), np.array([20.0]), np.array([9.0]), np.array([3]))
    rows, cols = np.nonzero(canvas.grid() == 3)
    distance = np.hypot(rows - rows.mean(), cols - cols.mean())
    assert distance.max() <= 31.0                                  # an octagon reaches ~32
    assert abs(len(rows) - np.pi * 30 ** 2) < 0.04 * np.pi * 30 ** 2


@pytest.mark.parametrize("cell,detail", [(0.3, 1), (0.2, 2), (0.3, 3), (0.15, 1.5)])
def test_cropped_image_matches_the_whole_one(cell, detail):
    strikes, grabs = reach.compute(player(melee.Character.FOX), 7, cell=cell, split_grabs=True)
    args = (strikes, 7, "normal", None, 110, "both", 1, grabs, detail)
    whole = common.heat_rgba(*args)
    part, x, y, w, h = common.heat_rgba(*args, crop_only=True)
    assert whole.shape[:2] == (h, w) and part.size < whole.size / 4
    assert np.array_equal(whole[y:y + part.shape[0], x:x + part.shape[1]], part)
    assert part[..., 3].sum(dtype=np.int64) == whole[..., 3].sum(dtype=np.int64)


def launched(hitlag, stick=(0.0, 0.0), ground=False):
    """Fake memory with a Fox in hitstun, knocked up and to the right."""
    ram = bytearray(0x1800000)
    base = fake(action=88)
    ram[:] = base.read(0x80000000, len(ram))
    fp = 0x80604000
    for offset, values in ((0x80, (0.0, 0.0)), (0x8C, (2.0, 2.0)), (0xB0, (0.0, 20.0)),
                           (0x620, stick), (0x195C, (hitlag,)), (0x2340, (30.0,))):
        struct.pack_into(f">{len(values)}f", ram, fp + offset - 0x80000000, *values)
    struct.pack_into(">I", ram, fp + 0xE0 - 0x80000000, 0 if ground else 1)
    return memory.Melee(lambda a, n: bytes(ram[a - 0x80000000:a - 0x80000000 + n]))


def test_knockback_physics():
    launch = launched(0.0).launch(1)
    (kind, points), = di.paths(launch)
    assert kind == "path" and len(points) == 31                       # 30 frames of hitstun
    step = 2.0 - launch.decay / np.sqrt(2)
    assert np.allclose(points[1], (step, 20 + step - launch.gravity))
    assert launched(0.0, ground=True).launch(1) is None
    assert fake().launch(1) is None                                   # not damaged


def test_di_turns_the_knockback():
    turned = di.influence(2.0, 0.0, 0.0, 1.0, 18.0)                   # stick square to it
    assert np.isclose(np.degrees(np.arctan2(turned[1], turned[0])), 18)
    assert np.isclose(np.hypot(*turned), 2)
    assert di.influence(2.0, 0.0, 1.0, 0.0, 18.0) == (2.0, 0.0)       # along it does nothing
    kinds = [kind for kind, _ in di.paths(launched(5.0, stick=(-1.0, 0.0)).launch(1))]
    assert kinds == ["none", "max", "max", "stick"]


def test_path_stops_on_the_stage():
    launch = launched(0.0).launch(1)._replace(floor=60.0, y=1.0, kbx=0.5, kby=-3.0)
    points = di.fly(launch, launch.kbx, launch.kby)
    assert len(points) == 2 and points[-1][1] == 0
    assert len(di.fly(launch._replace(x=100.0), launch.kbx, launch.kby)) > 2      # off stage


def test_di_lines_are_drawn_only_when_enabled():
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    for flags, expected in ((["--di-lines"], True), ([], False)):
        args = overlay.parse(flags + ["--alpha", "0"])
        source = overlay.Source(launched(5.0), args)
        w = overlay.make_widget(source, args)
        w.resize(640, 480)
        w.frame = source.next()
        w.frame = source.next()                                       # same result when paused
        img = QtGui.QImage(640, 480, QtGui.QImage.Format_ARGB32)
        img.fill(0)
        w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
        white = sum(QtGui.QColor(img.pixel(i, j)).getRgb()[:3] == (255, 255, 255)
                   for i in range(0, 640) for j in range(0, 480))
        assert bool(source.lines) is expected and (white > 20) is expected
        assert bool(source.marks) is expected


def test_collision_box():
    launch = launched(0.0).launch(1)._replace(ecb=((0, 16), (0, 4), (3, 10), (-3, 10)))
    assert di.box(launch) == [(0, 36), (3, 30), (0, 24), (-3, 30)]
    low = launch._replace(floor=60.0, y=1.0, kbx=0.0, kby=-3.0)
    end = di.fly(low._replace(y=-1.0), 0.0, -3.0)[-1]
    assert end == (0.0, -4)                        # lands when the box bottom meets the floor


def test_lines_that_ko_are_marked():
    launch = launched(0.0).launch(1)
    assert launch.blast is None                                   # no stage loaded
    zone = (-200.0, 200.0, 150.0, -100.0)
    kinds = lambda **kw: [k for k, _ in di.paths(launch._replace(blast=zone, **kw))]
    assert kinds() == ["path"]
    assert kinds(x=190.0) == ["ko"]                               # off the right side
    assert kinds(y=140.0, kby=4.0) == ["ko"]                      # off the top, still flying
    assert kinds(y=149.0, kby=1.0) == ["path"]                    # too slow to die up there
    # DI decides it: only the choices that carry far enough turn red.
    hit = launch._replace(blast=(-200.0, 50.0, 500.0, -100.0), hitlag=5.0)
    out = di.paths(hit)
    assert [k for k, _ in out].count("ko") in (1, 2)


def inside(outlines, x, y):
    import cv2
    return any(cv2.pointPolygonTest(np.float32(o), (float(x), float(y)), True) > -0.3 for o in outlines)


def test_di_area_holds_every_choice():
    launch = launched(5.0).launch(1)
    area = di.area(launch)
    assert area.ko == [] and area is di.area(launch._replace(stick_x=1.0, hitlag=2.0))      # worked out once per hit
    assert di.area(launch._replace(hitlag=0.0)) is None and di.area(launch._replace(kbx=0.0, kby=0.0)) is None
    rng, size = np.random.default_rng(2), np.hypot(launch.kbx, launch.kby)
    for angle in rng.uniform(0, 2 * np.pi, 40):
        kb = di.influence(launch.kbx, launch.kby, np.cos(angle), np.sin(angle), launch.di_degrees)
        points = di.fly(launch, *kb)
        assert all(inside(area.safe, *p) for p in points)
        for frame in (5, 20):                                                    # and the curves go through them
            line = np.array(area.marks[frame][0])
            assert np.hypot(*(line - points[frame]).T).min() < 2 * size
    for turn in (-24, 24):                                                       # more than DI can do
        a = np.arctan2(launch.kby, launch.kbx) + np.radians(turn)
        assert not inside(area.safe, *di.fly(launch, size * np.cos(a), size * np.sin(a))[6])


def test_di_area_is_red_where_it_kos():
    launch = launched(5.0).launch(1)._replace(blast=(-200.0, 38.0, 500.0, -100.0))
    area = di.area(launch)
    assert area.safe and area.ko
    size, base = np.hypot(launch.kbx, launch.kby), np.arctan2(launch.kby, launch.kbx)
    seen = set()
    for turn in np.arange(-17.5, 18):
        a = base + np.radians(turn)
        points, ko = di.trace(launch, size * np.cos(a), size * np.sin(a))
        seen.add(ko)
        assert not ko or inside(area.ko, *points[len(points) // 2])
    assert seen == {True, False}
    assert max(x for o in area.ko for x, _ in o) < 38.5                          # it stops at the blast zone


def test_di_stun_and_combos_share_one_section():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = panel.make_panel(overlay.parse([]), lambda: None)
    di_group = w.findChild(QtWidgets.QGroupBox, "di_group")
    for name in ("di_lines", "di_range", "trail", "trail_keep", "stun", "combo", "combo_note", "trail_alone", "di_none"):
        assert di_group.isAncestorOf(w.findChild(QtWidgets.QWidget, name))
    assert w.findChild(QtWidgets.QGroupBox, "stun_group") is None
    assert not w.findChild(QtWidgets.QCheckBox, "di_range").isChecked() and app


def test_full_di_range_can_be_switched_off():
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    source = overlay.Source(launched(5.0), overlay.parse(["--di-lines", "--di-range", "--alpha", "0", "--delay", "0", "--range-opacity", "100"]))
    w = overlay.make_widget(source, source.args)
    w.resize(640, 480)
    kinds, filled = [], []
    for source.args.di_range in (True, False):
        w.frame = source.next()
        kinds.append([k for k, *_ in source.lines])
        img = QtGui.QImage(640, 480, QtGui.QImage.Format_ARGB32)
        img.fill(0)
        w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
        filled.append((np.frombuffer(img.constBits(), np.uint8).reshape(480, 640, 4)[..., 3] == 100).sum())
    assert kinds == [["none"], ["none"]] and filled[0] > 1000 > filled[1] and app


def test_di_area_stays_until_the_stun_is_over(monkeypatch):
    source = overlay.Source(launched(5.0, stick=(-0.7, 0.7)), overlay.parse(["--di-lines", "--di-range", "--delay", "0"]))
    hit, frame, now = source.game.launch(1), [100], [None]
    real = source.snapshot()
    monkeypatch.setattr(source, "snapshot", lambda: (*real[:2], {1: now[0]} if now[0] else {}, {}, frame[0]))
    source.steady = False

    def step(launch, by=1):
        frame[0] += by
        now[0] = launch
        source.next()
        return source.areas
    (area, still, _), = step(hit)
    assert still and area is di.area(hit)
    points = dict(di.paths(hit))["stick"]                                      # what they really do, ASDI included
    flying = [hit._replace(hitlag=0.0, x=x, y=y, hitstun=30.0 - k) for k, (x, y) in enumerate(points[:29])]
    for launch in flying:
        (after, still, _), = step(launch)
        assert not still and inside(after.safe, launch.x, launch.y)            # their path stays inside it
    assert step(None) == [] and source.hits == {}                              # the stun is over
    assert step(flying[3]) == []                                               # started watching in mid-air
    step(hit)
    (second, still, _), = step(hit._replace(kbx=-2.0))                            # hit again: the new one at once
    assert still and second is di.area(hit._replace(kbx=-2.0))
    step(flying[0])
    assert step(flying[1], 500) == [] and source.hits == {}                    # the replay jumped
    step(hit)
    assert step(flying[0], -50) == []
    step(hit)
    source.args.di_range = False
    assert step(flying[0]) == []


def test_a_throw_is_worked_out_backwards():
    rng = np.random.default_rng(4)
    before = launched(5.0).launch(1)._replace(hitlag=1.0, ground=None)
    for frames in (1, 2, 5):
        for angle in rng.uniform(0, 2 * np.pi, 12):
            stick = np.cos(angle), np.sin(angle)
            start = before._replace(kbx=3 * np.cos(angle * 3), kby=3 * np.sin(angle * 3), floor=None)
            now = start._replace(hitlag=0.0)
            kbx, kby = di.influence(start.kbx, start.kby, *stick, start.di_degrees)
            size, x, y = np.hypot(kbx, kby), *di.trace(now, kbx, kby)[0][frames]
            keep = (size - frames * now.decay) / size
            now = now._replace(x=x, y=y, vy=-frames * now.gravity, kbx=kbx * keep, kby=kby * keep, hitstun=now.hitstun - frames)
            assert di.flown(now) == frames
            back = di.undone(now, frames, stick)
            assert np.allclose(back[:6], start[:6], atol=1e-6) and back.hitstun == start.hitstun
            assert di.released(back) is back                                     # throws have no ASDI
    assert not di.flown(now._replace(vy=-now.fall)) and not di.flown(now._replace(vy=0.0))
    assert not di.flown(now._replace(vy=-10 * now.gravity)) and not di.flown(now._replace(hitlag=2.0))


def test_full_di_range_shows_for_throws():
    stick = (-0.7, 0.7)
    source = overlay.Source(launched(0.0), overlay.parse(["--di-lines", "--di-range", "--di-none", "--delay", "0"]))
    game, ram = source.game, bytearray(source.game.read(0x80000000, 0x1800000))
    game.read = lambda a, n: bytes(ram[a - 0x80000000:a - 0x80000000 + n])

    def put(address, *values):
        struct.pack_into(f">{len(values)}{'I' if isinstance(values[0], int) else 'f'}", ram, address - 0x80000000, *values)
    fp, start = 0x80604000, game.launch(1)
    put(memory.FRAMES, 100)
    put(fp + 0x10, 241)                                                          # being thrown
    source.next()
    assert source.areas == []
    kb = di.influence(start.kbx, start.kby, *stick, start.di_degrees)
    path, size = di.trace(start, *kb)[0], np.hypot(*kb)
    put(fp + 0x10, 88)
    for frame in range(1, 29):
        keep = (size - frame * start.decay) / size
        put(memory.FRAMES, 100 + frame)
        put(fp + 0xB0, *map(float, path[frame]))
        put(fp + 0x80, 0.0, -frame * start.gravity)
        put(fp + 0x8C, kb[0] * keep, kb[1] * keep)
        put(fp + 0x620, 1.0, 0.0, *(stick if frame == 1 else (1.0, 0.0)))        # they have let go of it since
        put(fp + 0x2340, 30.0 - frame)
        source.next()
        (area, still, _), = source.areas
        assert not still and inside(area.safe, *path[frame])
    plain, = source.plains                                                       # without DI: the throw itself
    assert np.allclose(plain[1][20], di.fly(start, start.kbx, start.kby)[20], atol=1e-3)


def test_full_di_range_shows_for_a_slide():
    game = launched(5.0, stick=(1.0, 0.0), ground=True)
    assert game.launch(1) is None                                                # only when asked for
    hit = game.launch(1, sliding=True)._replace(ground=(2.0, 0.1, -50.0, 200.0), y=0.0, floor=60.0)
    kinds = dict(di.paths(hit))
    assert kinds["stick"][0][0] == hit.x + hit.asdi and {y for _, y in kinds["none"]} == {0.0}
    assert np.isclose(kinds["none"][20][0], sum(2.0 - 0.1 * k for k in range(1, 21))) and len(kinds["none"]) == 31
    area = di.area(hit)
    end = kinds["none"][-1][0]
    assert inside(area.safe, end + 2.9, 0) and inside(area.safe, -2.9, 0) and di.released(hit) is hit
    assert not inside(area.safe, end + 6, 0) and not inside(area.safe, end, 4) and not area.ko
    assert di.area(hit._replace(ground=(0.0, 0.1, -50.0, 50.0), kbx=0.0, kby=0.0)).safe
    edge = di.area(hit._replace(ground=(2.0, 0.1, -50.0, 14.0)))                 # some go off the end, some do not
    low = np.concatenate([np.array(o) for o in edge.safe])
    assert low[:, 1].min() < -20 and not inside(edge.safe, 10.0, -8.0)
    fatal = di.area(hit._replace(ground=(2.0, 0.1, -50.0, 14.0), blast=(-80.0, 80.0, 500.0, -20.0)))
    assert fatal.ko

    for flags, shown in ((["--di-range"], 1), ([], 0)):
        source = overlay.Source(launched(5.0, ground=True), overlay.parse(["--di-lines", "--combo", "--delay", "0"] + flags))
        source.next()
        assert len(source.areas) == shown and bool(source.lines) == bool(shown)
        source.trail.update(0.0, *source.snapshot()[1:4])                        # a slide is no flight to them


def test_di_is_drawn_through_the_middle_of_the_body(monkeypatch):
    source = overlay.Source(launched(5.0), overlay.parse(["--di-lines", "--di-range", "--delay", "0"]))
    box = lambda top, bottom: ((0.0, top), (0.0, bottom), (3.0, 9.0), (-3.0, 9.0))
    hit, now = source.game.launch(1)._replace(ecb=box(16.0, 2.0), blast=(-200.0, 38.0, 500.0, -100.0)), [None]
    real = source.snapshot()
    monkeypatch.setattr(source, "snapshot", lambda: (*real[:2], {1: now[0]} if now[0] else {}, {}, 100))
    source.steady = False
    now[0] = hit
    source.next()
    (area, _, up), = source.areas
    assert up == 9 and source.marks[0][0] == (hit.x, hit.y + 9) and source.lines[0][1][0] == (hit.x, hit.y + 9)
    plain = di.paths(hit)
    assert [k for k, *_ in source.lines] == [k for k, _ in plain[:1] + plain[3:]]       # the same ones KO
    assert area is di.area(hit)                                                     # worked out as before: only drawn higher
    now[0] = hit._replace(hitlag=0.0, ecb=box(12.0, 4.0))                           # the body turns: the line keeps still
    source.next()
    assert source.lines[0][1][0] == (hit.x, hit.y + 9) and source.areas[0][2] == 9
    now[0] = None
    source.next()
    now[0] = hit._replace(ecb=box(12.0, 4.0))
    source.next()
    assert source.areas[0][2] == 8 and source.marks[0][1] == di.box(now[0])


def test_no_di_path_in_hitlag_and_in_flight(monkeypatch):
    source = overlay.Source(launched(5.0), overlay.parse(["--di-lines", "--delay", "0"]))
    hit, now, frame = source.game.launch(1), [None], [100]
    real = source.snapshot()
    monkeypatch.setattr(source, "snapshot", lambda: (*real[:2], {1: now[0]} if now[0] else {}, {}, frame[0]))
    source.steady = False

    def step(launch):
        now[0] = launch
        frame[0] += 1
        source.next()
        return [k for k, *_ in source.lines], source.plains
    held = hit._replace(stick_x=-0.7, stick_y=0.7)
    flying = hit._replace(hitlag=0.0, hitstun=29.0)
    assert step(hit) == (["none"], [])                         # nothing held: no DI is what they are doing
    assert step(held) == (["stick"], [])
    assert step(flying) == (["path"], [])
    source.args.di_none = True
    assert step(held) == (["none", "stick"], [])
    kinds, ((port, points, ko, up),) = step(flying)
    assert kinds == ["path"] and port == 1 and points == di.fly(held, held.kbx, held.kby) and up == di.middle(held)
    assert source.areas == [] and not ko
    out = dict(blast=(-200.0, 20.0, 500.0, -100.0))
    step(held._replace(**out))
    assert step(flying._replace(**out))[1][0][2] is True       # it would have KO'd
    source.args.di_ports = [2]
    assert step(flying) == ([], [])
    source.args.di_ports = [1]
    assert step(None) == ([], [])                              # the stun is over


def test_each_part_has_its_own_opacity():
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--di-lines", "--di-range", "--delay", "0", "--display", "both", "--bubble", "time", "--window", "45"])
    source = overlay.Source(launched(5.0), args)
    w = overlay.make_widget(source, args)
    w.resize(640, 480)
    window = panel.make_panel(args, lambda: None)
    boxes = {n: window.findChild(QtWidgets.QSpinBox, n) for n in ("alpha", "di_opacity", "range_opacity", "bubble_opacity")}
    assert [b.value() for b in boxes.values()] == [70, 90, 90, 70] == list(common.USUAL.values())
    for name in presets.SETTINGS:
        if name in boxes:                                      # unchanged until someone changes them
            assert round(getattr(args, name) / (1.1 if name == "alpha" else 1)) == common.USUAL[name]
    for box in boxes.values():
        box.setValue(100)
    ring = np.array([(30 * np.cos(a), 30 + 30 * np.sin(a)) for a in np.linspace(0, 6.28, 40)])

    def picture():
        w.frame = source.next()
        source.one.bubble, source.one.sizes = (ring, ring * 1.4, 2), []
        img = QtGui.QImage(640, 480, QtGui.QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
        return np.frombuffer(img.constBits(), np.uint8).reshape(480, 640, 4)[..., 3].astype(int)
    full, parts = picture(), {}
    for name, box in boxes.items():
        for value in (0, 50):
            box.setValue(value)
            seen = picture()
            assert seen.sum() < full.sum(), name
            parts[name, value] = full.sum() - seen.sum()
        assert 0 < parts[name, 50] < parts[name, 0], name
        box.setValue(100)
        assert (picture() == full).all()                       # and back to what it was
    for box in boxes.values():
        box.setValue(0)
    assert picture()[60:].sum() == 0 and app                   # all gone, but for the words at the top
    for bad in (["--di-opacity", "120"], ["--range-opacity", "-1"], ["--bubble-opacity", "300"]):
        with pytest.raises(SystemExit):
            overlay.parse(bad)


def test_see_through_lines_are_only_drawn_again_when_they_change():
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    source = overlay.Source(launched(5.0), overlay.parse(["--di-lines", "--di-range", "--di-none", "--delay", "0"]))
    hit, now = source.game.launch(1), [None]
    source.game.launch = lambda port, sliding=False: now[0] if port == 1 else None

    def picture(w):
        img = QtGui.QImage(640, 480, QtGui.QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
        return img

    def fresh():
        w = overlay.make_widget(source, source.args)
        w.resize(640, 480)
        return w
    kept, before, seen = fresh(), None, []
    flying = hit._replace(hitlag=0.0)
    for launch, step in ((hit, 5), (hit._replace(stick_x=1.0), 5), (flying, 5), (flying._replace(x=3.0), 5), (flying._replace(x=3.0), 10)):
        now[0], source.args.di_step = launch, step
        kept.frame = source.next()
        assert picture(kept) == picture(kept)
        assert kept.sheet is not before                        # something changed: drawn again, and once only
        before = kept.sheet
        kept.frame = source.next()
        seen.append(picture(kept))
        assert kept.sheet is before
        new = fresh()
        new.frame = kept.frame
        assert picture(new) == seen[-1]
    assert all(a != b for a, b in zip(seen, seen[1:])) and app


def test_reads_blast_zone():
    ram = bytearray(0x1800000)
    struct.pack_into(">2f", ram, memory.STAGE_INFO + 0x10 - 0x80000000, 1.0, 2.0)
    struct.pack_into(">4f", ram, memory.STAGE_INFO + 0x74 - 0x80000000, -224, 224, 200, -109)
    game = memory.Melee(lambda a, n: bytes(ram[a - 0x80000000:a - 0x80000000 + n]))
    assert game.blast_zone() == (-223, 225, 202, -107)


def test_frame_marks():
    points = [(0, 0)] * 31
    assert list(di.ticks(points, 5)) == [5, 10, 15, 20, 25, 30]
    assert list(di.ticks(points, 0)) == [] and list(di.ticks(points[:4], 5)) == []
    assert overlay.parse([]).di_step == 5


def test_panel_sections_fold():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse([])
    w = panel.make_panel(args, lambda: None)
    w.show()
    moves_head = w.findChild(QtWidgets.QToolButton, "movelist_head")
    assert moves_head.isChecked() and w.findChild(QtWidgets.QWidget, "move_aerials").isVisible()     # starts open
    moves_head.setChecked(False)
    opacities = w.findChild(QtWidgets.QToolButton, "opacities_head")
    assert opacities.isChecked() and w.findChild(QtWidgets.QSpinBox, "alpha").isVisible()                   # and this one
    opacities.setChecked(False)
    app.processEvents()
    closed = w.height()
    for name, inside in (("opacities", ("alpha", "di_opacity", "range_opacity", "bubble_opacity")), ("sizing", ("show_frame", "scale", "window_width", "auto_shape", "cover")),
                         ("detail", ("outline_width", "outline_cell", "cell")),
                         ("movement", ("dash", "shield", "float")),
                         ("movelist", ("move_aerials", "move_specials"))):
        body = w.findChild(QtWidgets.QWidget, name)
        controls = [w.findChild(QtWidgets.QWidget, n) for n in inside]
        assert all(body.isAncestorOf(c) and not c.isVisible() for c in controls)
        head = w.findChild(QtWidgets.QToolButton, name + "_head")
        head.setChecked(True)
        assert all(c.isVisible() for c in controls) and w.height() >= closed    # may fill the screen
        head.setChecked(False)
        app.processEvents()
        assert w.height() <= closed + 2
    w.findChild(QtWidgets.QDoubleSpinBox, "scale").setValue(1.2)
    assert args.scale == 1.2
    w.close()


@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_every_move_can_be_switched_off(char):
    everything = [c for c in moves.CATEGORY_KEYS]
    for state in (dict(), dict(ground=False, y=30.0), dict(action=253)):
        strikes, grabs = reach.compute(player(char, **state), 30, split_grabs=True,
                                       off=moves.expand(everything))
        assert not (strikes <= 30).any() and not (grabs <= 30).any()
    for chains in moves.SPECIALS[char].values():               # every special has a name
        assert all(moves.move_key(char, chain) in ("neutralb", "sideb", "upb", "downb", "grab")
                   for chain in chains)


def test_switching_off_moves():
    p = player(melee.Character.MARTH)
    full = reach.compute(p, 20) <= 20
    for key in ("fsmash", "aerials", "grabs", "specials"):
        part = reach.compute(p, 20, off=moves.expand([key])) <= 20
        assert not (part & ~full).any(), key
    _, grabs = reach.compute(p, 20, split_grabs=True, off=moves.expand(["grabs"]))
    assert not (grabs <= 20).any()
    assert moves.expand(["grabs", "nair"]) == {"grab", "dashgrab", "nair"}
    assert common.moves_off(overlay.parse(["--disable-moves", "smashes"])) == {
        "fsmash", "usmash", "dsmash"}


def test_move_menu():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--disable", "specials", "--disable-moves", "nair"])
    w = panel.make_panel(args, lambda: None)
    w.show()
    find = lambda kind, name: w.findChild(kind, name)
    box = lambda key: find(QtWidgets.QCheckBox, f"move_{key}")
    assert not box("specials").isChecked() and not box("nair").isChecked()
    assert find(QtWidgets.QCheckBox, "specials") is None            # only one Specials switch
    find(QtWidgets.QToolButton, "movelist_head").setChecked(True)
    assert box("aerials").isVisible() and not box("fair").isVisible()
    find(QtWidgets.QToolButton, "aerials_head").setChecked(True)
    assert box("fair").isVisible()
    box("fair").setChecked(False)
    box("aerials").setChecked(False)
    assert not box("fair").isEnabled()
    assert {"nair", "fair", "uair", "upb"} <= common.moves_off(args)
    box("aerials").setChecked(True)
    box("specials").setChecked(True)
    assert common.moves_off(args) == {"nair", "fair"} and "specials" in common.enabled(args)
    for button in w.findChildren(QtWidgets.QToolButton):
        button.setChecked(True)
    app.processEvents()
    assert w.height() <= app.primaryScreen().availableGeometry().height()
    w.close()


def test_moves_under_way_are_recognised():
    C = melee.Character
    for char, action, key in ((C.FOX, 348, "sideb"), (C.FALCO, 356, "upb"), (C.MARTH, 350, "sideb"),
                              (C.PEACH, 360, "sideb"), (C.LUIGI, 351, "sideb"), (C.FOX, 45, "jab")):
        assert moves.move_key(char, (action,)) == key


def test_all_moves_on_and_off():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--disable-moves", "nair"])
    w = panel.make_panel(args, lambda: None)
    press = lambda name: w.findChild(QtWidgets.QPushButton, name).click()
    press("all_off")
    assert common.moves_off(args) == set(moves.MOVE_KEYS)
    w.findChild(QtWidgets.QCheckBox, "move_aerials").setChecked(True)      # just aerials back
    assert common.moves_off(args) == set(moves.MOVE_KEYS) - {"fair", "bair", "uair", "dair"}
    press("all_on")
    assert not common.moves_off(args)
    assert all(w.findChild(QtWidgets.QCheckBox, f"move_{k}").isChecked()
               for k in moves.CATEGORY_KEYS + moves.MOVE_KEYS)


# -- lasers, Rest and the ledge ----------------------------------------------

def reached(grid, x, y, window):
    col = int(round((x - reach.X_MIN) / reach.CELL))
    row = int(round((y - reach.Y_MIN) / reach.CELL))
    return int(grid[row, col]) if grid[row, col] <= window else None


@pytest.mark.parametrize("char,fire,speed", [(melee.Character.FOX, 6, 7), (melee.Character.FALCO, 17, 5)])
def test_laser_from_firing_loop(char, fire, speed):
    p = player(char, 342, action_frame=1)
    window = fire + 6
    grid = reach.compute(p, window, enabled={"specials"})
    gun = lasers.BLASTERS[char]
    x0, y = gun.ground_muzzle
    assert reached(grid, x0, y, window) == fire - 1
    assert reached(grid, x0 + 4 * speed, y, window) == fire + 3
    assert reached(grid, x0 + 10 * speed, y, window) is None
    off = reach.compute(p, window, enabled={"specials"}, off=moves.expand(["neutralb"]))
    assert reached(off, x0 + 4 * speed, y, window) is None


def test_short_hop_laser_needs_a_long_enough_window():
    p = player(melee.Character.FOX)
    assert not (reach.compute(p, 7, enabled={"specials"})[:, -200:] <= 7).any()
    wide = reach.compute(p, 30, enabled={"specials"})
    assert (wide <= 30)[:, int((80 - reach.X_MIN) / reach.CELL)].any()


def test_laser_in_flight_is_swept_forward():
    p = player(melee.Character.FALCO)
    grid = reach.compute(p, 7, enabled=(), projectiles=[(30.0, 50.0, -5.0, 0.0, 40, 1.0, 0.0)])
    assert reached(grid, 30, 50, 7) == 1
    assert reached(grid, 30 - 20, 50, 7) == 4
    assert reached(grid, 30 - 40, 50, 7) is None
    short = reach.compute(p, 7, enabled=(), projectiles=[(30.0, 50.0, -5.0, 0.0, 2, 1.0, 0.0)])
    assert reached(short, 30 - 20, 50, 7) is None


def poke(game):
    """Make a fake game writable."""
    ram, base_read = {}, game.read

    def put(a, fmt, *v):
        for i, b in enumerate(struct.pack(">" + fmt, *v)):
            ram[a + i] = b

    game.read = lambda a, n: bytes(ram.get(a + i, base_read(a + i, 1)[0]) for i in range(n))
    return put


def add_item(put, owner=0x80500100, state=1, x=20.0, y=8.0, vx=7.0, vy=0.0):
    item = 0x80802000
    put(memory.ITEM_LISTS, "I", 0x80800000)
    put(0x80800000 + 4 * memory.ITEM_LIST, "I", 0x80801000)
    put(0x80801000 + 0x2C, "I", item)
    put(item + 0x518, "I", owner)
    put(item + 0x40, "2f", vx, vy)
    put(item + 0x4C, "2f", x, y)
    put(item + 0xD44, "f", 30.0)
    box = item + memory.HITBOXES + memory.HITBOX_SIZE      # the second of the four
    put(box, "I", state)
    put(box + 0x1C, "f", 2.5)
    put(box + 0x4C, "2f", x + 1, y)


def test_reads_own_projectiles_from_memory():
    game = fake(fighters=((1, melee.Character.SHEIK, 10.0),))
    put = poke(game)
    assert game.projectiles(1) == []
    add_item(put)
    assert game.projectiles(1) == [(0x80801000, 20.0, 8.0, 7.0, 0.0, 30.0, ((21.0, 8.0, 2.5),))]
    assert game.projectiles(2) == []
    add_item(put, state=0)                        # hitbox switched off
    assert game.projectiles(1) == []
    add_item(put, owner=0x80501234)               # somebody else's
    assert game.projectiles(1) == []


def test_gravity_is_measured_from_successive_reads(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(overlay.time, "monotonic", lambda: clock[0])
    source = overlay.Source(fake(), overlay.parse([]))
    p = player(melee.Character.PEACH)
    item = lambda vy: [(1, 0.0, 30.0, 2.0, vy, None, ((0.0, 30.0, 3.0),))]
    live = {}
    assert source.flying(item(1.0), p, live)[0][-1] == 0
    source.falling = live
    clock[0] += 2 / 60
    assert source.flying(item(0.8), p, {})[0][-1] == pytest.approx(-0.1)


def test_falling_projectile_curves_down():
    p = player(melee.Character.PEACH)
    grid = reach.compute(p, 10, enabled=(), projectiles=[(0.0, 60.0, 3.0, 0.0, 99, 2.0, -0.2)])
    assert reached(grid, 30, 60 - 0.2 * 55, 10) == 10
    assert reached(grid, 30, 60, 10) is None
    off = reach.compute(p, 10, enabled=(), off={"projectile"},
                        projectiles=[(0.0, 60.0, 3.0, 0.0, 99, 2.0, -0.2)])
    assert reached(off, 30, 60 - 0.2 * 55, 10) is None


def test_nana_is_drawn_with_popo():
    game = fake(fighters=((1, melee.Character.POPO, 10.0),))
    put = poke(game)
    assert game.player(1, follower=True) is None
    gobj, fp = 0x80510000, 0x80700100 + 0x100000
    put(memory.SLOTS + 0xB4, "I", gobj)
    put(gobj + 0x2C, "I", fp)
    put(fp, "I", gobj)
    put(fp + 4, "I", melee.Character.NANA.value)
    put(fp + 0x10, "I", 14)
    for name, offset in memory.ATTRIBUTES.items():
        put(fp + offset, "I" if name == "max_jumps" else "f",
            getattr(stats.FALLBACK[melee.Character.NANA], name))
    assert game.player(1, follower=True).character == melee.Character.NANA
    shown = overlay.Source(game, overlay.parse(["--ports", "1"])).next()[1]
    assert [s[0] for s in shown] == [(1, 0), (1, 1)]


@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_every_listed_special_has_data_and_a_toggle(char):
    specials = moves.SPECIALS[char]
    for chain in specials["ground"] + specials["air"]:
        assert reach.chain_arrays(char, tuple(chain)) is not None, chain
        assert moves.move_key(char, chain) in moves.MOVE_KEYS, chain


def test_reset_alignment_button():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--window-height", "90.6", "--window-y", "-5", "--scale", "1.1", "--cover", "window",
                          "--picture-aspect", "1.5"])
    window = panel.make_panel(args, lambda: None)
    window.findChild(QtWidgets.QPushButton, "reset_alignment").click()
    plain = overlay.parse([])
    for name in ("window_width", "window_height", "window_x", "window_y", "scale", "stretch", "cover", "auto_shape"):
        assert getattr(args, name) == getattr(plain, name), name
    assert overlay.window_rect((100, 200, 800, 600), plain) == (100, 200, 800, 600) and app


def test_the_picture_is_found_inside_dolphins_window():
    window = (100, 50, 1200, 1000)
    toolbar, game, seek = (100, 50, 1200, 45), (100, 95, 1200, 880), (100, 975, 1200, 75)
    assert overlay.picture_panel(window, [toolbar, game, seek]) == game
    assert overlay.picture_panel(window, []) == window                # the plain game window has no parts
    assert overlay.picture_panel(window, [toolbar, seek]) == window
    assert overlay.picture_panel(window, [game, (110, 100, 300, 200)]) == game


def test_stretched_picture_and_the_cameras_view():
    import align
    pixels = np.full((500, 1100, 3), 120, np.uint8)
    assert align.detect_shape(pixels) == 2.2                          # no bars: stretched to the window
    pixels[:, :40] = pixels[:, -40:] = 0                            # bars, but no known shape
    assert align.detect_shape(pixels) is None
    usual = memory.Camera((0, 0, 100), (0, 0, 0), 30)
    assert overlay.view_aspect(usual) == overlay.CAMERA_ASPECT             # whatever the window's shape
    assert abs(overlay.view_aspect(usual._replace(wide=True)) - 16 / 9) < 0.002


def test_widescreen_is_read_from_the_game():
    ram = {memory.CAMERA: struct.pack(">I", 0x80500000), memory.CAMERA + 0x14: struct.pack(">3f", 0, 0, 0),
           memory.CAMERA + 0x2C: struct.pack(">3f", 0, 0, 100), memory.CAMERA + 0x44: struct.pack(">f", 30),
           memory.CAMERA + 0x84: struct.pack(">2f", 0, 0), memory.CAMERA_SETUP: struct.pack(">I", 0xC03F0034)}
    game = memory.Melee(lambda address, size: ram[address])
    assert not game.camera().wide
    ram[memory.CAMERA_SETUP] = struct.pack(">I", 0x4BC97B58)              # the code's jump
    assert game.camera().wide


def test_replay_controls_over_the_black_bars_do_not_change_the_shape():
    import align
    for shape in (73 / 60, 4 / 3):
        pixels = np.zeros((900, 1600, 3), np.uint8)
        x, y, w, h = (int(round(v)) for v in overlay.fit(1600, 900, shape))
        pixels[y:y + h, x:x + w] = 90
        pixels[820:890] = 255                                             # right across the bottom
        pixels[:40] = 255                                                 # and a toolbar along the top
        assert align.detect_shape(pixels) == shape


def test_a_window_on_top_is_not_taken_for_a_wide_picture():
    import align
    pixels = np.zeros((900, 1600, 3), np.uint8)
    x, y, w, h = (int(round(v)) for v in overlay.fit(1600, 900, 73 / 60))
    pixels[y:y + h, x:x + w] = 90
    pixels[200:500] = 255                                                 # a white window right across
    assert align.detect_shape(pixels) == 1600 / 900                       # which is what went wrong
    seen = overlay.hide_covered(pixels, lambda x, y: not 200 <= y < 500)
    assert align.detect_shape(seen) == 73 / 60
    assert overlay.hide_covered(pixels, lambda x, y: True) is pixels


@pytest.mark.parametrize("state", [369, 370, 371, 372])
def test_rest_states(state):
    puff = melee.Character.JIGGLYPUFF
    asleep = player(puff, state, action_frame=30)
    assert area(asleep, 25) == 0
    starting = player(puff, state, action_frame=0)
    assert 0 < area(starting, 25) < area(player(puff), 25) / 10


def test_no_threat_while_dead_or_held():
    for state in (0, 223, 239):
        assert area(player(melee.Character.FOX, state)) == 0


def ledge_player(char, state=253, **kw):
    return player(char, state, False, x=-70.0, y=-14.0, off_stage=True, **kw)


def test_ledge_jump_clears_the_ledge():
    p = ledge_player(melee.Character.FOX)
    canvas = reach.Canvas(25, reach.CELL)
    planner = reach.Planner(p, stats.FALLBACK[p.character], 25, frozenset({"ledge"}), canvas)
    planner.ledge_jump(14)
    assert planner.paths and min(path[20][1] for path in planner.paths) > 14


def test_ledgedash_reaches_the_stage():
    fox = ledge_player(melee.Character.FOX)
    on = reach.ALL
    full = reach.compute(fox, 30, enabled=on)
    none = reach.compute(fox, 30, enabled=on - {"wavedash"})
    assert (full < none).any()


def test_cannot_act_during_the_catch():
    catching = ledge_player(melee.Character.MARTH, 252, action_frame=1)
    assert area(catching, 6) == 0
    assert area(ledge_player(melee.Character.MARTH), 6) > 0


@pytest.mark.parametrize("state", [254, 255, 256, 257, 258, 259, 260, 262])
@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_ledge_options_under_way(char, state):
    p = ledge_player(char, state, action_frame=3)
    reach.compute(p, 25)
    assert area(ledge_player(char, state, action_frame=1), 7) <= area(player(char), 25)


# -- edge cancels -------------------------------------------------------------

def landing(speed=2.0, **kw):
    """Fox in aerial landing lag on a platform, moving right."""
    return player(melee.Character.FOX, 72, y=27.0, speed_ground_x_self=speed, **kw)


def test_edge_cancel_frees_the_character_early():
    p = landing()
    stuck = reach.compute(p, 7, edges=(-20.0, 20.0))        # edge too far away
    cancelled = reach.compute(p, 7, edges=(-20.0, 3.0))
    assert not (stuck <= 7).any()
    assert (cancelled <= 7).any()


def test_no_edge_cancel_when_sliding_the_other_way_or_without_edges():
    assert area(landing(), 7) == 0
    assert area(landing(-2.0), 7, edges=(-40.0, 3.0)) == 0


def test_wavedash_off_a_platform_drops():
    p = player(melee.Character.FOX, y=27.0)
    flat = reach.compute(p, 25, enabled={"wavedash", "landinglag"})
    edge = reach.compute(p, 25, enabled={"wavedash", "landinglag"}, edges=(-4.0, 4.0))
    low = slice(0, int((-15 - reach.Y_MIN) / reach.CELL))     # well below the platform
    assert (edge[low] <= 25).sum() > (flat[low] <= 25).sum()


def test_reads_floor_edges_across_joined_lines():
    game = fake()
    put = poke(game)
    assert game.floor_edges(1) is None
    fp = game.fighter(1)
    points, lines, data = 0x80900000, 0x80901000, 0x80902000
    put(memory.STAGE_POINTS, "I", points)
    put(memory.STAGE_LINES, "I", lines)
    put(fp + memory.FLOOR_LINE, "I", 0)
    for i, x in enumerate((-60.0, 0.0, 60.0, 60.0)):
        put(points + 0x18 * i + 8, "2f", x, 0.0 if i < 3 else -20.0)
    # two floor lines end to end, then a wall going down
    for i, (v0, v1, prev, nxt, kind) in enumerate(((0, 1, -1, 1, 1), (1, 2, 0, 2, 1),
                                                   (2, 3, 1, -1, 4))):
        put(data + 0x10 * i, "2H4h", v0, v1, prev, nxt, -1, -1)
        put(lines + 8 * i, "2I", data + 0x10 * i, memory.LINE_ENABLED | kind)
    assert game.floor_edges(1) == (-60.0, 60.0)
    put(fp + 0xE0, "I", 1)                                    # airborne
    assert game.floor_edges(1) is None


# -- hop heights and shieldstun -------------------------------------------------

def test_short_and_full_hop_switch_separately():
    p = player(melee.Character.FOX, 179)
    def height(enabled):
        grid = reach.compute(p, 20, enabled=enabled, off=moves.expand(["specials", "grabs"]))
        return np.flatnonzero((grid <= 20).any(axis=1)).max()
    both = {"shorthop", "fullhop", "shield"}
    assert height(both) == height(both - {"shorthop"}) > height(both - {"fullhop"})
    assert height(both - {"fullhop"}) > height({"shield"})


def test_shieldstun_delays_everything_out_of_shield():
    p = player(melee.Character.FOX, 181)
    free = reach.compute(p, 20)
    stuck = reach.compute(p, 20, stun=6)
    assert stuck.min() == free.min() + 6
    assert np.array_equal(reach.compute(p, 20, enabled=reach.ALL - {"shieldstun"}, stun=6), free)


def test_reads_shieldstun_from_the_animation():
    game = fake(action=181)
    put = poke(game)
    fp = game.fighter(1)
    assert game.shield_stun(1) == 0
    gobj = game.u32(fp)
    put(gobj + 0x28, "I", 0x80A00000)                        # root joint
    put(0x80A00000 + 0x10, "I", 0x80A00100)                  # its child holds the animation
    put(0x80A00100 + 0x7C, "I", 0x80A00200)
    put(0x80A00200 + 0x0C, "f", 19.0)                        # length
    put(fp + 0x89C, "f", 19.1 / 8)                           # sped up to last 8 frames
    assert game.shield_stun(1) == 8
    put(fp + 0x894, "f", 3 * 19.1 / 8)
    assert game.shield_stun(1) == 5
    put(fp + 0x10, "I", 179)
    assert game.shield_stun(1) == 0


@pytest.mark.parametrize("char", stats.CHARACTERS)
def test_aerials_from_a_plain_hop_are_drawn(char):
    only_aerials = moves.expand(["ground", "smashes", "grabs", "specials", "other"])
    for hop in ("shorthop", "fullhop"):
        grid = reach.compute(player(char), 25, enabled={hop}, off=only_aerials)
        assert (grid <= 25).any(), hop


def test_accepts_vanilla_and_training_mode_only():
    def disc(game, revision=2):
        header = game + b"\x00" + bytes([revision])
        return lambda address, size: header[address - 0x80000000:][:size]

    for game in (b"GALE01", b"GTME01"):
        overlay.check_game(disc(game))
    for bad in (disc(b"GALJ01"), disc(b"GALE01", 0)):
        with pytest.raises(SystemExit):
            overlay.check_game(bad)


def test_menu_choices_are_capitalized_and_still_set_the_option():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--contrast", "bands", "--cover", "screen"])
    w = panel.make_panel(args, lambda: None)
    find = lambda name: w.findChild(QtWidgets.QComboBox, name)
    assert find("contrast").currentText() == "Bands" and find("cover").currentText() == "Screen"
    for name, choices in (("contrast", ("normal", "high", "bands", "border")), ("region", ("all", "overlap", "exclusion")),
                          ("show", ("fill", "outline", "both")),
                          ("cover", ("game", "window", "screen")), ("display", ("heatmap", "bubble", "both")),
                          ("bubble", ("habits", "payoff", "style", "time")),):
        box = find(name)
        assert all(word[0].isupper() or word == "or" for i in range(box.count()) for word in box.itemText(i).split())
        seen = []
        for i in reversed(range(box.count())):
            box.setCurrentIndex(i)
            seen.append(getattr(args, name))
        assert sorted(seen) == sorted(choices) and app


def test_overlap_is_where_both_can_hit():
    never = reach.NEVER
    a, b = np.full((40, 60), never, np.uint16), np.full((40, 60), never, np.uint16)
    a[10:20, 20:40], b[10:20, 20:40] = 3, 5
    both = common.overlap([(1, 0.0, 0.0, a), (2, 10.0, 2.0, b)], 1.0)            # port 2 stands 10 right and 2 up
    want = np.full_like(a, never)
    want[12:20, 30:40] = 5                                                       # the later of the two
    assert (both == want).all()
    assert (common.overlap([(1, 0.0, 0.0, a), (1, 0.0, 0.0, b)], 1.0) == never).all()          # Ice Climbers: one player
    assert (common.overlap([(1, 0.0, 0.0, a), (2, 500.0, 0.0, b)], 1.0) == never).all()        # far apart
    three = common.overlap([(1, 0.0, 0.0, a), (2, 0.0, 0.0, b), (3, 0.0, 0.0, b + 1 * (b < never))], 1.0)
    assert three[15, 30] == 5                                                    # the first two to get there


def overlapping(gap, *options):
    fox, falco = melee.Character.FOX, melee.Character.FALCO
    s = overlay.Source(fake(0x02, ((1, fox, 0.0), (2, falco, float(gap)))), overlay.parse(
        ["--delay", "0", "--region", "overlap", "--window", "12", *options]))
    return s, s.next()


def test_overlap_display():
    s, (_, layers) = overlapping(30)
    assert [bool(image.size) for _, image, *_ in layers] == [True, False] and s.overlapping is True
    alone = overlay.Source(fake(0x02, ((1, melee.Character.FOX, 0.0), (2, melee.Character.FALCO, 30.0))),
                           overlay.parse(["--delay", "0", "--window", "12"])).next()[1]
    drawn = lambda layer: np.count_nonzero(layer[1][..., 3])
    assert 0 < drawn(layers[0]) < min(map(drawn, alone))                         # smaller than either reach
    far, (_, none) = overlapping(200)
    assert not any(image.size for _, image, *_ in none) and far.overlapping is False
    one, _ = overlapping(30, "--ports", "1")
    assert one.overlapping is False


def test_overlap_follows_when_only_the_second_player_moves():
    s, (_, before) = overlapping(30)
    s.game = fake(0x02, ((1, melee.Character.FOX, 0.0), (2, melee.Character.FALCO, 36.0)))
    after = s.next()[1]
    assert np.count_nonzero(after[0][1][..., 3]) < np.count_nonzero(before[0][1][..., 3])


def test_exclusion_is_where_only_one_can_hit():
    never = reach.NEVER
    a, b = np.full((40, 60), never, np.uint16), np.full((40, 60), never, np.uint16)
    a[10:20, 20:40], b[10:20, 20:40] = 3, 9
    reaches = [(1, 0.0, 0.0, a), (2, 10.0, 0.0, b)]
    mine, theirs = (common.contested(reaches, k, 10, 1.0) for k in (0, 1))
    assert np.argwhere(mine).min(0).tolist() == [10, 30] and np.argwhere(mine).max(0).tolist() == [19, 49]
    assert (mine & (a <= 10)).sum() == (theirs & (b <= 10)).sum() == 100        # the same shared patch, from each side
    assert not common.contested(reaches, 0, 8, 1.0).any()                       # the other needs 9 frames
    assert not common.contested([(1, 0.0, 0.0, a), (1, 0.0, 0.0, b)], 0, 10, 1.0).any()       # Ice Climbers


def test_all_is_overlap_and_exclusion_together():
    """Nothing is lost or counted twice: what each can hit is the shared part plus their own."""
    drawn = lambda layer: np.count_nonzero(layer[1][..., 3])
    area = {}
    for region in ("all", "overlap", "exclusion"):
        s, (_, layers) = overlapping(30, "--region", region, "--show", "fill", "--no-grab-colour", "--outline-cell", "3")
        area[region] = [drawn(l) for l in layers]
        assert s.overlapping is (None if region == "all" else True)
    for whole, own in zip(area["all"], area["exclusion"]):
        assert 0 < own < whole and abs(whole - own - area["overlap"][0]) < .03 * whole
    far, (_, layers) = overlapping(200, "--region", "exclusion")
    assert all(image.size for _, image, *_ in layers)                           # too far apart: all of it is their own


def test_region_choice_goes_with_the_bubble():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s, (_, layers) = overlapping(30, "--display", "both", "--bubble", "time")
    assert s.overlapping and s.one.bubble and sum(bool(image.size) for _, image, *_ in layers) == 1
    box = panel.make_panel(s.args, lambda: None)
    pick = box.findChild(QtWidgets.QComboBox, "region")
    assert pick.currentText() == "Show Overlap Only" and pick.parent().objectName() == "heatmap_group"
    pick.setCurrentIndex(0)
    _, layers = s.next()
    assert s.overlapping is None and all(image.size for _, image, *_ in layers)          # both heatmaps are back
    pick.setCurrentIndex(2)
    _, layers = s.next()
    assert s.overlapping and all(image.size for _, image, *_ in layers)
    s.args.display = "bubble"
    s.next()
    assert not s.overlapping and app


def headline(text):
    """Whether every significant word is capitalized. Units in brackets, such as (px), are left alone."""
    small = {"a", "an", "the", "and", "or", "but", "of", "in", "on", "for", "to", "at", "by", "as"}
    words = [w for w in text.replace("-", " ").split() if w not in ("(px)", "(%)")]
    words = [w.strip("()?:,") for w in words]
    return all(w[0].isupper() or w[0].isdigit() or w in small and 0 < i < len(words) - 1 for i, w in enumerate(words) if w)


def test_every_setting_has_headline_capitals():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert headline("Keep For (Seconds)") and headline("Show Trajectory for No DI") and headline("Window Down (px)")
    assert not headline("Frames ahead") and not headline("Frames Of stun")
    box = panel.make_panel(overlay.parse([]), lambda: None)
    texts = [w.text() for w in box.findChildren(QtWidgets.QAbstractButton)]
    texts += [w.title() for w in box.findChildren(QtWidgets.QGroupBox)]
    texts += [w.text() for w in box.findChildren(QtWidgets.QLabel) if w.objectName() != "combo_note"]
    for combo_box in box.findChildren(QtWidgets.QComboBox):
        texts += [combo_box.itemText(i) for i in range(combo_box.count()) if "#" not in combo_box.itemText(i)]
    texts = [t for t in texts if t and not t.endswith(".")]
    assert len(texts) > 90 and [t for t in texts if not headline(t)] == [] and app


def test_where_the_sections_live():
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    box = panel.make_panel(overlay.parse(["--display", "bubble"]), lambda: None)
    box.show()
    head = lambda name: box.findChild(QtWidgets.QToolButton, f"{name}_head")
    assert head("detail").parent().objectName() == head("sizing").parent().objectName() == "picture_group"
    assert head("detail").isVisible() and head("data_group") is None
    assert box.findChild(QtWidgets.QCheckBox, "stun").text() == "Frames of Stun Remaining" and app
