import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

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
