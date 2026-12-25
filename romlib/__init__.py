"""Identify Nissan ROMs, read their tables and repair their checksums.

Licensed under GPLv3. The ROM layout and checksum algorithms come from
cli_utils/ (nisrom.c, nislib.c, nissan_romdefs.c), (c) fenugrec.
"""

from .checksum import Checksum, ChecksumError, checksums_for, fix, verify
from .definitions import DefinitionError, Definitions
from .rom import Rom, RomError

__all__ = [
    "Checksum", "ChecksumError", "DefinitionError", "Definitions",
    "Rom", "RomError", "checksums_for", "fix", "verify",
]
