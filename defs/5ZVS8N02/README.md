# Definitions for ROM 5ZVS8N02 (Nissan, SH7058, 1 MiB)

Produced by static analysis only. Nothing here has been checked against a running car,
a logger or a factory definition. The ROM image itself is not included.

## Identification

| item | value |
|---|---|
| dump SHA-1 | `f47be2beb69ecdd550085b282ea8607e5cbcdb97` |
| firmware ID (at `0x30F4`) | `5ZVS8N02` |
| CPU string in the FID block | `SH705821N` (the LOADER50 block at `0xE24` says `SH705521N`) |
| vehicle | reported by the owner as a G35, 2003/04. The dump was not used to confirm it |
| secondary vector table | `0x1000` |
| standard checksum | sum at `0x71F4`, xor at `0x71EC`, whole ROM. Verified |
| alternate checksum | sum at `0x1400`, xor at `0x1404`, range `0x1408`-`0x30F3`. Verified |
| SID 27 / SID 36 keys | `0xEED9A107` / `0xD6A9ED21` (keyset already in `romdb/keysets.csv`) |

Fix the checksums after any edit (`cli_utils/nisckfix2`, or your flashing tool).

## Files

| file | contents |
|---|---|
| `5ZVS8N02.xdf` | TunerPro definition: 310 tables, DTC flag words, 4 constants |
| `tables.csv` | each table: address, size, axes, inputs, lookup routine, call sites |
| `dtc.csv` | 243 trouble codes and the calibration flag word for each |
| `scalars.csv` | constants and array bases that code reads directly, with the reading functions |
| `ram.csv` | RAM addresses seen in the code, with names where known |
| `diag_ram_lists.csv` | RAM pointer lists at `0x4CB0` (probably diagnostic live data; index meaning unknown) |
| `ApplyDefs.java` | Ghidra script that applies the names above |

## How far this goes

This is **not** a fully defined ROM.

* **Located:** tables that go through the lookup library. Their address, size, element width
  and axes come from the code. Over the 310 tables no two overlap and no axis decreases.
* **Named:** only a handful. 306 tables are listed as unidentified, with their size and
  input variables. Table values are raw, with no unit scaling.
* **Coverage:** about 90% of the non-zero bytes in `0x6300`-`0xC6CF` belong to a table,
  an axis, a directly read constant or the DTC structures. Accounted for is not the same
  as understood: most constants have an address and readers, but no meaning.
* **Not resolved:** 13 lookup calls whose pointers could not be recovered, tables reached
  by indexed access only (the array bases in `scalars.csv`), and the block at `0x8E88`.

## Confidence levels

* `confirmed`: fixed by a public standard or by the code structure. RAM names taken from the
  OBD-II mode 01 handler (`0x1954C`) are of this kind, as are the DTC table and the MAF
  transfer table at `0xA1E8` (64 points over MAF sensor voltage).
* `inferred`: reasoned from shape and use. Treat as a hypothesis.
* `unknown`: located only.

## Ignition maps (inferred)

| address | role |
|---|---|
| `0x730D` | main map, 16x16 |
| `0x740D` | alternate, byte-identical to `0x730D` |
| `0x750D` | retarded map (177 of 256 cells differ from `0x730D`), likely low octane |

Rows are load (`0xFFFF85A6`, axis `0x92FE`), columns are engine speed (`0xFFFF846A`,
axis `0x92EE`). Bit 7 of each cell is a flag, probably knock control enable.

**Why this is not confirmed:** the raw cells (43-71) are too high to be degrees BTDC, and
the path from the looked-up value to the final advance (`0xFFFF1D4A`) was not traced.
Do not tune from these until you have logged advance against the cell in use.

Main fuel maps have not been identified.

## Lookup library

All tables have a fixed size set by the entry point called; there are no table descriptors.
Axis search returns an index and a 16-bit fraction; `0x5C80`/`0x6020` interpolate.

| entry | layout |
|---|---|
| `0x5924`-`0x5A00`, `0x5C18` | 1D with implied uniform axis (4 to 64 points) |
| `0x5A44`-`0x5B0C`, `0x5C30`, `0x5C58` | 1D with explicit axis (8, 16 or 32 points) |
| `0x568C`-`0x5880`, `0x58B4`-`0x58F0`, `0x5BA8`, `0x5BDC` | 2D, 4x4, 8x8 or 16x16, row-major |
| `0x5814` | 16x16 u8, bit 7 is a flag |

## DTC structures

Records are 12 bytes from `0xB7A0`; the code is at offset 6. A pointer table at `0xC304`
(243 entries, same order) points to a 16-bit flag word per code. Bits `0x0001`/`0x0002`
set lamp priority; `0x0080`, `0x0400` and `0x2000` are tested by the code, and their exact
effect is not verified.
