"""pytest test_analyzer_window.py: the window that reads replays, and the processes behind it."""
import time

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore

import analyze
import analyzer
import overlay


class Event:
    def __init__(self):
        self.on = False

    def set(self):
        self.on = True

    def clear(self):
        self.on = False

    def is_set(self):
        return self.on


class Fake(QtCore.QObject):
    """An analysis that does nothing by itself."""
    said, moved = QtCore.Signal(str), QtCore.Signal(int, int, float)
    done, failed = QtCore.Signal(), QtCore.Signal(str)

    def __init__(self, args):
        super().__init__()
        self.args, self.stopping, self.hold, self.ended = args, Event(), Event(), False

    def stop(self):
        self.stopping.set()

    def finish(self):
        self.ended = True


@pytest.fixture
def qt(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qt, monkeypatch, tmp_path):
    monkeypatch.setattr(analyzer, "Work", Fake)
    w = analyzer.Window()
    w.folder.setText(str(tmp_path))
    return w


def test_options(window):
    args = window.options()
    assert args.code is args.look is args.since is None
    window.who.setCurrentIndex(1)
    assert window.options() == "Type the connect code."
    window.name.setText(" abcd#123 ")
    window.since.setText("2026-10-01")
    args = window.options()
    assert (args.code, args.look, args.since) == ("abcd#123", None, "2026-10-01")
    window.until.setText("yesterday")
    assert "2026-12-24" in window.options()
    window.start_or_stop()
    assert window.work is None and "2026-12-24" in window.log.toPlainText()
    window.until.clear()
    window.folder.clear()
    assert "folder" in window.options()


def test_success(window):
    saved = []
    window.saved.connect(lambda: saved.append(1))
    window.start_or_stop()
    assert window.go.text() == "Stop" and not window.form.isEnabled()
    window.work.said.emit("Reading 2 replays")
    window.work.moved.emit(1, 2, 90.0)
    assert (window.bar.value(), window.bar.maximum()) == (1, 2) and "2 min left" in window.bar.format()
    window.work.done.emit()
    assert window.go.text() == "Analyze" and window.form.isEnabled() and saved == [1]
    assert "Reading 2 replays" in window.log.toPlainText()


def test_stop_and_problems(window):
    window.start_or_stop()
    work = window.work
    window.start_or_stop()
    assert work.stopping.on and not window.go.isEnabled()
    work.failed.emit("Stopped.")
    assert "Stopped." in window.log.toPlainText() and window.go.isEnabled() and window.work is None


def test_waits_for_games(window):
    window.playing(True)
    window.start_or_stop()
    assert window.work.hold.on and window.bar.format() == analyzer.PAUSED
    window.during.setChecked(True)
    assert not window.work.hold.on and window.bar.format() != analyzer.PAUSED
    window.during.setChecked(False)
    window.playing(False)
    assert not window.work.hold.on
    window.playing(True)
    assert window.work.hold.on
    window.start_or_stop()                                    # stopping does not wait for the game to end
    window.playing(False)
    window.playing(True)
    assert not window.work.hold.on


def test_tool(qt, monkeypatch, tmp_path):
    monkeypatch.setattr(analyzer, "Work", Fake)
    before, saved = set(qt.topLevelWidgets()), []
    tool = analyzer.Tool(lambda: saved.append(1))
    tool.close()
    tool.playing(True)
    tool.open()
    window = tool.window
    window.folder.setText(str(tmp_path))
    assert window.isVisible() and window.in_game
    window.start_or_stop()
    window.close()                                            # goes on in the background
    tool.open()
    assert tool.window is window and window.work
    work = window.work
    tool.close()
    assert work.stopping.on and work.ended and set(qt.topLevelWidgets()) <= before


def run(work, seconds=60):
    told = []
    work.said.connect(told.append)
    work.failed.connect(told.append)
    work.done.connect(lambda: told.append("done"))
    end = time.time() + seconds
    while work.timer.isActive() and time.time() < end:
        work.listen()
        time.sleep(.02)
    assert not work.timer.isActive() and not work.process.is_alive()
    return told


def replays(tmp_path, monkeypatch, count=1):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))         # the other process has its own copy of everything
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    folder = tmp_path / "replays"
    folder.mkdir()
    for k in range(count):
        (folder / f"Game_20260101T{k:06}.slp").write_bytes(b"not a replay")
    return analyze.parser().parse_args([str(folder), "--code", "ABCD#123"])


def test_real_processes(qt, monkeypatch, tmp_path):
    told = run(analyzer.Work(replays(tmp_path, monkeypatch)))
    assert told == ["Reading 1 replays for ABCD#123", "Left out: 1 unreadable", "No usable singles games found."]


def test_real_pause_and_stop(qt, monkeypatch, tmp_path):
    work = analyzer.Work(replays(tmp_path, monkeypatch, 30))
    work.hold.set()
    end = time.time() + 6
    while time.time() < end:
        work.listen()
        time.sleep(.02)
    assert work.timer.isActive() and not list((tmp_path / "home").rglob("*.gz"))      # nothing is read meanwhile
    work.stop()
    assert run(work)[-1].startswith("Stopped.")


def test_real_end_while_paused(qt, monkeypatch, tmp_path):
    import psutil
    work = analyzer.Work(replays(tmp_path, monkeypatch))
    work.hold.set()
    time.sleep(3)
    family = psutil.Process(work.process.pid).children(recursive=True)
    work.process.kill()
    assert run(work)[-1].startswith("The analysis stopped unexpectedly")
    for p in family:                                                                  # its workers, left behind here
        try:
            p.kill()
        except psutil.Error:
            pass


def test_command_line_still_works(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["analyze.py", str(tmp_path)])
    with pytest.raises(SystemExit, match="No .slp files"):
        analyze.main()


def test_new_results_are_used_at_once(qt, monkeypatch):
    """No restart: the bubble reads the saved file again, and the settings offer anyone new."""
    import bubble
    import panel
    from test_bubble import PAYOFF, source
    monkeypatch.setattr(bubble, "players", lambda: {"me": {}})
    s = source(30, "--bubble", "payoff", "--no-matchups")
    s.one.load()
    s.next()
    assert not s.one.zones and "Analyze Replays" in s.one.notes[0]
    opened = []
    settings = panel.make_panel(s.args, lambda: None, lambda: opened.append(1))
    settings.findChild(QtWidgets.QPushButton, "analyze").click()
    assert opened == [1]

    monkeypatch.setattr(bubble, "players", lambda: {"me": PAYOFF, "ABCD#123": PAYOFF})
    overlay.new_results(s.args)
    settings.refill()
    s.next()
    assert s.one.zones
    box = settings.findChild(QtWidgets.QComboBox, "player")
    assert "ABCD#123" in [box.itemText(k) for k in range(box.count())]


def test_when_a_match_is_on():
    from types import SimpleNamespace
    game = SimpleNamespace(frames=lambda: 7, fighter=lambda port: port == 2)
    assert overlay.match_on(game, None) == (True, 7)
    assert overlay.match_on(game, 7) == (False, 7)                       # paused, or the replay is over
    game.fighter = lambda port: None
    assert overlay.match_on(game, 6) == (False, 7)                       # menus
