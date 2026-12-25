import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QItemSelectionModel, QSettings, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from romlib import Rom, checksums_for, fix
from romlib.tests.test_romlib import (
    A2L_FILES, SIZE, TABLE, edited, make_rom)
from tuner.window import MainWindow


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.stock = make_rom()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        for name, text in A2L_FILES.items():
            (self.dir / f"{name}.xml").write_text(text)
        self.window = MainWindow(self.settings())
        patch = mock.patch("tuner.window.QMessageBox.warning")
        self.warning = patch.start()
        self.addCleanup(patch.stop)
        self.assertTrue(self.window.load_definitions(self.dir))

    def settings(self):
        return QSettings(str(self.dir / "settings.ini"), QSettings.IniFormat)

    def write(self, name, data):
        path = self.dir / name
        path.write_bytes(data)
        return path

    def visible_maps(self):
        names = []
        for item in self.window.tree.findItems("", Qt.MatchContains | Qt.MatchRecursive):
            name = item.data(0, Qt.UserRole)
            if name and not item.isHidden():
                names.append(name)
        return sorted(names)

    def cell(self, row, column, role=Qt.DisplayRole):
        model = self.window.grid.model()
        return model.data(model.index(row, column), role)

    def test_remembers_definitions(self):
        self.window.settings.sync()
        self.assertIsNotNone(MainWindow(self.settings()).defs)

    def test_opens_rom_and_shows_map(self):
        self.assertTrue(self.window.open_rom(self.write("a.bin", self.stock)))
        self.assertEqual(self.window.checksum.text(), "Checksums valid")
        self.assertEqual(self.visible_maps(), ["Flags", "Map"])
        self.window.show_table("Map")
        self.assertEqual([self.cell(0, i) for i in range(3)], ["0.00", "1.00", "2.00"])
        self.assertEqual(self.window.grid.model().headerData(1, Qt.Vertical), "800.00")
        self.window.show_table("Flags")
        self.assertEqual(self.window.switches.item(1).text(), "B: on")

    def test_search(self):
        self.window.open_rom(self.write("a.bin", self.stock))
        self.window.search.setText("fla")
        self.assertEqual(self.visible_maps(), ["Flags"])

    def test_reports_wrong_checksum(self):
        self.window.open_rom(self.write("a.bin", edited(self.stock, TABLE)))
        self.assertEqual(self.window.checksum.text(), "Checksum wrong: std")

    def test_damaged_file_keeps_current_rom(self):
        self.window.open_rom(self.write("a.bin", self.stock))
        self.assertFalse(self.window.open_rom(self.write("b.bin", self.stock[:-4])))
        self.warning.assert_called_once()
        self.assertEqual(self.window.document.path.name, "a.bin")

    def open_map(self):
        self.source = self.write("a.bin", self.stock)
        self.window.open_rom(self.source)
        self.window._select_name("Map")

    def select(self, *cells):
        selection = self.window.grid.selectionModel()
        selection.clearSelection()
        for row, column in cells:
            selection.select(self.window.grid.model().index(row, column),
                             QItemSelectionModel.Select)

    def type(self, row, column, text):
        model = self.window.grid.model()
        return model.setData(model.index(row, column), text)

    def test_edit_undo_redo(self):
        self.open_map()
        self.select((0, 0), (0, 1))
        self.assertTrue(self.type(0, 1, "7"))
        self.assertEqual([self.cell(0, i) for i in range(3)], ["7.00", "7.00", "2.00"])
        self.assertTrue(self.cell(0, 0, Qt.FontRole).bold())
        self.assertEqual(self.cell(0, 0, Qt.ToolTipRole), "Now 7.00, originally 0.00")
        self.assertEqual(len(self.window._selected_cells()), 2)
        self.assertTrue(self.window.isWindowModified())
        self.window.undo_stack.undo()
        self.assertEqual(self.window.document.rom.data, self.stock)
        self.assertFalse(self.window.isWindowModified())
        self.window.undo_stack.redo()
        self.assertEqual(self.cell(0, 0), "7.00")

    def test_adjust_selected(self):
        self.open_map()
        self.select((0, 2), (1, 1))
        self.window.adjust_selected("Add", 1)
        self.assertEqual((self.cell(0, 2), self.cell(1, 1)), ("3.00", "5.00"))
        self.window.adjust_selected("Change by percent", 100)
        self.assertEqual((self.cell(0, 2), self.cell(1, 1)), ("6.00", "10.00"))
        self.window.adjust_selected("Set to", 2)
        self.assertEqual((self.cell(0, 2), self.cell(1, 1)), ("2.00", "2.00"))

    def test_bad_input_changes_nothing(self):
        self.open_map()
        self.assertFalse(self.type(0, 0, "abc"))
        self.assertFalse(self.type(0, 0, "0.00"))
        self.type(0, 0, "500")
        self.warning.assert_called_once()
        self.assertEqual(self.window.document.rom.data, self.stock)
        self.assertTrue(self.window.undo_stack.isClean())

    def test_save_fixes_checksums_and_protects_source(self):
        self.open_map()
        self.type(0, 0, "7")
        self.assertFalse(self.window.save_as(self.source))
        self.warning.assert_called_once()
        self.assertEqual(self.source.read_bytes(), self.stock)
        target = self.dir / "new.bin"
        self.assertTrue(self.window.save_as(target))
        self.assertFalse(self.window.isWindowModified())
        self.assertFalse(self.window.save_as(self.source))
        self.assertEqual(list(self.dir.glob("*.tmp")), [])
        self.assertTrue(self.window.open_rom(target))
        self.assertEqual(self.window.checksum.text(), "Checksums valid")
        self.window.show_table("Map")
        self.assertEqual(self.cell(0, 0), "7.00")

    def test_unsaved_changes_are_not_lost_silently(self):
        self.open_map()
        self.type(0, 0, "7")
        with mock.patch("tuner.window.QMessageBox.question",
                        return_value=QMessageBox.Cancel) as question:
            self.assertFalse(self.window.open_rom(self.source))
            self.assertFalse(self.window.close())
        self.assertEqual(question.call_count, 2)
        self.assertEqual(self.cell(0, 0), "7.00")

    def test_editing_updates_comparison(self):
        self.open_map()
        self.window.compare_with(self.write("b.bin", self.stock))
        self.assertEqual(self.window.comparison.changed, [])
        self.type(0, 0, "7")
        self.assertEqual(self.window.comparison.changed, ["Map"])
        self.window.difference.setChecked(True)
        self.assertEqual(self.cell(0, 0), "-7.00")
        self.assertFalse(self.window.grid.model().editable)

    def test_compare(self):
        changed = bytearray(self.stock)
        changed[TABLE + 1] += 4         # one map cell, 2 % higher
        changed[SIZE - 0x100] ^= 1      # a byte no map covers
        changed = fix(bytes(changed), checksums_for(Rom(self.stock)))
        self.window.open_rom(self.write("a.bin", self.stock))
        self.assertTrue(self.window.compare_with(self.write("b.bin", changed)))
        self.assertEqual(self.window.comparison.changed, ["Map"])
        self.assertEqual(self.window.comparison.other_bytes, 1)
        self.assertEqual(self.visible_maps(), ["Map"])
        self.window.difference.setChecked(True)
        self.window.show_table("Map")
        self.assertEqual([self.cell(0, i) for i in range(3)], ["0", "+2.00", "0"])
        self.assertTrue(self.cell(0, 1, Qt.FontRole).bold())
        self.window.close_comparison()
        self.assertEqual(self.visible_maps(), ["Flags", "Map"])


if __name__ == "__main__":
    unittest.main()
