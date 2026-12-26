"""Tests for the reaction range, with fake game memory."""
import json

import melee
import numpy as np
import pytest

import bubble
import overlay
import reach
from test_overlay import fake, player

FOX, FALCO = melee.Character.FOX, melee.Character.FALCO


def threat(p, frames):
    return bubble.radii(reach.compute(p, frames, cell=bubble.CELL), frames)


def source(gap, *options, mode=0x02, action=14, first=1):
    args = overlay.parse(["--delay", "0", "--display", "bubble", "--bubble", "time",
                          "--react-first", "15",
                          "--react", "20", *options])
    s = overlay.Source(fake(mode, ((first, FOX, 0.0), (3 - first, FALCO, gap)), action), args)
    s.next()
    return s


@pytest.mark.parametrize("facing", [True, False])
@pytest.mark.parametrize("gap", [-70, -45, -25, 25, 45, 70])
def test_it_agrees_with_what_the_opponent_can_reach(gap, facing):
    """The turned-round shape must give the same answer as asking the heatmap directly."""
    them, me = player(FALCO, x=gap, facing=facing), player(FOX, x=0.0)
    r = threat(them, 20)
    here = bubble.contains(bubble.around_me(r, me), (gap, bubble.CHEST))
    theirs = np.array((gap, bubble.CHEST)) + bubble.RAYS * r[:, None]
    assert here == bubble.contains(theirs, (0.0, bubble.CHEST))


def test_three_states_by_distance():
    seen = [source(gap).one.bubble[2] for gap in range(8, 100, 4)]
    assert seen[0] == 0 and seen[-1] == 2 and 1 in seen
    assert seen == sorted(seen)                                   # red, then amber, then clear


def test_slower_reactions_make_it_bigger():
    span = lambda *o: np.ptp(source(90, *o).one.bubble[1][:, 0])
    assert span("--react", "14") < span("--react", "20") < span("--react", "28")


def test_it_is_about_me_and_not_my_character():
    s = source(30, "--me", "1")
    middle = s.one.bubble[1][:, 0].min() < 0 < s.one.bubble[1][:, 0].max()
    assert middle and set(s.one.threats) == {(2, 0)}                 # only the opponent's options matter
    assert set(source(30, "--me", "2").one.threats) == {(1, 0)}


def test_it_closes_while_they_are_stuck():
    assert threat(player(FALCO, 64), 15).max() < threat(player(FALCO), 15).max()
    assert not bubble.radii(np.full((50, 50), reach.NEVER), 10).any()


def test_nothing_online_or_alone():
    s = source(20, mode=0x08)
    assert s.next() is None and s.one.bubble is None
    assert source(20, "--display", "heatmap").one.bubble is None


def test_easing_does_not_depend_on_refresh_rate():
    old, new = np.zeros(72), np.full(72, 40.0)
    two = bubble.blend(bubble.blend(old, new, 1 / 60), new, 1 / 60)
    assert np.allclose(bubble.blend(old, new, 2 / 60), two) and 0 < two[0] < 40


def test_loading(tmp_path):
    f = tmp_path / "ranges.json"
    for text in ("{broken", '{"habits": null}', "[]"):
        f.write_text(text)
        assert bubble.habits_in(bubble.players([f])["me"]) == {}


def test_other_players(tmp_path, monkeypatch):
    mine = tmp_path / "ranges.json"
    mine.write_text(json.dumps({"react": 20, "react_first": 15, "habits": {"1": HABITS}}))
    (tmp_path / "players").mkdir()
    theirs = {"code": "ABCD#123", "react": 24, "react_first": 18, "habits": {"22": {**HABITS, "commit": 30.0}}}
    (tmp_path / "players" / "ABCD-123.json").write_text(json.dumps(theirs))
    monkeypatch.setattr(bubble.players, "__defaults__", ((mine,),))
    assert list(bubble.players()) == ["me", "ABCD#123"]
    args = overlay.parse(["--player", "ABCD#123"])
    assert (args.react_first, args.react) == (15, 20)            # the same for everyone, whatever was measured
    s = overlay.Source(fake(0x02, ((1, FOX, 0.0), (2, FALCO, 28.0)), 178), overlay.parse(
        ["--display", "bubble", "--delay", "0", "--player", "ABCD#123", "--me", "2"]))
    s.one.were = {(1, 0): 14}
    s.next()
    assert s.one.bubble[2] == 0 and np.ptp(s.one.bubble[0][:, 0]) == pytest.approx(60)
    assert s.one.notes[1] == "FOX shields: they usually attack more"
    s.args.player, s.args.me = "me", 1                          # changed while running
    s.next()
    assert np.ptp(s.one.bubble[0][:, 0]) == pytest.approx(48)
    with pytest.raises(SystemExit):
        overlay.parse(["--player", "NOBODY#1"])

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    import panel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse([])
    box = panel.make_panel(args, lambda: None)
    box.findChild(QtWidgets.QComboBox, "player").setCurrentIndex(1)
    assert (args.player, args.react, args.react_first) == ("ABCD#123", 20, 15) and app


