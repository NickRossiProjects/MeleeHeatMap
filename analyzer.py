"""The window that reads saved replays, so that the bubbles know how somebody plays.

The reading is done by another process at the lowest priority (analyze.background). In this one it would hold up
the drawing. It also stops for as long as a game is playing, unless asked not to.
"""
import multiprocessing
import re
import sys
import types
from contextlib import contextmanager

from PySide6 import QtCore, QtWidgets

DATE = re.compile(r"20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])")
SPAWN = multiprocessing.get_context("spawn")
PAUSED = "Paused while a game is playing"


@contextmanager
def light_start():
    """Keep the new process from loading the whole overlay first, which it does when run from the source."""
    main = sys.modules["__main__"]
    sys.modules["__main__"] = types.ModuleType("__main__")
    try:
        yield
    finally:
        sys.modules["__main__"] = main


class Work(QtCore.QObject):
    """An analysis under way. It tells what happens by signals."""
    said, moved = QtCore.Signal(str), QtCore.Signal(int, int, float)
    done, failed = QtCore.Signal(), QtCore.Signal(str)

    def __init__(self, args):
        super().__init__()
        import analyze
        self.stopping, self.hold = SPAWN.Event(), SPAWN.Event()
        self.pipe, theirs = SPAWN.Pipe(duplex=False)
        self.process = SPAWN.Process(target=analyze.background, args=(args, theirs, self.stopping, self.hold))
        with light_start():
            self.process.start()
        theirs.close()                             # so that the pipe ends with the other process
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.listen)
        self.timer.start(100)

    def listen(self):
        try:
            while self.pipe.poll():
                kind, *what = self.pipe.recv()
                if kind in ("done", "failed"):
                    self.finish()
                getattr(self, kind).emit(*what)
                if kind in ("done", "failed"):
                    return
        except (EOFError, OSError):
            self.finish()
            self.failed.emit("The analysis stopped unexpectedly. The replays read so far are kept, so try again.")

    def stop(self):
        self.stopping.set()
        self.hold.clear()                          # it only looks up between replays

    def finish(self):
        """End the other process and any that it started."""
        self.timer.stop()
        self.process.join(3)
        if self.process.is_alive():
            import psutil
            try:
                family = psutil.Process(self.process.pid)
                for p in (*family.children(recursive=True), family):
                    p.kill()
            except psutil.Error:
                pass
            self.process.join(3)
        self.pipe.close()


