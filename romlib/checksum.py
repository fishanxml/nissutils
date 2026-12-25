"""Verify and repair ROM checksums. GPLv3.

Each checksum is a 32-bit sum and a 32-bit xor over big-endian words:

- "std" covers the whole ROM except its own two stored values.
- "block" covers a small range, stored in the 8 bytes just before the range.
  NissanDefinitions and nisrom call it "alt".

The std range includes the block checksum, so block is repaired first.
"""

import struct
from dataclasses import dataclass


class ChecksumError(Exception):
    """The checksums cannot be located or repaired safely."""


@dataclass(frozen=True)
class Checksum:
    kind: str       # "std" or "block"
    start: int
    size: int
    sum_at: int
    xor_at: int

    def compute(self, data):
        """Return the (sum, xor) that should be stored."""
        words = struct.unpack_from(f">{self.size // 4}I", data, self.start)
        total, xor = sum(words), 0
        for word in words:
            xor ^= word
        for offset in (self.sum_at, self.xor_at):
            if self.start <= offset < self.start + self.size:
                stored = _u32(data, offset)
                total -= stored
                xor ^= stored
        return total & 0xFFFFFFFF, xor

    def stored(self, data):
        return _u32(data, self.sum_at), _u32(data, self.xor_at)

    def is_valid(self, data):
        return self.compute(data) == self.stored(data)


def block_checksum(start, end):
    # Same rounding as validate_altcks() in cli_utils/nisrom.c
    size = ((end + 1 - start) & ~3) + 4
    return Checksum("block", start, size, start - 8, start - 4)


def find_std(data):
    """Locate the std checksum. Only works while it is still valid."""
    words = struct.unpack(f">{len(data) // 4}I", data)
    total, xor = sum(words), 0
    for word in words:
        xor ^= word
    # With both stored values included, xor over the ROM leaves the stored sum.
    want_sum, want_xor = xor, (total - 2 * xor) & 0xFFFFFFFF
    sums = [i * 4 for i, word in enumerate(words) if word == want_sum]
    xors = [i * 4 for i, word in enumerate(words) if word == want_xor]
    pairs = [(s, x) for s in sums for x in xors if s != x]
    if len(pairs) != 1:
        return None
    return Checksum("std", 0, len(data), *pairs[0])


def checksums_for(rom, declared=(), reference=None):
    """Locate every checksum in a ROM, in the order they must be repaired.

    `declared` holds Checksums from a definition. `reference` is an unmodified
    Rom with the same firmware ID, used to locate or confirm them.
    Raises ChecksumError unless every checksum is confirmed.
    """
    if rom.chip.has_alt2 or not rom.chip.has_std:
        raise ChecksumError(f"{rom.cpu} ROMs use a checksum this library "
                            "does not support yet")
    if reference and reference.firmware_id != rom.firmware_id:
        raise ChecksumError(f"reference ROM is {reference.firmware_id}, "
                            f"not {rom.firmware_id}")
    images = [rom.data] + ([reference.data] if reference else [])
    result = []

    declared_block = _single(declared, "block")
    bounds = rom.block_bounds()
    block = block_checksum(*bounds) if bounds else None
    if block and declared_block and block != declared_block:
        raise ChecksumError("the ROM and its definition disagree about the "
                            "block checksum")
    if block and not declared_block:
        # Some SH705507 ROMs record bounds but have no such checksum.
        if not any(block.is_valid(image) for image in images):
            raise ChecksumError("the ROM may have a block checksum that its "
                                "definition does not list; supply a stock ROM "
                                "to confirm it")
    block = block or declared_block
    if block:
        result.append(block)

    declared_std = _single(declared, "std")
    found_std = next(filter(None, map(find_std, images)), None)
    if found_std and declared_std and found_std != declared_std:
        raise ChecksumError("the ROM and its definition disagree about the "
                            "std checksum")
    std = found_std or declared_std
    if not std:
        raise ChecksumError("cannot locate the std checksum; supply a stock "
                            "ROM or a definition that lists it")
    result.append(std)
    return result


def verify(data, checksums):
    """Return the checksums that are wrong."""
    return [c for c in checksums if not c.is_valid(data)]


def fix(data, checksums):
    """Return a copy of data with every checksum correct."""
    out = bytearray(data)
    for checksum in sorted(checksums, key=lambda c: c.kind == "std"):
        total, xor = checksum.compute(out)
        struct.pack_into(">I", out, checksum.sum_at, total)
        struct.pack_into(">I", out, checksum.xor_at, xor)
    if verify(out, checksums):
        raise ChecksumError("checksums are still wrong after repair")
    return bytes(out)


def _single(checksums, kind):
    matches = [c for c in checksums if c.kind == kind]
    if len(matches) > 1:
        raise ChecksumError(f"the definition lists several {kind} checksums")
    return matches[0] if matches else None


def _u32(data, offset):
    return struct.unpack_from(">I", data, offset)[0]
