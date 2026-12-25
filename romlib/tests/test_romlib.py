import contextlib
import io
import math
import os
import struct
import tempfile
import unittest
from pathlib import Path

from romlib import (ChecksumError, DefinitionError, Definitions, Rom, RomError,
                    checksums_for, fix, verify)
from romlib.__main__ import main
from romlib.definitions import evaluate

SIZE = 512 * 1024
FID = 0x3100
BLOCK = (0x1408, 0x30FE)
STD = (0x6640, 0x6638)
TABLE = 0x8000

SCALINGS = """<roms>
<scalingbase name="Half" units="%" expression="(x*0.5)-1" to_byte="(x+1)/0.5"/>
<scalingbase name="RPM" units="RPM" expression="x*50"/>
"""

BASE = """<rom><romid><xmlid>A2L</xmlid></romid>
<table type="3D" name="Map" category="Fuel" storagetype="uint8" sizex="3" sizey="2" mask="7F">
  <scaling base="Half"/>
  <table type="Static X Axis" name="Load" sizex="3"><data>1</data><data>2</data><data>3</data></table>
  <table type="Y Axis" name="Speed" storagetype="uint8"><scaling base="RPM"/></table>
</table>
<table type="BitwiseSwitch" name="Flags" storagetype="uint8">
  <bit position="0" name="A"/><bit position="7" name="B"/>
</table>
<table type="1D" name="Unused" storagetype="uint8"/>
<table type="1D" name="Unscaled" storagetype="uint8"><scaling base="Missing"/></table>
</rom>"""

PARENT = """<rom base="A2L"><romid><xmlid>AB100</xmlid></romid>
<table name="Map" storageaddress="0x8000"><table type="Y Axis" storageaddress="0x8010"/></table>
<table name="Flags" storageaddress="0x8020"/>
<table name="Mystery" storageaddress="0x8030"/>
<table name="Unscaled" storageaddress="0x8031"/>
%s</rom>"""

CHECKSUMS = """
<checksum type="alt" start="0x1408" end="0x30FE" sumloc="0x1400" xorloc="0x1404"/>
<checksum type="std" start="0" end="0x7FFFF" sumloc="0x6640" xorloc="0x6638"/>
"""

CHILD = """<rom base="AB100"><romid><xmlid>AB101</xmlid>
<internalidaddress>9000</internalidaddress><internalidstring>AB101</internalidstring>
</romid></rom>"""

A2L_FILES = {"ScalingData": SCALINGS, "A2L": BASE,
             "AB100": PARENT % CHECKSUMS, "AB101": CHILD}


def make_rom():
    """A valid synthetic SH705513 ROM."""
    data = bytearray((i * 7 + (i >> 8)) & 0xFF for i in range(SIZE))
    fid = bytearray(80)
    fid[:8] = b"TESTFID1"
    fid[17:25] = b"DATABASE"
    fid[30:39] = b"SH705513N"
    data[FID:FID + 80] = fid
    ramf = FID + 80
    struct.pack_into(">I", data, ramf, 0xFFFF8000)
    struct.pack_into(">II", data, ramf + 0x3C, *BLOCK)
    data[TABLE:TABLE + 6] = bytes([2, 4, 6, 8, 10, 0x80 | 12])
    data[TABLE + 0x10:TABLE + 0x12] = bytes([8, 16])
    data[TABLE + 0x20] = 0x80
    data[0x9000:0x9005] = b"AB101"
    # Independent of romlib: zero the stored values, then sum what is left.
    _store(data, 0x1408, 0x3100, 0x1400, 0x1404)
    _store(data, 0, SIZE, *STD)
    return bytes(data)


def _store(data, start, end, sum_at, xor_at):
    struct.pack_into(">I", data, sum_at, 0)
    struct.pack_into(">I", data, xor_at, 0)
    total = xor = 0
    for offset in range(start, end, 4):
        word = int.from_bytes(data[offset:offset + 4], "big")
        total = (total + word) & 0xFFFFFFFF
        xor ^= word
    struct.pack_into(">I", data, sum_at, total)
    struct.pack_into(">I", data, xor_at, xor)


