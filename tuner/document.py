"""A ROM opened in the app, with everything the window shows about it. GPLv3."""

from pathlib import Path

from romlib import ChecksumError, Rom, checksums_for, verify


class Document:
    def __init__(self, path, defs):
        self.path = Path(path)
        self.rom = Rom.load(path)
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
