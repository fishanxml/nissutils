"""A ROM opened in the app, with everything the window shows about it. GPLv3."""

import os
import tempfile
from pathlib import Path

from romlib import ChecksumError, Rom, checksums_for, fix, verify


class Document:
    def __init__(self, path, defs):
        self.path = Path(path)
        self.source = self.path     # never overwritten
        self.rom = self.original = Rom.load(path)
        self.xmlid = defs.identify(self.rom)
        self.info = defs.info(self.xmlid) if self.xmlid else {}
        self.checksums = []
        self.checksum_ok, self.checksum_text = self._check(defs)

    @property
    def vehicle(self):
        if not self.xmlid:
            return "Unknown vehicle"
        parts = [self.info.get(key, "") for key in ("year", "model", "transmission", "market")]
        return " ".join(p for p in parts if p and not p.startswith("Unk"))

    def save(self, path):
        """Write the ROM with corrected checksums, then read it back."""
        path = Path(path)
        if path.exists() and path.samefile(self.source):
            raise ValueError("Choose a new name. The ROM you opened is never overwritten.")
        if not self.checksums:
            raise ValueError(self.checksum_text)
        fixed = fix(self.rom.data, self.checksums)
        # Write beside the target first, so a failure cannot leave half a ROM.
        handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "wb") as f:
                f.write(fixed)
            if Path(temporary).read_bytes() != fixed:
                raise OSError("The saved file does not match. Try another drive.")
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        self.path = path

    def _check(self, defs):
        """(True, False or None if unknown, message)"""
        try:
            declared = (defs.checksums(self.xmlid, len(self.rom.data))
                        if self.xmlid else ())
            self.checksums = checksums_for(self.rom, declared)
        except ChecksumError as error:
            return None, f"Checksums not checked: {error}"
        wrong = verify(self.rom.data, self.checksums)
        if wrong:
            return False, "Checksum wrong: " + ", ".join(c.kind for c in wrong)
        return True, "Checksums valid"
