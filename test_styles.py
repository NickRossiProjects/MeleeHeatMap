"""Play style, live and from replays."""
import melee
import pytest

import bubble
import events
import overlay
import styles
from test_overlay import fake, player

FOX, FALCO = melee.Character.FOX, melee.Character.FALCO
TILT = 57


def play(mine, theirs=None, start=0.0, gap=30.0, speed=0.0, back=0.0, foe_from=None, touch=False, **kw):
    """I begin a down tilt on frame `mine`, moving at `speed`. They begin one on `theirs`, after I back off by `back`."""
    s, x = styles.Styles(), start
    for f in range(400, 520):
        n = f - 400
        if theirs is not None and theirs - 15 <= n < theirs:
            x -= back / 15
        if mine - 8 <= n < mine + 12:
            x += speed
        me = player(FOX, TILT if mine <= n < mine + 28 else 14, x=x, action_frame=n - mine + 1 if mine <= n < mine + 28 else 1)
        on = theirs is not None and theirs <= n < theirs + 28
        foe = player(FALCO, TILT if on else 14, x=start + gap, action_frame=n - theirs + 1 if on else 1)
        if touch and on and n == theirs + 9:
            me.hitlag_left = foe.hitlag_left = 3
        kind = s.update(n / 60, f, me, {(2, 0): foe})
        if kind:
            return kind, s
    return None, s


def test_each_style():
    assert play(60)[0] == "wall" and play(60, speed=1.0)[0] == "in" and play(60, gap=12)[0] == "close"
    assert play(60, gap=12, speed=-.5)[0] == "wall"                              # backing off with a move out
    assert play(60, theirs=40)[0] == "punish" and play(60, theirs=40, back=12)[0] == "bait"


def test_what_is_not_a_punish():
    assert play(43, theirs=40)[0] == "wall"                                      # their hitbox was not out yet
    assert play(60, theirs=40, touch=True)[0] == "wall"                          # it did not miss
    assert play(60, theirs=40, gap=70)[0] == "wall"                              # nowhere near me


def test_the_mix_and_a_new_game():
    kind, s = play(60, speed=1.0)
    share, n = s.mix()
    assert n == 1 and share["in"] == 1 and sum(share.values()) == 1 and s.shown(72 / 60) == "in" and s.shown(99) is None
    s.update(5, 900, player(FOX), {(2, 0): player(FALCO, x=30.0)})               # moved within a replay
    assert s.mix()[1] == 1
    s.update(6, 3, player(FOX), {(2, 0): player(FALCO, x=30.0)})                 # another game
    assert s.mix()[1] == 0 and set(s.mix()[0].values()) == {0.0}


def test_both_programs_use_the_same_rules():
    for name in ("STYLES", "BEFORE", "AFTER", "INTO", "BACK_OFF", "NEARBY", "RETREAT", "LOOK_BACK", "LATER", "NEAR_ME", "LONGEST",
                 "SPARE"):
        assert getattr(styles, name) == getattr(events, name), name
    assert set(styles.NO_STYLE) == set(events.NO_STYLE)
    for row in [(t, d, m, b) for t in (-9, 0, 9, 11) for d in (5, 25) for m in (0, 1) for b in (0, 9)]:
        assert styles.style_of(*row) == events.style_of(*row)


def test_edgeguarding_and_grabs_have_no_style():
    s = styles.Styles()
    for f in range(400, 460):
        me = player(FOX, 212 if f >= 420 else 14, action_frame=max(f - 419, 1))
        assert s.update(f / 60, f, me, {(2, 0): player(FALCO, x=30.0)}) is None
    s = styles.Styles()
    for f in range(400, 460):
        me = player(FOX, TILT if f >= 420 else 14, action_frame=max(f - 419, 1))
        assert s.update(f / 60, f, me, {(2, 0): player(FALCO, x=30.0, off_stage=True)}) is None


@pytest.mark.parametrize("second", [0, 2])
def test_it_is_drawn(monkeypatch, second):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = overlay.Source(fake(0x02, ((1, FOX, 0.0), (2, FALCO, 30.0))), overlay.parse(
        ["--delay", "0", "--display", "bubble", "--bubble", "style", "--second", str(second)]))
    s.next()
    assert s.one.kind == "style" and s.one.bubble is None
    s.one.data = {"styles": {str(FOX.value): dict(zip(styles.STYLES, (.3, .27, .17, .09, .17)))}}
    s.one.style.counts.update(["wall", "in", "in"])
    s.one.style.last = overlay.time.monotonic(), "wall"
    w = overlay.make_widget(s, s.args)
    w.resize(730, 600)
    w.frame = s.next()
    assert s.one.flash[0] == "WALLING" and s.one.mix[1] == 3 and s.one.mix[2]["wall"] == .3
    assert bool(s.two.mix) == bool(second) and not any("No usual" in n for n in s.one.notes)
    img = QtGui.QImage(730, 600, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor(45, 50, 70))
    w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
    colours = {img.pixelColor(i, j).getRgb()[:3] for i in range(0, 300, 2) for j in range(50, 300, 2)}
    assert styles.COLOURS["in"] in colours and app


def test_a_character_without_saved_styles():
    assert bubble.styles_in({}, 1) == bubble.styles_in({"styles": {"22": {"wall": .4}}}, 1) == {}
    assert bubble.styles_in({"styles": {"22": {"wall": .4}}}, 22) == {"wall": .4}
