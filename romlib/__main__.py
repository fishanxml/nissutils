"""Command line access to romlib. GPLv3."""

import argparse
import sys

from . import (ChecksumError, DefinitionError, Definitions, Rom, RomError,
               checksums_for, fix, verify)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="romlib", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("info", "identify a ROM and check its checksums"),
                       ("fix", "write a copy with corrected checksums"),
                       ("table", "print one table, or list them all")):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("rom")
        cmd.add_argument("--defs", help='path to the "Nissan Definitions" folder')
        cmd.add_argument("--reference", help="unmodified ROM of the same version")
        if name == "fix":
            cmd.add_argument("output", help="new file; must not exist")
        if name == "table":
            cmd.add_argument("name", nargs="?")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ChecksumError, DefinitionError, RomError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def run(args):
    rom = Rom.load(args.rom)
    defs = Definitions(args.defs) if args.defs else None
    xmlid = defs.identify(rom) if defs else None

    if args.command == "table":
        if not xmlid:
            raise DefinitionError("no matching definition; pass --defs")
        if not args.name:
            print("\n".join(defs.table_names(xmlid)))
            return 0
        print_table(defs.read_table(xmlid, args.name, rom))
        return 0

    declared = defs.checksums(xmlid, len(rom.data)) if xmlid else ()
    reference = Rom.load(args.reference) if args.reference else None

    if args.command == "info":
        print(f"firmware:   {rom.firmware_id}")
        print(f"chip:       {rom.cpu} (setdev {rom.chip.setdev}, {rom.chip.kernel})")
        if xmlid:
            info = defs.info(xmlid)
            print(f"definition: {xmlid}, {info.get('year')} {info.get('model')} "
                  f"{info.get('transmission')}, {len(defs.table_names(xmlid))} tables")
            missing = defs.undescribed_tables(xmlid)
            if missing:
                print(f"            {len(missing)} more have an address but no "
                      "usable format and are skipped")
        elif defs:
            print("definition: none matches")
        checksums = checksums_for(rom, declared, reference)
        wrong = verify(rom.data, checksums)
        for c in checksums:
            state = "WRONG" if c in wrong else "ok"
            print(f"checksum:   {c.kind} at 0x{c.sum_at:X}/0x{c.xor_at:X} {state}")
        return 2 if wrong else 0

    fixed = fix(rom.data, checksums_for(rom, declared, reference))
    with open(args.output, "xb") as f:
        f.write(fixed)
    print(f"wrote {args.output}")
    return 0


def print_table(table):
    print(f"{table.name} @ 0x{table.address:X} [{table.units}]")
    for name, on in table.bits.items():
        print(f"  {'on ' if on else 'off'} {name}")
    if table.bits:
        return
    if table.x_axis:
        print("\t" + "\t".join(map(_format, table.x_axis.values)))
    for i, row in enumerate(table.rows):
        label = _format(table.y_axis.values[i]) if table.y_axis else ""
        print(label + "\t" + "\t".join(map(_format, row)))


def _format(value):
    return value if isinstance(value, str) else f"{value:g}"


if __name__ == "__main__":
    sys.exit(main())