def test_background_mode():
    s = source(20)
    s = overlay.Source(s.game, s.args, background=True)
    try:
        for _ in range(300):
            s.next()
            if s.one.bubble:
                break
            overlay.time.sleep(.01)
        assert s.one.bubble
    finally:
        s.close()


@pytest.mark.parametrize("name, value", [("react", 25), ("react_first", 12), ("me", 2)])
def test_panel_changes_settings(name, value, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    import panel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse([])
    box = panel.make_panel(args, lambda: None)
    box.findChild(QtWidgets.QSpinBox, name).setValue(value)
    box.findChild(QtWidgets.QComboBox, "display").setCurrentIndex(1)
    assert getattr(args, name) == value and args.display == "bubble" and app


def test_it_is_drawn(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = source(15)
    w = overlay.make_widget(s, s.args)
    w.resize(730, 600)
    w.frame = s.next()
    img = QtGui.QImage(730, 600, QtGui.QImage.Format_ARGB32)
    img.fill(0)
    w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
    at = overlay.project(w.frame[0], [(6, 9, 0)], s.args.picture_aspect)[0] * (730, 600)
    c = img.pixelColor(*map(int, at))
    assert c.alpha() > 40 and c.red() > c.green() and app


HABITS = {"step": 5, "commit": 24.0, "mixed": 37.0,
          "bands": [[["attack", .7], ["shield", .1]]] * 5 + [[["dash in", .5], ["jump", .2]]] * 10,
          "responses": [["shield", 0, 90, 133, ["attack more"]], ["jump", 0, 90, 254, []],
                        ["attack", 0, 90, 699, ["attack less"]], ["attack", 0, 20, 170, ["shield more"]]]}


def habit_source(gap, *options):
    s = source(gap, "--bubble", "habits", *options)
    s.one.habits = {FOX.value: HABITS}
    s.next()
    return s


def test_rings_sit_at_my_distances():
    assert [habit_source(gap).one.bubble[2] for gap in (10, 23, 25, 36, 38, 80)] == [0, 0, 1, 1, 2, 2]
    inner, outer, _ = habit_source(50).one.bubble
    assert inner[:, 0].max() == pytest.approx(24) and outer[:, 0].min() == pytest.approx(-37)
    assert habit_source(12).one.notes == ["12 units, usually: attack 70%, shield 10%"]
    assert "too few" in habit_source(100).one.notes[0]


def test_response_is_shown_when_they_act():
    s = habit_source(12)
    for action, text in ((178, "FALCO shields: you usually attack more"),
                         (24, "FALCO jumps: no clear response"),
                         (65, "FALCO attacks: you usually shield more"),     # the closest match wins
                         (212, "FALCO grabs: too few examples")):
        s.game = fake(0x02, ((1, FOX, 0.0), (2, FALCO, 12)), action)
        s.next()
        assert s.one.notes[1] == text
    s.next()                                                     # holding it is not a new option
    s.one.said = s.one.said[0] - 2, s.one.said[1]
    s.next()
    assert len(s.one.notes) == 1


@pytest.mark.parametrize("kind", ["habits", "time"])
@pytest.mark.parametrize("ports", [["1"], ["2"], ["3"]])
def test_port_ticks_do_not_affect_the_bubble(kind, ports):
    every, some = (source(20, "--bubble", kind, "--me", "2", *o) for o in ((), ("--ports", *ports)))
    for s in (every, some):
        s.one.habits = {FALCO.value: HABITS}
        s.next()
        s.next()
    assert some.one.kind == kind and some.one.bubble[2] == every.one.bubble[2]
    assert np.allclose(some.one.bubble[1], every.one.bubble[1], atol=3)


def test_port_ticks_still_choose_the_heatmaps():
    s = source(20, "--display", "both", "--ports", "2")
    assert [bool(image.size) for _, image, *_ in s.next()[1]] == [False, True]


def test_rings_stay_without_an_opponent(monkeypatch):
    s = habit_source(12)
    s.game = fake(0x02, ((1, FOX, 0.0),))
    frame = s.next()
    assert s.one.bubble[2] is None and np.ptp(s.one.bubble[0][:, 0]) == pytest.approx(48) and s.one.notes == []
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = overlay.make_widget(s, s.args)
    w.resize(730, 600)
    w.frame = frame
    img = QtGui.QImage(730, 600, QtGui.QImage.Format_ARGB32)
    img.fill(0)
    w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
    at = overlay.project(frame[0], [(0, 12, 0)], s.args.picture_aspect)[0] * (730, 600)
    assert img.pixelColor(*map(int, at)).alpha() > 20 and app


@pytest.mark.parametrize("kind", ["habits", "time"])
def test_two_bubbles_match_each_on_its_own(kind):
    def run(*o):
        s = source(20, "--bubble", kind, *o)
        for b in (s.one, s.two):
            b.habits = {FOX.value: HABITS, FALCO.value: {**HABITS, "commit": 30.0}}
        for _ in range(3):
            s.next()
        return s
    both, alone = run("--second", "2"), run("--me", "2")
    assert run().two.bubble is None and run("--second", "1").two.bubble is None      # off, or same port
    assert both.one.kind == both.two.kind == kind
    assert both.two.bubble[2] == alone.one.bubble[2]
    if kind == "habits":
        widths = [np.ptp(b.bubble[0][:, 0]) for b in (both.one, both.two)]
        assert widths == [pytest.approx(48), pytest.approx(60)]
    else:                                        # each is shaped by the other player
        assert set(both.one.threats) == {(2, 0)} and set(both.two.threats) == {(1, 0)}


def test_two_are_drawn_in_port_colours(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = source(60, "--bubble", "habits", "--second", "2")
    s.one.habits = s.two.habits = {FOX.value: HABITS, FALCO.value: HABITS}
    w = overlay.make_widget(s, s.args)
    w.resize(730, 600)
    w.frame = s.next()
    img = QtGui.QImage(730, 600, QtGui.QImage.Format_ARGB32)
    img.fill(0)
    w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
    at = overlay.project(w.frame[0], [(-6, 9, 0)], s.args.picture_aspect) * (730, 600)
    c = img.pixelColor(*map(int, at[0]))
    assert c.red() > c.blue() and app


def test_dash_direction():
    toward = player(FALCO, 20, x=30.0, facing=False)
    assert bubble.option(toward, 14, player(FOX)) == "dash in"
    assert bubble.option(player(FALCO, 20, x=30.0), 14, player(FOX)) == "dash away"
    assert bubble.option(toward, 20, player(FOX)) is None


def test_other_characters_keep_the_same_kind_of_bubble():
    """My port on a character without saved habits must not switch to the changing shape."""
    s = habit_source(30, "--me", "2")                            # port 2 is Falco, only Fox is saved
    assert s.one.kind == "habits" and "using FOX habits" in s.one.notes[-1]
    width = np.ptp(s.one.bubble[0][:, 0])
    s.game = fake(0x02, ((1, FOX, 0.0), (2, FALCO, 60)), 65)
    s.next()
    assert np.ptp(s.one.bubble[0][:, 0]) == pytest.approx(width) == pytest.approx(48)
    more = {**HABITS, "responses": [["shield", 0, 90, 900, []]]}
    assert bubble.habits_for({1: HABITS, 15: more}, 22)[1] == 1
    assert bubble.habits_for({1: HABITS, 15: more}, 15) == (more, None)


def test_without_any_habits_it_shows_reaction_time():
    s = source(20, "--bubble", "habits")
    s.one.habits = {}
    s.next()
    s.next()
    assert s.one.kind == "time" and s.one.bubble and "No spacing habits" in s.one.notes[0]



PAYOFF = {"payoff": {str(FOX.value): {"step": 5, "games": 100, "bands": [[3, .5, .2, 90]] * 4 + [[0, .2, .2, 40]] + [
    [-2, .1, .3, 40]] * 3 + [[None, 0, 0, 2]] * 2 + [[1, .3, .2, 30]] + [[None, 0, 0, 0]] * 7,
    "versus": {str(FALCO.value): {"games": 12, "bands": [[-1, .1, .2, 30]] * 18}}}}}


def test_zones_join_distances_that_go_alike():
    bands, step, note = bubble.payoff_in(PAYOFF, FOX, FALCO, matchups=False)
    assert bubble.zones(bands, step) == [(3, 0, 20), (0, 20, 25), (-2, 25, 40), (1, 50, 55)]       # a gap where it is unknown
    assert note == "Results: all matchups together"
    assert "from 12 games" in bubble.payoff_in(PAYOFF, FOX, FALCO)[2]
    assert "too few games against MARTH" in bubble.payoff_in(PAYOFF, FOX, melee.Character.MARTH)[2]
    assert bubble.payoff_in(PAYOFF, FALCO, FOX) is None and bubble.payoff_in({}, FOX, FALCO) is None


def test_where_attacks_pay_off(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    s = source(30, "--bubble", "payoff", "--alpha", "0", "--no-matchups", "--second", "2")
    s.one.data = s.two.data = PAYOFF
    w = overlay.make_widget(s, s.args)
    w.resize(730, 600)
    w.frame = s.next()
    assert [(level, here) for level, _, _, here in s.one.zones] == [(3, False), (0, False), (-2, True), (1, False)]
    assert s.one.notes[0] == "30 units: your attacks hit 10%, punished 30%" and not s.two.zones and not s.two.notes
    img = QtGui.QImage(730, 600, QtGui.QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
    cam = s.game.camera()
    def at(units):
        x, y = (overlay.project(cam, [(units, 8, 0)], 73 / 60) * (730, 600))[0]
        c = QtGui.QColor.fromRgba(img.pixel(int(x), int(y)))
        return c.alpha() and ("green" if c.green() > c.red() + 9 else "red" if c.red() > c.green() + 9 and c.green() < c.red() / 2 else "amber")
    assert (at(10), at(22.5), at(32), at(45), at(52)) == ("green", "amber", "red", 0, "green") and app
    s.args.matchups = True
    s.next()
    assert {level for level, *_ in s.one.zones} == {-1}
    s.one.data = {}
    s.next()
    assert not s.one.zones and "press Analyze Replays" in s.one.notes[0]


def test_label_without_an_outer_ring():
    assert bubble.label("habits", 2) == "movement range"
    assert bubble.label("habits", 2, False) == "outside commit range"
    assert bubble.label("time", 2, False) == "time to react" and bubble.label("habits", 0, False) == "commit range"


def test_panel_shows_only_what_matters(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    import panel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--display", "bubble"])
    box = panel.make_panel(args, lambda: None)
    box.show()
    seen = lambda name: box.findChild(QtWidgets.QWidget, name).isVisible()
    pick = lambda name, k: box.findChild(QtWidgets.QComboBox, name).setCurrentIndex(k)
    assert seen("bubble_group") and not any(map(seen, ("heatmap_group", "counted_group", "react", "player2")))
    pick("bubble", 1)                                            # where attacks pay off
    assert seen("matchups") and seen("player") and not seen("radius") and not seen("second_group")
    pick("bubble", 2)                                            # play style
    assert seen("second_group") and not seen("matchups")
    box.findChild(QtWidgets.QSpinBox, "second").setValue(2)
    assert seen("player") and seen("player2") and not seen("react") and not seen("counted_group")
    pick("bubble", 3)                                            # reaction time: nobody's own data
    assert all(map(seen, ("counted_group", "react", "react_first", "second"))) and not seen("player") and not seen("player2")
    pick("display", 0)                                           # heatmap
    assert seen("heatmap_group") and seen("counted_group") and not seen("bubble_group")
    pick("display", 2)
    assert seen("heatmap_group") and seen("bubble_group") and app


def test_reaction_time_is_the_same_for_everyone():
    """Measured times are not representative of a player, so two bubbles look the same distance ahead."""
    s = source(30, "--second", "2")
    for one, saved in ((s.one, 12), (s.two, 28)):
        one.data = {"react": saved, "react_first": saved - 5}
    s.next()
    assert s.one.spans() == s.two.spans() == (15, 20) == (bubble.QUICK, bubble.TYPICAL)
    assert overlay.parse(["--react", "10"]).react_first == 10


def test_foxs_laser_is_nothing_to_react_to():
    """It does not stun. It used to push the outer ring from about 58 to 71 units."""
    s = overlay.Source(fake(0x02, ((1, FALCO, 0.0), (2, FOX, 60.0))), overlay.parse(
        ["--delay", "0", "--display", "bubble", "--bubble", "time", "--react-first", "15", "--react", "20"]))
    s.next()
    along = [0, len(bubble.RAYS) // 2]                                # along the ground, both ways
    assert s.one.threats[2, 0][1][along].max() < 62 < 68 < threat(player(FOX), 20)[along].max()


def test_rings_of_a_matchup():
    versus = {str(FALCO.value): {"commit": 20.0, "mixed": 30.0, "step": 5, "bands": [[["grab", .9]]] * 15, "games": 12}}
    s = source(22, "--bubble", "habits")
    for own, commit, text in (({**HABITS, "versus": versus}, 20, ["Rings: against FALCO, from 12 games"]),
                              ({**HABITS, "versus": {}}, 24, ["Rings: all matchups together (too few games against FALCO)"]),
                              (HABITS, 24, [])):                                 # saved by an older analyzer
        s.one.habits = {FOX.value: own}
        s.next()
        assert np.ptp(s.one.bubble[0][:, 0]) == pytest.approx(2 * commit) and s.one.notes[1:] == text
        assert ("grab 90%" in s.one.notes[0]) == (commit == 20)
    s.one.habits = {FOX.value: {**HABITS, "versus": versus}}
    s.args.matchups = False
    s.next()
    assert np.ptp(s.one.bubble[0][:, 0]) == pytest.approx(48) and len(s.one.notes) == 1


def test_the_matchup_tick():
    from PySide6 import QtWidgets
    import panel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    args = overlay.parse(["--display", "bubble"])
    box = panel.make_panel(args, lambda: None)
    box.show()
    tick = box.findChild(QtWidgets.QCheckBox, "matchups")
    assert args.matchups and tick.isChecked() and tick.isVisible()
    tick.setChecked(False)
    assert not args.matchups
    box.findChild(QtWidgets.QComboBox, "bubble").setCurrentIndex(2)
    assert not tick.isVisible() and app


def test_each_ring_says_how_big_it_is(monkeypatch):
    s = habit_source(30)
    assert [(i, round(r)) for i, _, _, r in s.one.sizes] == [(0, 24), (1, 37)]
    assert s.one.sizes[0][1:3] == pytest.approx((0, bubble.CHEST + 24))                     # straight up
    for gap in (20, -20):
        t = source(gap)
        for i, x, y, r in t.one.sizes:                                                      # on the opponent's side
            assert np.sign(x) == np.sign(gap) and abs(x) == pytest.approx(r, abs=.6) and y == pytest.approx(bubble.CHEST, abs=2)
            assert np.hypot(t.one.bubble[i][:, 0] - x, t.one.bubble[i][:, 1] - y).min() < .1
        assert t.one.sizes
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = overlay.make_widget(s, s.args)
    w.resize(730, 600)
    w.frame = s.next()
    pictures = []
    for s.args.radius in (True, False):
        img = QtGui.QImage(730, 600, QtGui.QImage.Format_ARGB32)
        img.fill(0)
        w.render(img, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag(0))
        pictures.append(np.frombuffer(img.constBits(), np.uint8).reshape(600, 730, 4).copy())
    rows, cols = np.nonzero((pictures[0] != pictures[1]).any(axis=2))
    at = overlay.project(w.frame[0], [(0, bubble.CHEST + 24, 0)], s.args.picture_aspect)[0] * (730, 600)
    near = (np.abs(cols - at[0]) < 40) & (np.abs(rows - at[1]) < 15)
    assert near.sum() > 100 and np.abs(cols - at[0]).max() < 60 and app                     # only the labels differ
