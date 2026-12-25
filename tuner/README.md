# ROM viewer

A desktop app that opens 350Z and G35 ROMs, identifies them, checks their
checksums, shows their maps and compares two ROMs. It only reads files: it does
not edit ROMs or talk to an ECU. It is built on [romlib](../romlib). GPLv3.

You need Python 3.10+ and a copy of NissanDefinitions. From the top of the
repository:

    python -m pip install -r tuner/requirements.txt
    python -m tuner

On first start, choose the `Nissan Definitions` folder. The app remembers it.

Run the tests with:

    python -m unittest discover -s tuner/tests -t .
