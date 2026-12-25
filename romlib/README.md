# romlib

A Python library (3.10+, no dependencies) that identifies 350Z and G35 ROMs,
reads their tables and repairs their checksums. It only works on files and never
talks to an ECU. GPLv3, like the cli_utils code it is based on.

Run it from the top of the repository:

    python3 -m romlib info rom.bin --defs "../NissanDefinitions/Nissan Definitions"
    python3 -m romlib table rom.bin "MAF Table" --defs ...
    python3 -m romlib fix edited.bin fixed.bin --defs ... [--reference stock.bin]

`fix` writes a new file, and only when it can confirm where every checksum is.
If it refuses, pass the unmodified ROM with `--reference`.

Not supported yet: SH705822 ROMs (350Z HR), which use a different checksum.

From Python, `Definitions.write_cells()` changes table values. Run `fix()` on the
result before using it.

`compare.py` lists the tables that differ between two ROMs.

## Tests

    python3 -m unittest discover -s romlib/tests -t .

ROMs are copyrighted, so none are included. To also test against your own, set
`ROMLIB_DEFS` to the definitions folder and `ROMLIB_ROMS` to a folder of `.bin`
files whose checksums are valid.
