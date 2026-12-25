# Definitions for ROM 5ZVS8N02 (Nissan, SH7058, 1 MiB)

Produced by static analysis only. Nothing here has been checked against a running car,
a logger or a factory definition. The ROM image itself is not included.

## Identification

| item | value |
|---|---|
| dump SHA-1 | `f47be2beb69ecdd550085b282ea8607e5cbcdb97` |
| firmware ID (at `0x30F4`) | `5ZVS8N02` |
| CPU string in the FID block | `SH705821N` (the LOADER50 block at `0xE24` says `SH705521N`) |
| vehicle | ROM ID `1AC406` at `0x8FE6`: 2004 Infiniti G35, manual transmission |
| secondary vector table | `0x1000` |
| standard checksum | sum at `0x71F4`, xor at `0x71EC`, whole ROM. Verified |
| alternate checksum | sum at `0x1400`, xor at `0x1404`, range `0x1408`-`0x30F3`. Verified |
| SID 27 / SID 36 keys | `0xEED9A107` / `0xD6A9ED21` (keyset already in `romdb/keysets.csv`) |

Fix the checksums after any edit (`cli_utils/nisckfix2`, or your flashing tool).

## Files

| file | contents |
|---|---|
| `5ZVS8N02.xdf` | TunerPro definition: reference entries, the other located tables, DTC flag words, constants |
| `tables.csv` | each table: address, size, axes, inputs, lookup routine, call sites |
| `dtc.csv` | 243 trouble codes and the calibration flag word for each |
| `scalars.csv` | constants and array bases that code reads directly, with the reading functions |
| `ram.csv` | RAM addresses seen in the code, with names where known |
| `diag_ram_lists.csv` | RAM pointer lists at `0x4CB0` (probably diagnostic live data; index meaning unknown) |
| `ApplyDefs.java` | Ghidra script that applies the names above |

## Reference definition

Names, units and scaling for 76 entries come from a definition of a sibling ROM, the 2004
350Z `CE811` XDF (definitions by Pytrex), supplied by the owner. Its long descriptions are
not copied here. Checks against this ROM:

* every table it shares with the static analysis has the same address, dimensions and axes;
* its knock-window cells match bit 7 of this ROM's ignition maps, 121 of 121 in each map;
* its scaling gives plausible values (rev limit 6600 rpm, target idle 650-1250 rpm,
  stoichiometric target 14.7).

That is strong evidence of a shared layout, not proof that every meaning carries over.

## How far this goes

This is **not** a fully defined ROM.

* **Located:** 310 tables that go through the lookup library, plus entries known from the
  reference. No two located tables overlap and no axis decreases.
* **Named:** the reference entries, the donor matches, the DTC flags and enable bits, and a few constants. 251 tables are still
  unidentified. Where their input variable is known, their axes carry real units; their
  values stay raw.
* **Not resolved:** 13 lookup calls whose pointers could not be recovered, and tables
  reached by indexed access only (the array bases in `scalars.csv`).

## Confidence levels

* `confirmed`: fixed by a public standard or by the code structure, such as the RAM names
  from the OBD-II mode 01 handler (`0x1954C`) and the DTC table.
* `ce811`: taken from the reference definition at the same address.
* `matched`: carried over from a donor ROM by code similarity (see below).
* `inferred`: reasoned from shape and use. Treat as a hypothesis.
* `unknown`: located only.

## Ignition maps

| address | name (CE811) |
|---|---|
| `0x730D` | cold |
| `0x740D` | high octane (identical to `0x730D` in this ROM) |
| `0x750D` | high detonation |

Rows are engine speed (axis `0x92FE`, rpm = x*50), columns are cylinder filling
(axis `0x92EE`, % = x*0.78125). Degrees = `(raw & 0x7F) - 64`, and bit 7 is the knock
window flag. The value is a trim applied to a calculated MBT advance, not the advance
itself. The code that adds it to MBT was not traced here.

## Fuelling

There is no single base fuel map in the reference. The related entries are the MAF table
(`0xA1E8`), K-value (`0x6F24`), target AFR (`0x79FD`) and fuel compensation (`0x786D`).

## NissanDefinitions (AC406)

The owner's `NissanDefinitions` repo defines `AC406` as a child of `CE811`, with the same
firmware ID and no overrides. Its addresses and scaling agree with every entry it shares
with the XDF above. It adds:

* **DTC enable bits** at `0xB460`-`0xB4A3`, listed in `dtc_enable.csv` and as switches in the
  XDF. The code reads these bytes, and the set bits of the first two words match the named
  codes. Other names were not checked one by one.
* **`Flags 1`** at `0x6A0D`, bits unnamed.

Two things in it were not taken over:

* `DTC 18` at `0xB4A4` is not a DTC word in this ROM: it is the RPM axis of the trustful
  torque conversion map (`0xB260`).
* `CE806.xml` (same firmware ID) swaps the names "Misfire Diagnosis Basic Map" and "Map A"
  relative to `CE811.xml`. The `CE811` naming is used here.

## Names matched from donor ROMs

`matched.csv` lists names carried over from another ROM, currently `CF48D` (350Z,
firmware `6GIZ7N4`). For each table address in the donor's definition, the code that loads
it was located in this ROM by comparing instruction sequences and matched RAM variables,
and the address used here was read off. Both ROMs were run through the same dataflow
analysis, so reads through base pointers and computed addresses are followed too.

* **Test:** on names whose address here was already known, the method recovered 73. Two
  others came out swapped: "Misfire Diagnosis Basic Map" and "Map A", where the result
  agrees with `CE806.xml` instead of `CE811.xml`. The `CE811` names were left in place.
* **Coverage:** many donor names were still not matched. The donor is a later ECU with
  different code.
* **Confidence:** `matched` is weaker than `ce811`. Identical stock values support a match,
  but say little for tables that are flat (all 0, 128 or 255).

## Overrun (closed throttle)

The XDF has an `Overrun` category with the fuel cut and restore tables, idle ignition tables
`0x952E` and `0x9526`, deceleration fuel compensation `0x76ED`, and four items traced from
the code (`0x29EFC`, `0x2D5D8`, `0x2D8E2`):

| address | item |
|---|---|
| `0x666A` | countdown that keeps `0x952E` in use after the throttle closes; time unit unknown |
| `0x666B` | warm coolant threshold for `0x952E` (stock 105, read as 55 degC) |
| `0x6522` | offset added to fuel cut and restore speeds under an unidentified flag (stock 600 rpm) |
| `0x99C0` | minimum fuel restore speeds (4 values, thresholds at `0x9199`) |

These come from reading the code and have not been checked by logging or on a car.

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
