"""Load RomRaider-format definitions (NissanDefinitions) and read tables. GPLv3."""

import ast
import math
import operator
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .checksum import Checksum, block_checksum
from .rom import Rom

STORAGE = {"uint8": "B", "int8": "b", "uint16": "H", "int16": "h",
           "uint32": "I", "int32": "i", "float": "f"}


class DefinitionError(Exception):
    """A definition is missing, incomplete or inconsistent."""


@dataclass(frozen=True)
class Scaling:
    units: str = ""
    expression: str = "x"
    decimals: int = 2
    to_raw: str | None = None       # inverse expression, if the definition has one


@dataclass
class Axis:
    name: str
    units: str
    values: list
    decimals: int = 0
    span: range | None = None       # bytes it occupies; None if not in the ROM


@dataclass
class Table:
    name: str
    category: str
    description: str
    units: str
    address: int
    rows: list                      # rows of scaled values
    decimals: int
    span: range                     # bytes the values occupy
    x_axis: Axis | None = None
    y_axis: Axis | None = None
    bits: dict = field(default_factory=dict)    # switch name -> bool


class Definitions:
    """The "Nissan Definitions" folder of the NissanDefinitions repository."""

    def __init__(self, folder):
        self._roms = {}
        self._scalings = {}
        for path in sorted(Path(folder).rglob("*.xml")):
            for element in _parse(path):
                if element.tag == "rom":
                    xmlid = element.findtext("romid/xmlid", "").strip()
                    if xmlid in self._roms:
                        raise DefinitionError(f"{xmlid} is defined twice")
                    self._roms[xmlid] = element
                elif element.tag.lower() == "scalingbase":
                    self._scalings.setdefault(element.get("name"), Scaling(
                        element.get("units", ""), element.get("expression"),
                        _decimals(element.get("format", "0.00"), element.get("expression")),
                        element.get("to_byte")))
        if not self._roms:
            raise DefinitionError(f"no definitions found in {folder}")

    def identify(self, rom):
        """Return the ID of the definition that matches a ROM, or None."""
        matches = []
        for xmlid, element in self._roms.items():
            address = element.findtext("romid/internalidaddress", "").strip()
            text = element.findtext("romid/internalidstring", "").strip()
            if address and text:
                offset = int(address, 16)
                raw = text.encode()
                if rom.data[offset:offset + len(raw)] == raw:
                    matches.append(xmlid)
        if len(matches) > 1:
            raise DefinitionError(f"several definitions match: {matches}")
        return matches[0] if matches else None

    def info(self, xmlid):
        romid = self._chain(xmlid)[0].find("romid")
        return {child.tag: (child.text or "").strip() for child in romid}

    def checksums(self, xmlid, rom_size):
        """Checksums listed by a definition or its nearest ancestor."""
        for element in self._chain(xmlid):
            found = element.findall("checksum")
            if found:
                return [_checksum(c, rom_size) for c in found]
        return []

    def table_names(self, xmlid):
        """Tables that can be read."""
        return sorted(name for name, layers in self._tables(xmlid).items()
                      if self._is_described(layers))

    def category(self, xmlid, name):
        """Category path of a table, such as ["Airflow", "Main"]."""
        category = _merge(self._tables(xmlid)[name]).get("category", "")
        return [part for part in category.split("//") if part]

    def undescribed_tables(self, xmlid):
        """Tables with an address but no usable format, so they cannot be read.

        NissanDefinitions has many of these: A2L.xml lacks an entry for them,
        or the entry names a scaling that does not exist.
        """
        return sorted(name for name, layers in self._tables(xmlid).items()
                      if not self._is_described(layers))

    def read_table(self, xmlid, name, rom):
        try:
            layers = self._tables(xmlid)[name]
        except KeyError:
            raise DefinitionError(f"{xmlid} has no table {name!r}") from None
        attrs = _merge(layers)
        cols, count_rows = int(attrs.get("sizex", 1)), int(attrs.get("sizey", 1))
        scaling = self._scaling(layers)
        raw, span = _read(rom, attrs, cols * count_rows)
        values = [evaluate(scaling.expression, v) for v in raw]
        table = Table(
            name=name,
            category=attrs.get("category", ""),
            description=_first_text(layers, "description"),
            units=scaling.units,
            address=int(attrs["storageaddress"], 16),
            rows=[values[i * cols:(i + 1) * cols] for i in range(count_rows)],
            decimals=scaling.decimals,
            span=span,
        )
        for bit in (b for layer in layers for b in layer.findall("bit")):
            table.bits[bit.get("name")] = bool(raw[0] >> int(bit.get("position")) & 1)
        table.x_axis = self._axis(layers, "X Axis", cols, rom)
        table.y_axis = self._axis(layers, "Y Axis", count_rows, rom)
        return table

    def is_editable(self, xmlid, name):
        """Whether write_cells() supports a table. Switches are read-only."""
        layers = self._tables(xmlid)[name]
        return (self._scaling(layers).to_raw is not None
                and not any(layer.find("bit") is not None for layer in layers))

    def write_cells(self, xmlid, name, rom, cells):
        """Return a new Rom with {(row, column): value} stored in a table.

        Each value is rounded to the nearest one the ROM can hold. Raises
        DefinitionError, changing nothing, if any is out of range. Checksums
        are left alone; repair them with fix() before using the result.
        """
        if not self.is_editable(xmlid, name):
            raise DefinitionError(f"{name} cannot be edited")
        layers = self._tables(xmlid)[name]
        attrs, scaling = _merge(layers), self._scaling(layers)
        cols, count_rows = int(attrs.get("sizex", 1)), int(attrs.get("sizey", 1))
        code = ">" + STORAGE[attrs["storagetype"]]
        width = struct.calcsize(code)
        base = int(attrs["storageaddress"], 16)
        _read(rom, attrs, cols * count_rows)        # checks the bounds
        data = bytearray(rom.data)
        for (row, column), value in cells.items():
            if not (0 <= row < count_rows and 0 <= column < cols):
                raise DefinitionError(f"{name} has no cell {row}, {column}")
            offset = base + (row * cols + column) * width
            old, = struct.unpack_from(code, data, offset)
            raw = evaluate(scaling.to_raw, value)
            if not math.isfinite(raw):
                raise DefinitionError(f"{value:g} cannot be stored in {name}")
            if code != ">f":
                raw = round(raw)
                if "mask" in attrs:
                    # The other bits belong to a different table.
                    mask = int(attrs["mask"], 16)
                    if raw < 0 or raw & ~mask:
                        raise DefinitionError(f"{value:g} is out of range for {name}")
                    raw |= old & ~mask
            try:
                struct.pack_into(code, data, offset, raw)
            except (struct.error, OverflowError):
                raise DefinitionError(f"{value:g} is out of range for {name}") from None
        return Rom(data)

    def _axis(self, layers, kind, size, rom):
        found = [axis for layer in layers for axis in layer.findall("table")
                 if axis.get("type", "").endswith(kind)]
        if not found:
            return None
        attrs = _merge(found)
        static = next((a.findall("data") for a in found if a.findall("data")), None)
        if static:
            return Axis(attrs.get("name", ""), "", [d.text.strip() for d in static])
        if "storageaddress" not in attrs:
            return None
        scaling = self._scaling(found)
        raw, span = _read(rom, attrs, size)
        return Axis(attrs.get("name", ""), scaling.units,
                    [evaluate(scaling.expression, v) for v in raw],
                    scaling.decimals, span)

    def _chain(self, xmlid):
        """The definition followed by its ancestors, nearest first."""
        chain, seen = [], set()
        while xmlid:
            if xmlid in seen or xmlid not in self._roms:
                raise DefinitionError(f"bad or missing base definition {xmlid!r}")
            seen.add(xmlid)
            chain.append(self._roms[xmlid])
            xmlid = chain[-1].get("base")
        return chain

    def _tables(self, xmlid):
        """Table name -> elements, nearest first, for tables with an address."""
        tables = {}
        for element in self._chain(xmlid):
            for table in element.findall("table"):
                tables.setdefault(table.get("name"), []).append(table)
        return {name: layers for name, layers in tables.items()
                if any("storageaddress" in layer.attrib for layer in layers)}

    def _is_described(self, layers):
        bases = {s.get("base") for layer in layers for s in layer.iter("scaling")}
        return (any("storagetype" in layer.attrib for layer in layers)
                and bases - {None} <= self._scalings.keys())

    def _scaling(self, layers):
        element = next((s for layer in layers for s in layer.findall("scaling")), None)
        if element is None:
            return Scaling()
        base = element.get("base")
        if base is None:
            return Scaling(element.get("units", ""), element.get("expression", "x"))
        if base not in self._scalings:
            raise DefinitionError(f"unknown scaling {base!r}")
        scaling = self._scalings[base]
        return Scaling(element.get("units", scaling.units), scaling.expression,
                       scaling.decimals, scaling.to_raw)


