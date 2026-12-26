"""Tests for the window shown until a game is running."""
import overlay
import waiting


def test_waits_until_there_is_a_game(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    tries = []

    def connect():
        tries.append(1)
        if len(tries) == 1:
            raise SystemExit("Dolphin is not running.")
        if len(tries) == 2:
            raise RuntimeError("cannot read yet")
        return "game"
    before = set(app.topLevelWidgets())
    assert waiting.wait_for_game(connect, "Test", every=5) == "game" and len(tries) == 3
    assert set(app.topLevelWidgets()) <= before               # gone, not left for another thread to clean up
    assert waiting.wait_for_game(lambda: "at once", "Test") == "at once"


def test_can_be_closed_while_waiting(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def connect():
        raise SystemExit("Dolphin is not running.")

    def leave():
        box = next(w for w in app.topLevelWidgets() if w.isVisible() and w.windowTitle() == "Test")
        assert box.findChild(QtWidgets.QLabel, "status").text() == "Dolphin is not running."
        box.findChild(QtWidgets.QPushButton, "quit").click()
    QtCore.QTimer.singleShot(30, leave)
    assert waiting.wait_for_game(connect, "Test", every=5) is None


def test_replays_can_be_analyzed_while_waiting(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    opened, ready = [], []

    def connect():
        if not ready:
            raise SystemExit("Dolphin is not running.")
        return "game"

    def press():
        box = next(w for w in app.topLevelWidgets() if w.isVisible() and w.windowTitle() == "Test")
        assert not box.isModal()                                  # or the analyzer's window could not be used
        box.findChild(QtWidgets.QPushButton, "analyze").click()
        ready.append(1)
    QtCore.QTimer.singleShot(30, press)
    assert waiting.wait_for_game(connect, "Test", every=5, tool=lambda: opened.append(1)) == "game" and opened == [1]


def test_errors_are_shown_and_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda *a: shown.append(a[2]))
    monkeypatch.setattr(waiting, "LOG", tmp_path / "x" / "error.log")
    waiting.report(SystemExit("Pick another port."), "Test")
    assert shown == ["Pick another port."] and not waiting.LOG.exists()
    waiting.report(ValueError("odd"), "Test")
    assert "ValueError: odd" in shown[1] and "ValueError: odd" in waiting.LOG.read_text()


def test_self_test(monkeypatch, tmp_path):
    import sys
    import types
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setitem(sys.modules, "dolphin_memory_engine", types.SimpleNamespace(is_hooked=lambda: False))
    out = tmp_path / "out.txt"
    assert overlay.self_test(out) and "FAILED" not in out.read_text() and "heatmap ok" in out.read_text()


def test_stays_open_between_games(monkeypatch):
    """Two games close by themselves, the settings carry over, and closing the settings window ends it."""
    import sys
    import types
    from PySide6 import QtCore, QtWidgets
    from test_overlay import fake
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    unhooked, games, seen, before = [], [], [], set(app.topLevelWidgets())
    monkeypatch.setitem(sys.modules, "dolphin_memory_engine", types.SimpleNamespace(un_hook=lambda: unhooked.append(1)))
    monkeypatch.setattr(overlay.sys, "argv", ["overlay.py", "--rect", "0,0,640,480"])
    real_wait, spots, windows = waiting.wait_for_next, [], []
    monkeypatch.setattr(waiting, "wait_for_next", lambda c, w: real_wait(c, w, 10))

    def connect():
        game = fake()
        games.append(game)
        settings = lambda: next(w for w in app.topLevelWidgets() if "Settings" in w.windowTitle() and w not in before)
        box = lambda: settings().findChild(QtWidgets.QSpinBox, "window")
        def look():
            window = settings()
            windows.append(window)
            spots.append((window.pos().x(), window.pos().y(), window.isVisible(), window.windowTitle(),
                          window.findChild(QtWidgets.QToolButton, "sizing_head").isChecked()))
            window.move(123, 45)                                             # put aside, with a section opened
            window.findChild(QtWidgets.QToolButton, "sizing_head").setChecked(True)
        QtCore.QTimer.singleShot(100, look)
        if len(games) < 3:
            def leave():
                seen.append(box().value())
                box().setValue(box().value() + 5)
                game.read = lambda a, n: (_ for _ in ()).throw(RuntimeError("closed"))
            QtCore.QTimer.singleShot(150, leave)
        else:
            QtCore.QTimer.singleShot(150, lambda: (seen.append(box().value()), settings().close()))
        return 1, game
    monkeypatch.setattr(overlay, "connect", connect)
    overlay.main()
    assert seen == [7, 12, 17] and len(games) == len(unhooked) == 3
    assert set(app.topLevelWidgets()) <= before
    assert windows[0] is windows[1] is windows[2] and spots[0][4] is False           # one window all along
    assert spots[1] == spots[2] == (123, 45, True, f"Bubble Theory v{overlay.common.VERSION} Settings", True)


def test_quit_while_waiting_for_the_next_game(monkeypatch):
    import sys
    import types
    from PySide6 import QtCore, QtWidgets
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setitem(sys.modules, "dolphin_memory_engine", types.SimpleNamespace(un_hook=lambda: None))
    monkeypatch.setattr(overlay.sys, "argv", ["overlay.py", "--rect", "0,0,640,480"])
    runs = []
    monkeypatch.setattr(overlay, "connect", lambda: (1, None))
    monkeypatch.setattr(overlay, "run", lambda *a: runs.append(1) or True)
    settings = lambda: next(w for w in app.topLevelWidgets() if w.isVisible() and w.windowTitle().startswith("Waiting for a Game"))
    seen = []
    def leave():
        seen.append((settings().windowTitle(), app.activeModalWidget()))
        settings().close()
    QtCore.QTimer.singleShot(60, leave)
    overlay.main()
    assert runs == [1] and "Settings" in seen[0][0] and seen[0][1] is None
    monkeypatch.setattr(overlay.sys, "argv", ["overlay.py", "--rect", "0,0,640,480", "--no-panel"])      # nothing else to close
    QtCore.QTimer.singleShot(60, lambda: next(
        b for w in app.topLevelWidgets() if w.isVisible() and (b := w.findChild(QtWidgets.QPushButton, "quit"))).click())
    overlay.main()
    assert runs == [1, 1]


def test_version_is_in_the_changelog():
    from pathlib import Path
    assert f"- **v{overlay.common.VERSION}** " in Path(overlay.__file__).with_name("CHANGELOG.md").read_text(encoding="utf-8")
