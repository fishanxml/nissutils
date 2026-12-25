# ROM editor

A desktop app that opens 350Z and G35 ROMs, identifies them, checks their
checksums, shows and edits their maps, and compares two ROMs. It works only on
files and never talks to an ECU. It is built on [romlib](../romlib). GPLv3.

You need Python 3.10+ and a copy of NissanDefinitions. From the top of the
repository:

    python -m pip install -r tuner/requirements.txt
    python -m tuner

On first start, choose the `Nissan Definitions` folder. The app remembers it.

## Editing

Select cells and type a value, or use **Adjust cells** to add to them or change
them by a percentage. Values are rounded to the nearest one the ROM can store.
Edited cells are underlined; hover over one to see its original value.

**Save as** corrects the checksums and writes a new file. It never overwrites the
ROM you opened. Axes and on/off switches cannot be edited, and ROMs whose
checksums are not supported (350Z HR) cannot be saved.

A valid checksum means the file is intact, not that the tune is safe to run.

## Tests

    python -m unittest discover -s tuner/tests -t .