def evaluate(expression, x):
    """Evaluate a scaling expression without running arbitrary code."""
    return _evaluate(ast.parse(expression, mode="eval").body, x)


_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub,
              ast.Mult: operator.mul, ast.Div: operator.truediv,
              ast.USub: operator.neg}


def _evaluate(node, x):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id == "x":
        return x
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _evaluate(node.left, x), _evaluate(node.right, x)
        if isinstance(node.op, ast.Div) and right == 0:
            return math.inf     # reciprocal scalings of a stored 0
        return _OPERATORS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_evaluate(node.operand, x))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "sqrt" and len(node.args) == 1):
        return math.sqrt(_evaluate(node.args[0], x))
    raise DefinitionError("unsupported scaling expression")


def _parse(path):
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    # ScalingData.xml opens <roms> and relies on "Combine All.bat" to close it.
    if text.startswith("<roms>") and not text.endswith("</roms>"):
        text += "</roms>"
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise DefinitionError(f"{path.name}: {error}") from error
    return list(root) if root.tag == "roms" else [root]


def _checksum(element, rom_size):
    start, end, sum_at, xor_at = (
        int(element.get(key), 16) for key in ("start", "end", "sumloc", "xorloc"))
    # Go by range, since a few files label the block checksum "std".
    if start == 0 and end == rom_size - 1:
        return Checksum("std", 0, rom_size, sum_at, xor_at)
    checksum = block_checksum(start, end)
    if element.get("type") == "alt2" or (checksum.sum_at, checksum.xor_at) != (sum_at, xor_at):
        raise DefinitionError("unsupported checksum in definition")
    return checksum


