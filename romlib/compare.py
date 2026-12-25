"""Find what differs between two ROMs. GPLv3."""

from dataclasses import dataclass


@dataclass
class Comparison:
    changed: list           # names of tables whose values or axes differ
    not_comparable: list    # names found in one ROM only, or in different sizes
    other_bytes: int | None  # differing bytes outside readable tables and
                             # checksums; None if the ROM versions differ


def compare(defs, rom_a, id_a, rom_b, id_b, checksums=()):
    """Compare two identified ROMs table by table."""
    names_a, names_b = set(defs.table_names(id_a)), set(defs.table_names(id_b))
    changed, not_comparable = [], sorted(names_a ^ names_b)
    known = set()
    for name in sorted(names_a & names_b):
        a = defs.read_table(id_a, name, rom_a)
        b = defs.read_table(id_b, name, rom_b)
        for part in (a, a.x_axis, a.y_axis):
            if part and part.span:
                known.update(part.span)
        if shape(a) != shape(b):
            not_comparable.append(name)
        elif is_changed(a, b):
            changed.append(name)

    other = None
    if id_a == id_b:
        for c in checksums:
            known.update(range(c.sum_at, c.sum_at + 4))
            known.update(range(c.xor_at, c.xor_at + 4))
        other = sum(1 for i, (x, y) in enumerate(zip(rom_a.data, rom_b.data))
                    if x != y and i not in known)
    return Comparison(changed, sorted(not_comparable), other)


def shape(table):
    return len(table.rows), len(table.rows[0])


def is_changed(a, b):
    return (a.rows != b.rows or a.bits != b.bits
            or _values(a.x_axis) != _values(b.x_axis)
            or _values(a.y_axis) != _values(b.y_axis))


def _values(axis):
    return axis.values if axis else None
