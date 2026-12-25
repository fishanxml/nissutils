"""Main window: map list on the left, the selected map on the right. GPLv3."""

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QKeySequence, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QMainWindow, QMessageBox, QSplitter, QStackedWidget, QTableView,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from romlib import ChecksumError, DefinitionError, Definitions, RomError, compare
from romlib.compare import shape

from .document import Document
from .grid import GridModel

APP_NAME = "ROM Editor"
OPERATIONS = {
    "Add": lambda value, amount: value + amount,
    "Change by percent": lambda value, amount: value * (1 + amount / 100),
    "Set to": lambda value, amount: amount,
}
ROM_FILTER = "ROM images (*.bin *.BIN);;All files (*)"
GOOD, BAD, UNKNOWN = "#2e7d32", "#c62828", "#8a6d00"


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or QSettings("350Z-G35-Tuner", "RomViewer")
        self.defs = self.document = self.other = self.comparison = None
        self.resize(1240, 760)
        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(200)   # each step keeps a copy of the ROM
        self.undo_stack.cleanChanged.connect(self._update_title)
        self._build_actions()
        self._build_layout()
        self._refresh()
        folder = self.settings.value("definitions", "")
        if folder and Path(folder).is_dir():
            self.load_definitions(folder)

    # Commands

    def load_definitions(self, folder):
        if not self._confirm_discard():
            return False
        try:
            defs = Definitions(folder)
        except (DefinitionError, OSError) as error:
            self._show_error("Could not load definitions", error)
            return False
        self.defs = defs
        self.settings.setValue("definitions", str(folder))
        self.undo_stack.clear()
        self.document = self.other = self.comparison = None
        self._refresh()
        return True

    def open_rom(self, path):
        if not self._confirm_discard():
            return False
        document = self._load(path)
        if document:
            self.undo_stack.clear()
            self.document, self.other, self.comparison = document, None, None
            self._refresh()
        return document is not None

    def compare_with(self, path):
        other = self._load(path)
        if not other:
            return False
        if not (self.document.xmlid and other.xmlid):
            self._show_error("Could not compare", "Both ROMs need a matching definition.")
            return False
        self.other = other
        self._compare()
        self.only_changed.setChecked(bool(self.comparison.changed))
        self._refresh(keep_map=True)
        return True

    def close_comparison(self):
        self.other = self.comparison = None
        self._refresh(keep_map=True)

    def edit_cells(self, name, cells):
        """Store {(row, column): value} in a map, as one undo step."""
        doc = self.document
        try:
            changed = self.defs.write_cells(doc.xmlid, name, doc.rom, cells)
        except DefinitionError as error:
            self._show_error("Could not change the map", error)
            return False
        if changed.data != doc.rom.data:
            self.undo_stack.push(_Edit(self, name, doc.rom, changed))
        return True

    def adjust_selected(self, operation, amount):
        """Change every selected cell. `operation` is a key of OPERATIONS."""
        name = self._current_name()
        rows = self.defs.read_table(self.document.xmlid, name, self.document.rom).rows
        change = OPERATIONS[operation]
        return self.edit_cells(name, {
            (row, column): change(rows[row][column], amount)
            for row, column in self._selected_cells()})

    def save_as(self, path):
        try:
            self.document.save(path)
        except (ValueError, ChecksumError, OSError) as error:
            self._show_error("Could not save the ROM", error)
            return False
        self.undo_stack.setClean()
        self._update_labels()
        return True

    def show_rom(self, rom, name):
        """Switch to an edited ROM and show the map that changed."""
        self.document.rom = rom
        if self.other:
            self._compare()
        self._update_labels()
        self._mark_changed()
        if name == self._current_name():
            self.show_table(name)
        else:
            self._select_name(name)

    def show_table(self, name):
        table = self.defs.read_table(self.document.xmlid, name, self.document.rom)
        other, label = None, "other ROM"
        if self.other:
            if name not in self.comparison.not_comparable:
                other = self.defs.read_table(self.other.xmlid, name, self.other.rom)
        elif self.document.rom is not self.document.original:
            other = self.defs.read_table(self.document.xmlid, name, self.document.original)
            label = "originally"
        self.title.setText(name)
        details = [f"0x{table.address:X}"]
        if not table.bits:
            details.insert(0, f"{shape(table)[1]} × {shape(table)[0]}")
            if table.units:
                details.insert(0, table.units)
        for direction, axis in (("across", table.x_axis), ("down", table.y_axis)):
            if axis:
                units = f" ({axis.units})" if axis.units and axis.units not in axis.name else ""
                details.append(f"{direction}: {axis.name}{units}")
        self.details.setText("   |   ".join(details))
        self.description.setText(table.description)
        comparing = self.other is not None and other is not None and not table.bits
        self.difference.setVisible(comparing)
        editable = self.defs.is_editable(self.document.xmlid, name)
        if table.bits:
            self._show_switches(table, other)
        else:
            show = comparing and self.difference.isChecked()
            state = (table, other, show, label, editable and not show)
            model = self.grid.model()
            if model and model.table.name == name and shape(model.table) == shape(table):
                model.update(*state)
            else:
                model = GridModel(*state, self.grid)
                model.edited.connect(self._cell_edited)
                self.grid.setModel(model)
                self.grid.selectionModel().selectionChanged.connect(self._update_adjust)
            self.content.setCurrentWidget(self.grid)
        self._update_adjust()

    # Building the window

    def _build_actions(self):
        def action(text, shortcut, handler):
            item = QAction(text, self)
            if shortcut:
                item.setShortcut(shortcut)
            item.triggered.connect(lambda: handler())
            bar.addAction(item)
            return item

        bar = self.addToolBar("Main")
        bar.setMovable(False)
        self.open_action = action("Open ROM", QKeySequence.Open, self._ask_open)
        self.save_action = action("Save as…", QKeySequence.Save, self._ask_save)
        bar.addSeparator()
        for create, shortcut in ((self.undo_stack.createUndoAction, QKeySequence.Undo),
                                 (self.undo_stack.createRedoAction, QKeySequence.Redo)):
            item = create(self)
            item.setShortcut(shortcut)
            bar.addAction(item)
        self.adjust_action = action("Adjust cells…", "Ctrl+J", self._ask_adjust)
        bar.addSeparator()
        self.compare_action = action("Compare with…", "Ctrl+D", self._ask_compare)
        self.close_action = action("Stop comparing", None, self.close_comparison)
        bar.addSeparator()
        action("Definitions folder…", None, self._ask_definitions)

    def _build_layout(self):
        self.vehicle, self.identity = QLabel(), QLabel()
        self.vehicle.setStyleSheet("font-size: 18px; font-weight: 600")
        self.checksum, self.compared = QLabel(), QLabel()
        for label in (self.identity, self.checksum, self.compared):
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.search = QLineEdit(placeholderText="Search maps", clearButtonEnabled=True)
        self.search.textChanged.connect(self._filter)
        self.only_changed = QCheckBox("Only maps that differ")
        self.only_changed.toggled.connect(self._filter)
        self.tree = QTreeWidget(headerHidden=True)
        self.tree.currentItemChanged.connect(self._select)

        self.title = QLabel()
        self.title.setStyleSheet("font-size: 16px; font-weight: 600")
        self.details, self.description = QLabel(), QLabel()
        self.details.setStyleSheet("color: palette(placeholder-text)")
        self.description.setWordWrap(True)
        self.difference = QCheckBox("Show change (other ROM minus this one)")
        self.difference.toggled.connect(self._reselect)
        self.grid = QTableView()
        self.grid.setEditTriggers(QAbstractItemView.DoubleClicked
                                  | QAbstractItemView.EditKeyPressed
                                  | QAbstractItemView.AnyKeyPressed)
        for header in (self.grid.horizontalHeader(), self.grid.verticalHeader()):
            header.setSectionResizeMode(QHeaderView.ResizeToContents)
        self.switches = QListWidget()
        self.message = QLabel(alignment=Qt.AlignCenter, wordWrap=True)
        self.content = QStackedWidget()
        for widget in (self.message, self.grid, self.switches):
            self.content.addWidget(widget)

        left = _column(self.search, self.only_changed, self.tree)
        right = _column(self.title, self.details, self.description,
                        self.difference, self.content)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 880])
        summary = QHBoxLayout()
        summary.addWidget(_column(self.vehicle, self.identity), 1)
        summary.addWidget(_column(self.checksum, self.compared), 1)
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.addLayout(summary)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(center)

    # Keeping it up to date

    def _compare(self):
        self.comparison = compare(
            self.defs, self.document.rom, self.document.xmlid,
            self.other.rom, self.other.xmlid, self.document.checksums)

    def _update_title(self):
        doc = self.document
        self.setWindowTitle(f"{doc.path.name}[*] - {APP_NAME}" if doc else APP_NAME)
        self.setWindowModified(not self.undo_stack.isClean())

    def _update_labels(self):
        doc = self.document
        self._update_title()
        self.identity.setText(self._identity_text(doc) if doc else "")
        self.compared.setText(self._comparison_text() if self.other else "")

    def _update_adjust(self):
        self.adjust_action.setEnabled(
            self.content.currentWidget() is self.grid
            and self.grid.model().editable and bool(self._selected_cells()))

    def _refresh(self, keep_map=False):
        doc = self.document
        name = self._current_name() if keep_map else None
        self.save_action.setEnabled(bool(doc and doc.xmlid and doc.checksums))
        self.open_action.setEnabled(self.defs is not None)
        self.compare_action.setEnabled(bool(doc and doc.xmlid))
        self.close_action.setVisible(self.other is not None)
        self.only_changed.setVisible(self.other is not None)
        self.vehicle.setText(doc.vehicle if doc else "")
        self._update_labels()
        self.checksum.setText(doc.checksum_text if doc else "")
        if doc:
            color = {True: GOOD, False: BAD, None: UNKNOWN}[doc.checksum_ok]
            self.checksum.setStyleSheet(f"color: {color}; font-weight: 600")
        self._fill_tree()
        if name:
            self._select_name(name)

    def _identity_text(self, doc):
        text = f"{doc.path.name}   |   firmware {doc.rom.firmware_id}   |   {doc.rom.cpu}"
        if doc.xmlid:
            text = f"{doc.xmlid}   |   " + text
            missing = len(self.defs.undescribed_tables(doc.xmlid))
            if missing:
                text += f"   |   {missing} maps have no usable definition"
        return text

    def _comparison_text(self):
        result = self.comparison
        text = f"Compared with {self.other.path.name} ({self.other.xmlid}): " \
               f"{_count(len(result.changed), 'map')} changed"
        if result.not_comparable:
            text += f", {len(result.not_comparable)} cannot be compared"
        if result.other_bytes:
            text += f", plus {_count(result.other_bytes, 'byte')} outside known maps"
        if self.other.checksum_ok is not True:
            text += f". Other ROM: {self.other.checksum_text}"
        return text

    def _fill_tree(self):
        self.tree.clear()
        groups = {}
        if self.document and self.document.xmlid:
            for name in self.defs.table_names(self.document.xmlid):
                parent = self.tree.invisibleRootItem()
                path = ()
                for part in self.defs.category(self.document.xmlid, name):
                    path += (part,)
                    if path not in groups:
                        groups[path] = QTreeWidgetItem(parent, [part])
                    parent = groups[path]
                item = QTreeWidgetItem(parent, [name])
                item.setData(0, Qt.UserRole, name)
        self.tree.sortItems(0, Qt.AscendingOrder)
        self._mark_changed()
        self._filter()
        self._show_message()

    def _mark_changed(self):
        """Bold the maps that differ from the other ROM, or were edited."""
        if self.comparison:
            changed = self.comparison.changed
        elif self.document and self.document.rom is not self.document.original:
            doc = self.document
            changed = compare(self.defs, doc.rom, doc.xmlid,
                              doc.original, doc.xmlid).changed
        else:
            changed = []
        for item in self._map_items():
            font = item.font(0)
            font.setBold(item.data(0, Qt.UserRole) in changed)
            item.setFont(0, font)

    def _map_items(self):
        items = self.tree.findItems("", Qt.MatchContains | Qt.MatchRecursive)
        return [item for item in items if item.data(0, Qt.UserRole)]

    def _select_name(self, name):
        for item in self._map_items():
            if item.data(0, Qt.UserRole) == name:
                self.tree.setCurrentItem(item)

    def _current_name(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.UserRole) if item else None

    def _selected_cells(self):
        selection = self.grid.selectionModel()
        return [(i.row(), i.column()) for i in selection.selectedIndexes()] if selection else []

    def _cell_edited(self, row, column, value):
        """Typing a value sets every selected cell, as in a spreadsheet."""
        cells = self._selected_cells()
        if (row, column) not in cells:
            cells = [(row, column)]
        self.edit_cells(self._current_name(), dict.fromkeys(cells, value))

    def _filter(self):
        text = self.search.text().strip().lower()
        only = self.comparison is not None and self.only_changed.isChecked()

        def visit(item):
            name = item.data(0, Qt.UserRole)
            if name is not None:
                shown = text in name.lower() and (not only or name in self.comparison.changed)
            else:
                # Visit every child; any() on a generator would stop early.
                shown = any([visit(item.child(i)) for i in range(item.childCount())])
            item.setHidden(not shown)
            item.setExpanded(shown and bool(text or only))
            return shown

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            visit(root.child(i))

    def _select(self, item):
        name = item.data(0, Qt.UserRole) if item else None
        if name:
            self.show_table(name)

    def _reselect(self):
        self._select(self.tree.currentItem())

    def _show_switches(self, table, other):
        self.switches.clear()
        for name, on in table.bits.items():
            text = f"{name}: {'on' if on else 'off'}"
            if other and other.bits[name] != on:
                text += f"   (other ROM: {'on' if other.bits[name] else 'off'})"
            self.switches.addItem(text)
        self.content.setCurrentWidget(self.switches)

    def _show_message(self):
        if self.defs is None:
            text = ("Choose your definitions folder to start.\n\nIt is the "
                    "\"Nissan Definitions\" folder inside NissanDefinitions.")
        elif self.document is None:
            text = "Open a ROM to see its maps."
        elif not self.document.xmlid:
            text = "No definition matches this ROM, so its maps cannot be shown."
        elif not self.defs.table_names(self.document.xmlid):
            text = f"The definition for {self.document.xmlid} has no maps yet."
        else:
            text = "Select a map on the left."
        self.message.setText(text)
        for label in (self.title, self.details, self.description):
            label.clear()
        self.difference.hide()
        self.content.setCurrentWidget(self.message)

    # Dialogs

    def _ask_open(self):
        path = self._ask_file("Open ROM")
        if path:
            self.open_rom(path)

    def _ask_save(self):
        """Return whether the ROM was saved."""
        source = self.document.path
        suggestion = source.with_name(f"{source.stem}_edited{source.suffix}")
        path, _ = QFileDialog.getSaveFileName(self, "Save ROM as", str(suggestion), ROM_FILTER)
        return bool(path) and self.save_as(path)

    def _ask_adjust(self):
        dialog = AdjustDialog(len(self._selected_cells()), self)
        if dialog.exec():
            self.adjust_selected(dialog.operation.currentText(), dialog.amount.value())

    def _confirm_discard(self):
        """Ask about unsaved changes. False means stop what was starting."""
        if self.undo_stack.isClean():
            return True
        buttons = QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel
        answer = QMessageBox.question(
            self, "Unsaved changes", "Save your changes to a new ROM file first?",
            buttons, QMessageBox.Save)
        if answer == QMessageBox.Save:
            return self._ask_save()
        return answer == QMessageBox.Discard

    def closeEvent(self, event):
        event.setAccepted(self._confirm_discard())

    def _ask_compare(self):
        path = self._ask_file("Compare with ROM")
        if path:
            self.compare_with(path)

    def _ask_definitions(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose the Nissan Definitions folder")
        if folder:
            self.load_definitions(folder)

    def _ask_file(self, title):
        folder = self.settings.value("roms", "")
        path, _ = QFileDialog.getOpenFileName(self, title, folder, ROM_FILTER)
        if path:
            self.settings.setValue("roms", str(Path(path).parent))
        return path

    def _load(self, path):
        try:
            return Document(path, self.defs)
        except (RomError, DefinitionError, OSError) as error:
            self._show_error(f"Could not open {Path(path).name}", error)
            return None

    def _show_error(self, title, error):
        text = str(error)
        QMessageBox.warning(self, title, text[:1].upper() + text[1:])


class AdjustDialog(QDialog):
    def __init__(self, count, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Adjust {_count(count, 'cell')}")
        self.operation = QComboBox()
        self.operation.addItems(OPERATIONS)
        self.amount = QDoubleSpinBox(minimum=-1e6, maximum=1e6, decimals=4)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (self.operation, self.amount, buttons):
            layout.addWidget(widget)


class _Edit(QUndoCommand):
    def __init__(self, window, name, before, after):
        super().__init__(f"edit of {name}")
        self.window, self.name, self.before, self.after = window, name, before, after

    def redo(self):
        self.window.show_rom(self.after, self.name)

    def undo(self):
        self.window.show_rom(self.before, self.name)


def _column(*widgets):
    column = QWidget()
    layout = QVBoxLayout(column)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        stretch = 1 if isinstance(widget, (QTreeWidget, QStackedWidget)) else 0
        layout.addWidget(widget, stretch)
    return column


def _count(number, noun):
    return f"{number} {noun}" + ("" if number == 1 else "s")