def _decimals(number_format, expression):
    """Decimal places in a format such as "0.00".

    Raised, up to 6, where that format would hide a change of one raw step.
    """
    places = len(number_format.split()[0].partition(".")[2])
    step = abs(evaluate(expression, 1) - evaluate(expression, 0))
    if 0 < step < math.inf:
        places = max(places, min(6, math.ceil(-math.log10(step))))
    return places


def _merge(layers):
    """Combine attributes; the nearest definition wins."""
    merged = {}
    for layer in reversed(layers):
        merged.update(layer.attrib)
    return merged


def _first_text(layers, tag):
    return next((layer.findtext(tag).strip() for layer in layers
                 if layer.findtext(tag)), "")


def _read(rom, attrs, count):
    code = STORAGE.get(attrs.get("storagetype"))
    if code is None:
        raise DefinitionError(f"unknown storage type {attrs.get('storagetype')!r}")
    offset = int(attrs["storageaddress"], 16)
    fmt = f">{count}{code}"
    span = range(offset, offset + struct.calcsize(fmt))
    if span.stop > len(rom.data):
        raise DefinitionError(f"{attrs.get('name')} runs past the end of the ROM")
    values = struct.unpack_from(fmt, rom.data, offset)
    if "mask" in attrs:
        mask = int(attrs["mask"], 16)
        values = tuple(v & mask for v in values)
    return list(values), span