def edited(data, offset):
    out = bytearray(data)
    out[offset] ^= 0x5A
    return bytes(out)


class SyntheticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = make_rom()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def definitions(self, checksums=CHECKSUMS):
        defs = self.dir / "defs"
        defs.mkdir(exist_ok=True)
        for name, text in (("ScalingData", SCALINGS), ("A2L", BASE),
                           ("AB100", PARENT % checksums), ("AB101", CHILD)):
            (defs / f"{name}.xml").write_text(text)
        return Definitions(defs)

    def test_identify(self):
        rom = Rom(self.stock)
        self.assertEqual(rom.firmware_id, "TESTFID1")
        self.assertEqual(rom.chip.kernel, "npk_SH7055_35.bin")
        self.assertEqual(rom.block_bounds(), BLOCK)
        self.assertEqual(self.definitions().identify(rom), "AB101")

    def test_rejects_bad_files(self):
        with self.assertRaisesRegex(RomError, "file size"):
            Rom(self.stock[:-4])
        with self.assertRaisesRegex(RomError, "text-mode"):
            Rom(self.stock.replace(b"\n", b"\r\n"))
        with self.assertRaisesRegex(RomError, "no Nissan firmware ID"):
            Rom(bytes(SIZE))

    def test_locates_checksums_in_valid_rom_without_definition(self):
        block, std = checksums_for(Rom(self.stock))
        self.assertEqual((block.sum_at, block.xor_at), (0x1400, 0x1404))
        self.assertEqual((std.sum_at, std.xor_at), STD)
        self.assertEqual(verify(self.stock, [block, std]), [])
        self.assertEqual(fix(self.stock, [block, std]), self.stock)

    def test_fixes_edits_using_definition(self):
        defs = self.definitions()
        declared = defs.checksums("AB101", SIZE)
        for offset, wrong in ((TABLE, ["std"]), (0x2000, ["block", "std"])):
            rom = Rom(edited(self.stock, offset))
            checksums = checksums_for(rom, declared)
            self.assertEqual([c.kind for c in verify(rom.data, checksums)], wrong)
            expected = bytearray(rom.data)
            _store(expected, 0x1408, 0x3100, 0x1400, 0x1404)
            _store(expected, 0, SIZE, *STD)
            self.assertEqual(fix(rom.data, checksums), expected)

    def test_refuses_edited_rom_without_confirmation(self):
        rom = Rom(edited(self.stock, 0x2000))
        with self.assertRaisesRegex(ChecksumError, "stock ROM"):
            checksums_for(rom)
        checksums = checksums_for(rom, reference=Rom(self.stock))
        self.assertEqual(verify(fix(rom.data, checksums), checksums), [])

    def test_refuses_block_checksum_missing_from_definition(self):
        std_only = CHECKSUMS.strip().splitlines()[1]
        declared = self.definitions(std_only).checksums("AB101", SIZE)
        rom = Rom(edited(self.stock, 0x2000))
        with self.assertRaisesRegex(ChecksumError, "definition does not list"):
            checksums_for(rom, declared)

    def test_refuses_disagreement(self):
        wrong = CHECKSUMS.replace("0x6640", "0x6644")
        declared = self.definitions(wrong).checksums("AB101", SIZE)
        with self.assertRaisesRegex(ChecksumError, "disagree"):
            checksums_for(Rom(self.stock), declared)

    def test_refuses_other_reference(self):
        other = Rom(self.stock.replace(b"TESTFID1", b"TESTFID2"))
        with self.assertRaisesRegex(ChecksumError, "reference"):
            checksums_for(Rom(self.stock), reference=other)

    def test_reads_inherited_tables(self):
        defs, rom = self.definitions(), Rom(self.stock)
        self.assertEqual(defs.table_names("AB101"), ["Flags", "Map"])
        self.assertEqual(defs.undescribed_tables("AB101"), ["Mystery", "Unscaled"])
        table = defs.read_table("AB101", "Map", rom)
        self.assertEqual(table.rows, [[0, 1, 2], [3, 4, 5]])
        self.assertEqual(table.units, "%")
        self.assertEqual(table.x_axis.values, ["1", "2", "3"])
        self.assertEqual(table.y_axis.values, [400, 800])
        flags = defs.read_table("AB101", "Flags", rom)
        self.assertEqual(flags.bits, {"A": False, "B": True})

    def test_writes_cells(self):
        defs, rom = self.definitions(), Rom(self.stock)
        new = defs.write_cells("AB101", "Map", rom, {(0, 1): 7.1, (1, 2): 0})
        self.assertEqual(defs.read_table("AB101", "Map", new).rows, [[0, 7, 2], [3, 4, 0]])
        # The top bit of the last cell is outside the mask, so it must survive.
        self.assertEqual(new.data[TABLE:TABLE + 6], bytes([2, 16, 6, 8, 10, 0x80 | 2]))
        self.assertEqual(new.data[TABLE + 6:], rom.data[TABLE + 6:])
        self.assertEqual(rom.data, self.stock)

    def test_refuses_bad_writes(self):
        defs, rom = self.definitions(), Rom(self.stock)
        for name, cells in (("Map", {(0, 0): 63}), ("Map", {(0, 0): -2}),
                            ("Map", {(0, 0): float("inf")}), ("Map", {(2, 0): 1}),
                            ("Flags", {(0, 0): 1})):
            with self.subTest(name=name, cells=cells), self.assertRaises(DefinitionError):
                defs.write_cells("AB101", name, rom, cells)

    def test_expressions_are_restricted(self):
        self.assertEqual(evaluate("sqrt(x*4)-1", 9), 5)
        with self.assertRaises(DefinitionError):
            evaluate("__import__('os')", 1)

    def test_command_line_never_overwrites(self):
        self.definitions()
        source, output = self.dir / "edited.bin", self.dir / "fixed.bin"
        source.write_bytes(edited(self.stock, TABLE))
        args = [str(source), "--defs", str(self.dir / "defs")]
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["info", *args]), 2)
            self.assertEqual(main(["fix", args[0], str(output), *args[1:]]), 0)
            self.assertEqual(main(["info", str(output), *args[1:]]), 0)
            self.assertEqual(main(["fix", args[0], str(output), *args[1:]]), 1)


