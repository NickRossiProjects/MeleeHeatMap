"""A small window that changes the overlay's settings while it runs."""
from PySide6 import QtCore, QtWidgets

import bubble
import common
import moves
import presets
import reach

LABELS = {"dash": "Dash", "wavedash": "Wavedash", "shorthop": "Short Hop",
          "fullhop": "Full Hop", "shieldstun": "Shieldstun", "doublejump": "Double Jump",
          "fastfall": "Fast Fall", "platformdrop": "Platform Drop", "ledge": "Ledge Options",
          "specials": "Specials", "landinglag": "Landing Lag", "shield": "Shield",
          "float": "Peach Float"}


def make_panel(args, on_close, tool=None):
    """Every control writes straight into `args`; the overlay reads it on its next tick.

    tool: called by the Analyze Replays button.
    """

    class Panel(QtWidgets.QWidget):
        def closeEvent(self, event):
            on_close()
            event.accept()

    panel = Panel(None, QtCore.Qt.WindowStaysOnTopHint)
    panel.tool = tool
    panel.fits = True                              # whether it follows the height of the settings
    panel.setWindowTitle(f"Bubble Theory v{common.VERSION} Settings")
    scroll = QtWidgets.QScrollArea()
    scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    scroll.setWidgetResizable(True)
    outer = QtWidgets.QVBoxLayout(panel)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    def refill():
        """Show the settings as they are now, with the same sections open."""
        heads = {h.objectName(): h.isChecked() for h in scroll.findChildren(QtWidgets.QToolButton)}
        down = scroll.verticalScrollBar().value()
        panel.fits = False                         # the window stays as large as they have made it
        fill(panel, scroll, args)
        for name, on in heads.items():
            head = scroll.findChild(QtWidgets.QToolButton, name)
            if head:
                head.setChecked(on)
        panel.fits = True
        scroll.verticalScrollBar().setValue(down)

    panel.refill = refill                          # also for when there are new players to choose from
    outer.addWidget(preset_bar(panel, args, refill))
    outer.addWidget(scroll)
    fill(panel, scroll, args)
    return panel


def preset_bar(panel, args, refill):
    """Choose, save and delete presets. Choosing one again undoes the changes made since."""
    bar = QtWidgets.QWidget()
    bar.setObjectName("preset_bar")
    row = QtWidgets.QHBoxLayout(bar)
    row.setContentsMargins(11, 9, 11, 4)
    row.addWidget(QtWidgets.QLabel("Preset"))
    box = QtWidgets.QComboBox()
    box.setObjectName("preset")
    box.setToolTip("Everything but Delay and Window and Scaling. The one chosen here is used again next time")
    row.addWidget(box, 1)
    save, delete = QtWidgets.QPushButton("Save"), QtWidgets.QPushButton("Delete")
    for button, name in ((save, "preset_save"), (delete, "preset_delete")):
        button.setObjectName(name)
        row.addWidget(button)

    def show():
        data = presets.read()
        box.clear()
        box.addItems([presets.DEFAULT, *sorted(data["presets"], key=str.casefold)])
        box.setCurrentText(data["chosen"])
        delete.setEnabled(data["chosen"] != presets.DEFAULT)

    def attempt(what, *values):
        try:
            what(*values)
        except OSError as e:
            QtWidgets.QMessageBox.warning(panel, "Presets", f"The presets could not be saved: {e.strerror or e}")
        show()

    def choose(_):
        attempt(presets.apply, box.currentText(), args)
        refill()

    def ask_name():
        now = "" if box.currentText() == presets.DEFAULT else box.currentText()
        name, ok = QtWidgets.QInputDialog.getText(panel, "Save Preset", "Name", text=now)
        name = " ".join(name.split())[:40]
        if not ok or not name:
            return
        if name.casefold() == presets.DEFAULT.casefold():
            QtWidgets.QMessageBox.information(panel, "Save Preset", "Default always stays as it is. Choose another name.")
            return
        known = {k.casefold(): k for k in presets.read()["presets"]}
        name = known.get(name.casefold(), name)
        if name != now and name.casefold() in known and QtWidgets.QMessageBox.question(
                panel, "Save Preset", f"Replace {name}?") != QtWidgets.QMessageBox.Yes:
            return
        attempt(presets.save, name, args)

    def ask_delete():
        name = box.currentText()
        if QtWidgets.QMessageBox.question(panel, "Delete Preset", f"Delete {name}?") == QtWidgets.QMessageBox.Yes:
            attempt(presets.delete, name)                 # the settings themselves stay as they are

    box.activated.connect(choose)
    save.clicked.connect(lambda _=False: ask_name())
    delete.clicked.connect(lambda _=False: ask_delete())
    show()
    return bar


