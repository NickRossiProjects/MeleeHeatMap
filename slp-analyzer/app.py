"""The SLP Analyzer as a window: choose the replays and the player, then press Analyze."""
import multiprocessing
import os
import re
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

import analyze
from ranges import VERSION
from replay import DATA

TITLE = "Bubble Theory SLP Analyzer"
LOG = analyze.DATA_DIR / "analyzer-error.log"
DATE = re.compile(r"20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])")


class Work(QtCore.QThread):
    """The analysis, off the window's own thread."""
    said, moved = QtCore.Signal(str), QtCore.Signal(int, int, float)
    done, failed = QtCore.Signal(), QtCore.Signal(str)

    def __init__(self, args):
        super().__init__()
        self.args, self.stopping = args, False

    def run(self):
        try:
            analyze.analyse(self.args, self.said.emit, self.moved.emit, lambda: self.stopping)
        except SystemExit as e:
            self.failed.emit(str(e))
        except Exception as e:
            try:
                LOG.parent.mkdir(parents=True, exist_ok=True)
                LOG.write_text(f"{datetime.now():%Y-%m-%d %H:%M} {TITLE} {VERSION}\n{traceback.format_exc()}",
                               encoding="utf-8")
            except OSError:
                pass
            self.failed.emit(f"Something went wrong: {type(e).__name__}: {e}\nDetails: {LOG}")
        else:
            self.done.emit()


class Window(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.work = None
        self.setWindowTitle(f"{TITLE} {VERSION}")
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(16, 16, 16, 16)
        column.setSpacing(12)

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

        self.bar = QtWidgets.QProgressBar()
        self.bar.setVisible(False)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(130)
        self.log.setPlaceholderText("The first run reads every replay, which can take a while. Later runs only read new ones.")
        column.addWidget(self.bar)
        column.addWidget(self.log)

        self.go = QtWidgets.QPushButton("Analyze")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start_or_stop)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.go)
        column.addLayout(buttons)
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
        args = analyze.parser().parse_args([])
        args.folder = self.folder.text().strip()
        args.code, args.look = name if kind == "code" else None, name if kind == "look" else None
        args.since, args.until = since or None, until or None
        return args

    def start_or_stop(self):
        if self.work:
            self.work.stopping = True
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
        self.work.done.connect(self.end)
        self.work.failed.connect(self.stopped)
        self.work.start()

    def busy(self, on):
        self.form.setEnabled(not on)
        self.bar.setVisible(on)
        self.bar.setRange(0, 0)
        self.bar.setFormat("Finding replays")
        self.go.setEnabled(True)
        self.go.setText("Stop" if on else "Analyze")

    def progress(self, done, total, left):
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        self.bar.setFormat(f"%v of %m, about {max(left / 60, 1):.0f} min left" if done < total else "Saving")

    def end(self):
        self.work.wait()
        self.work = None
        self.busy(False)

    def stopped(self, why):
        self.end()
        self.log.appendPlainText(why)

    def closeEvent(self, event):
        if self.work:
            self.work.stopping = True
            self.work.wait()
        event.accept()


def self_test(out):
    """Exercise what a packaged copy needs: the window, the parser and the worker processes."""
    from concurrent.futures import ProcessPoolExecutor
    window = Window()
    with tempfile.TemporaryDirectory() as folder:
        damaged = Path(folder) / "Game_20260101T000000.slp"
        damaged.write_bytes(b"not a replay")
        with ProcessPoolExecutor(2) as pool:
            result, = pool.map(analyze.one, [(str(damaged), "ABCD#123", folder)])
    sources = all((analyze.HERE / f).is_file() for f in ("events.py", "replay.py", "data.json"))
    parts = {"window": window.who.count() == 3, "replay reader": result.get("skip") == "unreadable",
             "worker processes": True, "data": sources and len(DATA) > 20}
    Path(out).write_text(f"{TITLE} {VERSION}: " + ", ".join(f"{k} {'ok' if v else 'FAILED'}"
                                                           for k, v in parts.items()) + "\n", encoding="utf-8")
    return all(parts.values())


def main():
    app = QtWidgets.QApplication(sys.argv[:1])
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        return 0 if self_test(sys.argv[2]) else 1
    for home in (analyze.HERE, analyze.HERE.parent):      # packaged, or run from the source folder
        if (home / "packaging/analyzer.png").is_file():
            app.setWindowIcon(QtGui.QIcon(str(home / "packaging/analyzer.png")))
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()               # worker processes start this same program
    for name in ("stdout", "stderr"):              # a program without a console has neither
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    sys.exit(main())