@unittest.skipUnless("ROMLIB_ROMS" in os.environ and "ROMLIB_DEFS" in os.environ,
                     "set ROMLIB_ROMS and ROMLIB_DEFS to test real ROMs")
class RealRomTest(unittest.TestCase):
    def test_real_roms(self):
        defs = Definitions(os.environ["ROMLIB_DEFS"])
        paths = sorted(Path(os.environ["ROMLIB_ROMS"]).glob("*.bin"))
        self.assertTrue(paths, "no .bin files found")
        for path in paths:
            with self.subTest(rom=path.name):
                rom = Rom.load(path)
                xmlid = defs.identify(rom)
                self.assertIsNotNone(xmlid)
                declared = defs.checksums(xmlid, len(rom.data))
                checksums = checksums_for(rom, declared)
                self.assertEqual(verify(rom.data, checksums), [])
                self.assertEqual(fix(rom.data, checksums), rom.data)
                for name in defs.table_names(xmlid):
                    table = defs.read_table(xmlid, name, rom)
                    if defs.is_editable(xmlid, name):
                        # Writing back what was read must change nothing.
                        cells = {(r, c): value for r, row in enumerate(table.rows)
                                 for c, value in enumerate(row) if math.isfinite(value)}
                        same = defs.write_cells(xmlid, name, rom, cells)
                        self.assertEqual(same.data, rom.data, name)

                # Edit a table and a byte inside the block checksum, repair,
                # then undo the edit and check the original comes back.
                block = next(c for c in checksums if c.kind == "block")
                table = defs.read_table(xmlid, "High Octane Ignition Timing Map (16x16)", rom)
                for offset in (table.address, block.start + 0x20):
                    changed = Rom(edited(rom.data, offset))
                    located = checksums_for(changed, declared, rom)
                    self.assertEqual(located, checksums)
                    self.assertTrue(verify(changed.data, located))
                    fixed = fix(changed.data, located)
                    self.assertEqual(verify(fixed, located), [])
                    self.assertEqual(fix(edited(fixed, offset), located), rom.data)


if __name__ == "__main__":
    unittest.main()