def fill(panel, scroll, args):
    """The settings themselves, in place of any that are there."""
    content = QtWidgets.QWidget()
    column = QtWidgets.QVBoxLayout(content)
    column.setSpacing(10)
    scroll.setWidget(content)
    content.hide()                                 # shown once it is whole: until then its height is measured wrong

    def fit_height():
        """As tall as the settings, but never taller than the screen."""
        # Frames inside frames: each must forget its old size, innermost first.
        for inner in reversed(content.findChildren(QtWidgets.QLayout)):
            inner.invalidate()
            inner.activate()
        column.invalidate()
        column.activate()
        size = content.sizeHint()
        if not panel.fits:
            content.resize(scroll.viewport().width(), max(size.height(), scroll.viewport().height()))
            return
        screen = QtWidgets.QApplication.primaryScreen().availableGeometry()
        wide = size.width() + scroll.verticalScrollBar().sizeHint().width()
        panel.resize(max(wide, 340), min(size.height() + panel.findChild(QtWidgets.QWidget, "preset_bar").sizeHint().height(), screen.height() - 60))

    def group(title, name, into=None):
        """A titled frame for settings that belong together; returns the layout for its rows."""
        frame = QtWidgets.QGroupBox(title)
        frame.setObjectName(name)
        inside = QtWidgets.QFormLayout(frame)
        column.addWidget(frame) if into is None else into.addRow(frame)
        return inside

    def number(label, name, low, high, step=1, form=None):
        box = QtWidgets.QDoubleSpinBox() if isinstance(step, float) else QtWidgets.QSpinBox()
        if name == "picture_aspect":
            box.setDecimals(3)
        box.setRange(low, high)
        box.setSingleStep(step)
        box.setValue(getattr(args, name))
        box.setKeyboardTracking(False)
        box.valueChanged.connect(lambda v: setattr(args, name, v))
        box.setObjectName(name)
        form.addRow(label, box)

    def section(title, name, layout, form):
        """A heading that folds its settings away; closed to begin with."""
        head = QtWidgets.QToolButton()
        head.setObjectName(f"{name}_head")
        head.setText(title)
        head.setCheckable(True)
        head.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        head.setArrowType(QtCore.Qt.RightArrow)
        head.setAutoRaise(True)
        body = QtWidgets.QWidget()
        body.setObjectName(name)
        inside = layout(body)
        inside.setContentsMargins(18, 0, 0, 0)
        body.setVisible(False)

        def unfold(on):
            body.setVisible(on)
            head.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)
            fit_height()                           # shrink back when folded

        head.toggled.connect(unfold)
        form.addRow(head)
        form.addRow(body)
        return inside

    def choice(label, name, options, form):
        box = QtWidgets.QComboBox()
        box.setObjectName(name)
        for text, value in options:
            box.addItem(text, value)
        box.setCurrentIndex(box.findData(getattr(args, name)))
        box.currentIndexChanged.connect(lambda _: setattr(args, name, box.currentData()))
        form.addRow(label, box)

    top = QtWidgets.QFormLayout()
    column.addLayout(top)
    choice("Display", "display", (("Reach Heatmap", "heatmap"), ("Player Bubble", "bubble"),
                                  ("Both", "both")), top)

    # -- player bubble ---------------------------------------------------------
    ring = group("Player Bubble", "bubble_group")
    choice("Shows", "bubble", (("Spacing Habits", "habits"), ("Where Attacks Pay Off", "payoff"), ("Play Style", "style"), ("Reaction Time", "time")), ring)
    matchups = QtWidgets.QCheckBox("Separate Rings for Each Matchup")
    matchups.setObjectName("matchups")
    matchups.setToolTip("Needs 10 games against that character. Otherwise the rings are from all your games")
    matchups.setChecked(args.matchups)
    matchups.toggled.connect(lambda v: setattr(args, "matchups", v))
    ring.addRow(matchups)
    radius = QtWidgets.QCheckBox("Show Radius")
    radius.setObjectName("radius")
    radius.setToolTip("How far each ring is from you, in game units. For Reaction Time: on the opponent's side")
    radius.setChecked(args.radius)
    radius.toggled.connect(lambda v: setattr(args, "radius", v))
    ring.addRow(radius)
    number("Quick Reaction (Frames)", "react_first", 1, 60, form=ring)       # the same for both players
    number("Typical Reaction (Frames)", "react", 1, 60, form=ring)
    names = [("Me" if k == bubble.ME else k, k) for k in bubble.players()]
    first = group("First Player", "first_group", ring)
    number("Port", "me", 1, 4, form=first)
    choice("Player", "player", names, first)
    second = group("Second Player", "second_group", ring)
    number("Port", "second", 0, 4, form=second)
    content.findChild(QtWidgets.QSpinBox, "second").setSpecialValueText("Off")
    choice("Player", "player2", names, second)

    reading = QtWidgets.QPushButton("Analyze Replays")
    reading.setObjectName("analyze")
    reading.setToolTip("Reads your saved replays for Spacing Habits, Where Attacks Pay Off and Play Style, "
                       "or adds another player to choose from")
    reading.clicked.connect(lambda _=False: panel.tool and panel.tool())
    ring.addRow(reading)

    # -- heatmap ---------------------------------------------------------------
    heat = group("Heatmap", "heatmap_group")
    number("Frames Ahead", "window", 1, 60, form=heat)

    def port_ticks(name, prefix, form, label="Ports"):
        """One tick box per port, kept in a setting that lists the ticked ones."""
        row, chosen = QtWidgets.QHBoxLayout(), set(getattr(args, name))

        def toggle(port, on):
            chosen.add(port) if on else chosen.discard(port)
            setattr(args, name, sorted(chosen))

        for port in (1, 2, 3, 4):
            box = QtWidgets.QCheckBox(f"P{port}")
            box.setObjectName(f"{prefix}{port}")
            box.setChecked(port in chosen)
            box.toggled.connect(lambda on, p=port: toggle(p, on))
            row.addWidget(box)
        form.addRow(label, row)

    port_ticks("ports", "port", heat)

    choice("Reach", "region", (("Show All", "all"), ("Show Overlap Only", "overlap"),
                               ("Show Exclusion Only", "exclusion")), heat)
    content.findChild(QtWidgets.QComboBox, "region").setToolTip(
        "Overlap: where both characters can hit. Exclusion: where one can and the other cannot.")

    choice("Contrast", "contrast", (("Normal", "normal"), ("High", "high"), ("Bands", "bands"),
                                    ("Border-High", "border")), heat)

    content.findChild(QtWidgets.QComboBox, "contrast").setToolTip(
        "Border-High: like High, with a bright and black edge that stands out on any stage")

    choice("Outline/Fill", "show", (("Fill", "fill"), ("Outline", "outline"), ("Both", "both")), heat)
    grabs = QtWidgets.QCheckBox("Grabs in Purple")
    grabs.setObjectName("grab_colour")
    grabs.setChecked(args.grab_colour)
    grabs.toggled.connect(lambda v: setattr(args, "grab_colour", v))
    heat.addRow(grabs)


    # -- what counts as reach, for the heatmap and the reaction time bubble ------
    counted = group("Moves Counted", "counted_group")

    # -- DI, stun and combos ------------------------------------------------------
    di_group = group("DI, Stun and Combos", "di_group")

    lines = QtWidgets.QCheckBox("Show DI Lines in Hitstun")
    lines.setObjectName("di_lines")
    lines.setChecked(args.di_lines)
    lines.toggled.connect(lambda v: setattr(args, "di_lines", v))
    di_group.addRow(lines)
    port_ticks("di_ports", "di_port", di_group, "DI Ports")
    full = QtWidgets.QCheckBox("Show Full DI Range")
    full.setObjectName("di_range")
    full.setToolTip("Everywhere DI could take them, until the stun is over. Red where it would KO")
    full.setChecked(args.di_range)
    full.toggled.connect(lambda v: setattr(args, "di_range", v))
    di_group.addRow(full)
    plain = QtWidgets.QCheckBox("Show Trajectory for No DI")
    plain.setObjectName("di_none")
    plain.setToolTip("Where the hit would send them without DI, in hitlag, in flight and in true combos")
    plain.setChecked(args.di_none)
    plain.toggled.connect(lambda v: setattr(args, "di_none", v))
    di_group.addRow(plain)
    number("Mark Every (Frames)", "di_step", 0, 60, form=di_group)

    for name, text in (("stun", "Frames of Stun Remaining"), ("combo", "Can a Follow-Up Hit in Time?")):
        tick = QtWidgets.QCheckBox(text)
        tick.setObjectName(name)
        tick.setChecked(getattr(args, name))
        tick.toggled.connect(lambda v, name=name: setattr(args, name, v))
        di_group.addRow(tick)
    note = QtWidgets.QLabel("Follow-ups consider the moves ticked in Moves Counted.")
    note.setObjectName("combo_note")
    note.setWordWrap(True)
    di_group.addRow(note)

    tick = QtWidgets.QCheckBox("Leave True Combos on Screen")
    tick.setObjectName("trail")
    tick.setChecked(args.trail)
    tick.toggled.connect(lambda v: setattr(args, "trail", v))
    di_group.addRow(tick)
    number("Keep For (Seconds)", "trail_keep", 0.0, 600.0, 0.5, form=di_group)
    keep = content.findChild(QtWidgets.QDoubleSpinBox, "trail_keep")
    keep.setDecimals(1)
    keep.setSpecialValueText("Until Next")
    extras = []
    for name, text in (("trail_range", "Keep the Full DI Range Too"),
                       ("trail_alone", "Hide the Heatmap While a Combo Is Shown")):
        tick = QtWidgets.QCheckBox(text)
        tick.setObjectName(name)
        tick.setChecked(getattr(args, name))
        tick.toggled.connect(lambda v, name=name: setattr(args, name, v))
        di_group.addRow(tick)
        extras.append(tick)

    # -- picture -----------------------------------------------------------------
    picture = group("Picture", "picture_group")
    clear = section("Overlay Opacities", "opacities", QtWidgets.QFormLayout, picture)
    for label, name, most, tip in (
            ("Heatmap", "alpha", 200, ""),
            ("DI Lines", "di_opacity", 100, "Also true combos"),
            ("Full DI Range", "range_opacity", 200, ""),
            ("Player Bubble", "bubble_opacity", 200, "")):
        box = QtWidgets.QSpinBox()
        box.setObjectName(name)
        box.setRange(0, most)
        box.setSingleStep(10)
        box.setSuffix("%")
        box.setKeyboardTracking(False)
        box.setToolTip(" ".join(filter(None, (f"Usually {common.USUAL[name]}%.", tip))))
        unit = common.ALPHA / 100 if name == "alpha" else 1        # the heatmap's is kept as 0-255
        box.setValue(round(getattr(args, name) / unit))
        box.valueChanged.connect(lambda v, name=name, unit=unit: setattr(args, name, round(v * unit)))
        clear.addRow(label, box)
    number("Delay (Frames)", "delay", 0, 10, form=picture)
    detail = section("Outline and Pixel Size", "detail", QtWidgets.QFormLayout, picture)
    number("Outline Width", "outline_width", 1, 12, form=detail)
    number("Outline Pixel Size", "outline_cell", 0.1, 3.0, 0.05, form=detail)
    number("Pixel Size", "cell", 0.15, 3.0, 0.05, form=detail)
    sizing = section("Window and Scaling", "sizing", QtWidgets.QFormLayout, picture)
    auto = QtWidgets.QCheckBox("Detect Picture Shape")
    auto.setObjectName("auto_shape")
    auto.setChecked(args.auto_shape)
    sizing.addRow(auto)
    number("Picture Aspect", "picture_aspect", 1.0, 2.4, 0.001, form=sizing)
    aspect = panel.findChild(QtWidgets.QDoubleSpinBox, "picture_aspect")
    aspect.setDecimals(3)
    aspect.setValue(args.picture_aspect)

    def toggle_auto(on):
        args.auto_shape = on
        aspect.setEnabled(not on)
        if not on:
            aspect.setValue(args.picture_aspect)   # start from what was detected

    aspect.setEnabled(not args.auto_shape)
    auto.toggled.connect(toggle_auto)

    choice("Overlay Covers", "cover", (("Game", "game"), ("Dolphin Window", "window"), ("Screen", "screen")), sizing)
    number("Window Width (%)", "window_width", 25.0, 300.0, 0.5, form=sizing)
    number("Window Height (%)", "window_height", 25.0, 300.0, 0.5, form=sizing)
    number("Window Right (px)", "window_x", -4000, 4000, form=sizing)
    number("Window Down (px)", "window_y", -4000, 4000, form=sizing)
    number("Drawing Scale", "scale", 0.3, 3.0, 0.01, form=sizing)
    number("Drawing Stretch", "stretch", 0.3, 3.0, 0.01, form=sizing)
    number("Drawing Right (%)", "shift_x", -100.0, 100.0, 0.5, form=sizing)
    number("Drawing Down (%)", "shift_y", -100.0, 100.0, 0.5, form=sizing)
    reset = QtWidgets.QPushButton("Reset Alignment")
    reset.setObjectName("reset_alignment")
    reset.setToolTip("Follows the game picture by itself again")

    def reset_alignment():
        for name, value in (("window_width", 100), ("window_height", 100), ("window_x", 0), ("window_y", 0),
                            ("scale", 1), ("stretch", 1), ("shift_x", 0), ("shift_y", 0)):
            panel.findChild(QtWidgets.QAbstractSpinBox, name).setValue(value)
        panel.findChild(QtWidgets.QComboBox, "cover").setCurrentIndex(0)
        auto.setChecked(True)

    reset.clicked.connect(lambda _=False: reset_alignment())
    sizing.addRow(reset)
    frame = QtWidgets.QCheckBox("Show Alignment Frame")
    frame.setObjectName("show_frame")
    frame.setChecked(args.show_frame)
    frame.toggled.connect(lambda v: setattr(args, "show_frame", v))
    sizing.addRow(frame)

    off = set(reach.OPTIONS) if "all" in args.disable else set(args.disable)
    skipped = set(args.disable_moves)
    if "specials" in off:                      # specials are switched in the Moves list
        off.discard("specials")
        skipped.add("specials")
    args.disable, args.disable_moves = sorted(off), sorted(skipped)

    def toggle_move(key, on):
        skipped.discard(key) if on else skipped.add(key)
        args.disable_moves = sorted(skipped)

    def checkbox(label, key):
        box = QtWidgets.QCheckBox(label)
        box.setObjectName(f"move_{key}")
        box.setChecked(key not in skipped)
        box.toggled.connect(lambda on, k=key: toggle_move(k, on))
        return box

    def category(into, key, label, entries):
        """A tick box for the whole category, and an arrow that unfolds its moves."""
        arrow = QtWidgets.QToolButton()
        arrow.setObjectName(f"{key}_head")
        arrow.setCheckable(True)
        arrow.setArrowType(QtCore.Qt.RightArrow)
        arrow.setAutoRaise(True)
        whole = checkbox(label, key)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(arrow)
        row.addWidget(whole)
        row.addStretch()
        body = QtWidgets.QWidget()
        body.setObjectName(f"{key}_moves")
        inside = QtWidgets.QVBoxLayout(body)
        inside.setContentsMargins(44, 0, 0, 0)
        for move, name in entries:
            inside.addWidget(checkbox(name, move))
        body.setVisible(False)
        body.setEnabled(whole.isChecked())       # greyed out, but each move keeps its tick
        whole.toggled.connect(body.setEnabled)

        def unfold(on):
            body.setVisible(on)
            arrow.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)
            fit_height()

        arrow.toggled.connect(unfold)
        into.addLayout(row)
        into.addWidget(body)

    move_list = section("Moves", "movelist", QtWidgets.QVBoxLayout, counted)
    for key, label, entries in moves.CATEGORIES:
        category(move_list, key, label, entries)

    def set_all(on):
        """Off unticks the categories only, so ticking one brings its moves straight back."""
        keys = moves.CATEGORY_KEYS + moves.MOVE_KEYS if on else moves.CATEGORY_KEYS
        for key in keys:
            panel.findChild(QtWidgets.QCheckBox, f"move_{key}").setChecked(on)

    both = QtWidgets.QHBoxLayout()
    for label, on in (("All On", True), ("All Off", False)):
        button = QtWidgets.QPushButton(label)
        button.setObjectName("all_on" if on else "all_off")
        button.clicked.connect(lambda _=False, value=on: set_all(value))
        both.addWidget(button)
    both.addStretch()
    move_list.insertLayout(0, both)

    movement = section("Movement Options", "movement", QtWidgets.QVBoxLayout, counted)
    def toggle_option(option, on):
        off.discard(option) if on else off.add(option)
        args.disable = sorted(off)

    for option in (o for o in reach.OPTIONS if o != "specials"):
        box = QtWidgets.QCheckBox(LABELS[option])
        box.setObjectName(option)
        box.setChecked(option not in off)
        box.toggled.connect(lambda on, o=option: toggle_option(o, on))
        movement.addWidget(box)

    column.addStretch()
    content.show()
    for name in ("movelist_head", "opacities_head"):         # these start open
        panel.findChild(QtWidgets.QToolButton, name).setChecked(True)

    def show_relevant(*_):
        """Only settings that do something in the current mode."""
        bubbles, timed = args.display != "heatmap", args.bubble == "time"
        named = lambda kind, name: content.findChild(kind, name)
        named(QtWidgets.QGroupBox, "bubble_group").setVisible(bubbles)
        named(QtWidgets.QGroupBox, "heatmap_group").setVisible(args.display != "bubble")
        named(QtWidgets.QGroupBox, "counted_group").setVisible(args.display != "bubble" or timed or args.combo)
        di_group.setRowVisible(note, args.combo)
        for row in (keep, *extras):
            di_group.setRowVisible(row, args.trail)
        ring.setRowVisible(matchups, args.bubble in ("habits", "payoff"))
        ring.setRowVisible(radius, args.bubble in ("habits", "time"))
        second.parentWidget().setVisible(args.bubble != "payoff")      # two sets of the same colours would only mix
        for name in ("react", "react_first"):
            ring.setRowVisible(named(QtWidgets.QSpinBox, name), timed)
        # Reaction time is the same for everyone, so whose data to use does not matter there.
        first.setRowVisible(named(QtWidgets.QComboBox, "player"), not timed)
        second.setRowVisible(named(QtWidgets.QComboBox, "player2"), not timed and args.second not in (0, args.me))
        fit_height()

    for name in ("display", "bubble"):
        content.findChild(QtWidgets.QComboBox, name).currentIndexChanged.connect(show_relevant)
    for name in ("combo", "trail"):
        content.findChild(QtWidgets.QCheckBox, name).toggled.connect(show_relevant)
    for name in ("me", "second"):
        content.findChild(QtWidgets.QSpinBox, name).valueChanged.connect(show_relevant)
    show_relevant()