class Window(QtWidgets.QWidget):
    """Choose the replays and the player, then press Analyze. Closing it lets the analysis go on."""
    saved = QtCore.Signal()

    def __init__(self):
        super().__init__(None, QtCore.Qt.WindowStaysOnTopHint)       # like the settings, or it opens behind them
        import analyze
        self.analyze, self.work, self.in_game = analyze, None, False
        self.setWindowTitle("Analyze Replays")
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(16, 16, 16, 16)
        column.setSpacing(12)
        about = QtWidgets.QLabel("Reads your saved replays for Spacing Habits, Where Attacks Pay Off and Play Style. "
                                 "Everything stays on your computer.")
        about.setWordWrap(True)
        column.addWidget(about)

        self.form = QtWidgets.QWidget()
        rows = QtWidgets.QFormLayout(self.form)
        rows.setContentsMargins(0, 0, 0, 0)
        self.folder = QtWidgets.QLineEdit(str(analyze.default_folder() or ""))
        self.folder.setMinimumWidth(320)
        browse = QtWidgets.QPushButton("Browse")
        browse.clicked.connect(self.browse)
        line = QtWidgets.QHBoxLayout()
        line.addWidget(self.folder)
        line.addWidget(browse)
        rows.addRow("Replay Folder", line)
        self.who = QtWidgets.QComboBox()
        for text, value in (("Me", "me"), ("Connect Code", "code"), ("Character and Color", "look")):
            self.who.addItem(text, value)
        self.name = QtWidgets.QLineEdit()
        self.who.currentIndexChanged.connect(self.show_name)
        rows.addRow("Player", self.who)
        rows.addRow("", self.name)
        self.since, self.until = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        for box in (self.since, self.until):
            box.setPlaceholderText("Any date, or YYYY-MM-DD")
        rows.addRow("From", self.since)
        rows.addRow("To", self.until)
        column.addWidget(self.form)

        self.during = QtWidgets.QCheckBox("Keep Going While a Game Is Playing")
        self.during.setToolTip("This can make the game and the overlay less smooth")
        self.during.toggled.connect(self.hold)
        column.addWidget(self.during)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setVisible(False)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(110)
        self.log.setPlaceholderText("The first run reads every replay, which can take a while. Later runs only read new ones.")
        column.addWidget(self.bar)
        column.addWidget(self.log)
        self.go = QtWidgets.QPushButton("Analyze")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start_or_stop)
        column.addWidget(self.go, 0, QtCore.Qt.AlignRight)
        self.show_name()

    def browse(self):
        found = QtWidgets.QFileDialog.getExistingDirectory(self, "Replay Folder", self.folder.text())
        if found:
            self.folder.setText(found)

    def show_name(self, *_):
        kind = self.who.currentData()
        self.name.setEnabled(kind != "me")
        self.name.setPlaceholderText({"me": "Whoever is in most of the games", "code": "ABCD#123",
                                      "look": "fox green, or fox green [TAG]"}[kind])
        if kind == "me":
            self.name.clear()

    def options(self):
        """The same options the command line takes, or a sentence about what is missing."""
        kind, name = self.who.currentData(), self.name.text().strip()
        since, until = self.since.text().strip(), self.until.text().strip()
        if not self.folder.text().strip():
            return "Choose your replay folder first."
        if kind != "me" and not name:
            return "Type the connect code." if kind == "code" else "Type the character and color, such as fox green."
        if any(d and not DATE.fullmatch(d) for d in (since, until)):
            return "Dates need to look like 2026-12-24."
        args = self.analyze.parser().parse_args([])
        args.folder = self.folder.text().strip()
        args.code, args.look = name if kind == "code" else None, name if kind == "look" else None
        args.since, args.until = since or None, until or None
        return args

    def start_or_stop(self):
        if self.work:
            self.work.stop()
            self.go.setEnabled(False)
            self.go.setText("Stopping")
            return
        args = self.options()
        self.log.clear()
        if isinstance(args, str):
            self.log.setPlainText(args)
            return
        self.busy(True)
        self.work = Work(args)
        self.work.said.connect(self.log.appendPlainText)
        self.work.moved.connect(self.progress)
        self.work.done.connect(self.finished)
        self.work.failed.connect(self.stopped)
        self.hold()

    def busy(self, on):
        self.form.setEnabled(not on)
        self.bar.setVisible(on)
        self.bar.setRange(0, 0)
        self.words = "Finding replays"
        self.bar.setFormat(self.words)
        self.go.setEnabled(True)
        self.go.setText("Stop" if on else "Analyze")

    def progress(self, done, total, left):
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        self.words = f"%v of %m, about {max(left / 60, 1):.0f} min left" if done < total else "Saving"
        self.hold()

    def playing(self, on):
        """Told by the overlay whether a game is going on."""
        if on != self.in_game:
            self.in_game = on
            self.hold()

    def hold(self, *_):
        if not self.work:
            return
        wait = self.in_game and not self.during.isChecked() and not self.work.stopping.is_set()
        self.work.hold.set() if wait else self.work.hold.clear()
        self.bar.setFormat(PAUSED if wait else self.words)

    def finished(self):
        self.work = None
        self.busy(False)
        self.saved.emit()

    def stopped(self, why):
        self.work = None
        self.busy(False)
        self.log.appendPlainText(why)

    def end(self):
        """The program is closing."""
        if self.work:
            self.work.stop()
            self.work.finish()
            self.work = None


class Tool:
    """The window, made when it is first asked for. saved: called when there are new results."""

    def __init__(self, saved):
        self.saved, self.window, self.in_game = saved, None, False

    def open(self):
        if self.window is None:
            self.window = Window()
            self.window.saved.connect(self.saved)
            self.window.playing(self.in_game)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def playing(self, on):
        self.in_game = on
        if self.window:
            self.window.playing(on)

    def close(self):
        if self.window:
            import shiboken6
            self.window.end()
            self.window.hide()
            shiboken6.delete(self.window)          # on this thread, not whichever cleans up first
            self.window = None
