"""Load a ROM image and parse the metadata Nissan stores in it. GPLv3."""

import struct
from dataclasses import dataclass


class RomError(Exception):
    """The file is not a ROM image this library can work with."""


@dataclass(frozen=True)
class Chip:
    size: int
    setdev: str         # nisprog "setdev" name
    kernel: str         # npkern build that flashes it
    block_bounds: int   # offset, in struct RAMF, of the block checksum bounds
    has_std: bool = True
    has_alt2: bool = False


# From fidtypes[] in cli_utils/nissan_romdefs.c, limited to 350Z/G35 chips.
CHIPS = {
    "SH705507": Chip(512 * 1024, "7055", "npk_SH7055_35.bin", 0x3C),
    "SH705513": Chip(512 * 1024, "7055", "npk_SH7055_35.bin", 0x3C),
    "SH705520": Chip(512 * 1024, "7055", "npk_SH7055_18.bin", 0x44),
    "SH705821": Chip(1024 * 1024, "7058", "npk_SH7058.bin", 0x4C),
    "SH705822": Chip(1024 * 1024, "7058", "npk_SH7058.bin", 0x54,
                     has_std=False, has_alt2=True),
    "SH705823": Chip(1024 * 1024, "7058", "npk_SH7058.bin", 0x4C),
}

ROM_SIZES = {chip.size for chip in CHIPS.values()}

# struct fid_base1_t in cli_utils/nissan_romdefs.h
FID_LEN = 17
FID_CPU = 30
FID_SIZE = 80
RAMF_HEADER = 0xFFFF8000
RAMF_MAX_DISTANCE = 0x300


class Rom:
    def __init__(self, data):
        self.data = bytes(data)
        if len(self.data) not in ROM_SIZES:
            raise RomError(self._describe_bad_size())
        self.fid_offset = self._find_fid()
        fid = self.data[self.fid_offset:self.fid_offset + FID_SIZE]
        self.firmware_id = _text(fid[:FID_LEN])
        self.cpu = _text(fid[FID_CPU:FID_CPU + 8])
        if self.cpu not in CHIPS:
            raise RomError(f"unsupported chip type {self.cpu!r}")
        self.chip = CHIPS[self.cpu]
        if len(self.data) != self.chip.size:
            raise RomError(f"{self.cpu} ROMs are {self.chip.size} bytes, "
                           f"but this file has {len(self.data)}")

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            return cls(f.read())

    def u32(self, offset):
        return struct.unpack_from(">I", self.data, offset)[0]

    def block_bounds(self):
        """(start, end) of the block checksum as recorded in the ROM, or None."""
        ramf = self._find_ramf()
        if ramf is None:
            return None
        start = self.u32(ramf + self.chip.block_bounds)
        end = self.u32(ramf + self.chip.block_bounds + 4)
        if start % 4 or not 8 <= start < end < len(self.data) - 4:
            return None
        return start, end

    def _find_fid(self):
        pos = self.data.find(b"DATABASE")
        # The first match can belong to the LOADER struct, which comes earlier.
        if pos >= FID_LEN and self.data[pos - FID_LEN:].startswith(b"LOADER"):
            pos = self.data.find(b"DATABASE", pos + 1)
        if pos < FID_LEN or pos + 0x100 > len(self.data):
            raise RomError("no Nissan firmware ID found in this file")
        return pos - FID_LEN

    def _find_ramf(self):
        base = self.fid_offset + FID_SIZE
        for distance in range(0, RAMF_MAX_DISTANCE, 4):
            for offset in (base + distance, base - distance):
                if (0 <= offset <= len(self.data) - 0x100
                        and self.u32(offset) == RAMF_HEADER):
                    return offset
        return None

    def _describe_bad_size(self):
        size = len(self.data)
        text = f"unexpected file size {size} bytes (ROMs are 524288 or 1048576)"
        # Text-mode copies on Windows put a CR before each LF, so none is bare.
        lf = self.data.count(b"\n")
        if lf > 100 and lf == self.data.count(b"\r\n"):
            text += ("; every LF byte follows a CR, so the file was probably "
                     "damaged by a text-mode copy. Read the ECU again")
        return text


def _text(raw):
    return raw.split(b"\0")[0].decode("ascii", "replace")
