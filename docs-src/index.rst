MW75 EEG Streamer
=================

**mw75-streamer** streams 12-channel EEG (nominal 500 Hz) from Master & Dynamic
MW75 Neuro headphones to CSV files, WebSocket clients, Lab Streaming Layer (LSL),
a live browser dashboard, or your own Python code. It is open source (MIT) and
developed by `Arctop <https://arctop.com>`_.

Try it without a headset (`uv <https://docs.astral.sh/uv/>`_ runs it without
installing anything):

.. code-block:: bash

   uvx mw75-streamer --mock --browser

.. toctree::
   :maxdepth: 2
   :caption: Contents

   installation
   quickstart
   server
   protocol
   troubleshooting
   api

Features
--------

- **12 EEG channels plus REF and DRL** in microvolts, with checksum validation,
  dropped-packet counting and lead-off detection
- **Outputs**: CSV, WebSocket JSON, LSL, stdout and Python callbacks, alone or combined
- **Browser dashboard**: live EEG traces, per-channel lead-off status, packet rate and
  drops, battery and device state, and logs, in a light or dark theme; a single
  self-contained page that works offline
- **Remote-control server**: a WebSocket API that lets other applications connect,
  stream and disconnect the headset
- **Mock device**: synthetic data on any operating system, for development and CI
  without hardware

Quick usage
-----------

.. code-block:: bash

   pip install mw75-streamer

   mw75-streamer --browser                    # live dashboard at http://localhost:8090/
   mw75-streamer --csv eeg.csv                # write a CSV file
   mw75-streamer --ws ws://localhost:8080     # send JSON packets to a WebSocket server
   mw75-streamer --lsl MW75_EEG               # publish an LSL stream (needs the lsl extra)
   mw75-server                                # remote-control server on ws://localhost:8080

Add ``--mock`` to any of these commands to use synthetic data instead of the headset.

Platform support
----------------

==============  ============================  ================
Platform        Streaming from the headset    ``--mock``
==============  ============================  ================
macOS           Yes                           Yes
Windows 11      Yes                           Yes
Linux           Not yet                       Yes
==============  ============================  ================

Python 3.11 or newer is required. Linux has no RFCOMM implementation yet;
contributions are welcome, see
`CONTRIBUTING.md <https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md>`_.

Project links
-------------

- `GitHub repository <https://github.com/arctop/mw75-streamer>`_
- `Issue tracker <https://github.com/arctop/mw75-streamer/issues>`_
- `Package on PyPI <https://pypi.org/project/mw75-streamer/>`_
- `Changelog <https://github.com/arctop/mw75-streamer/blob/main/CHANGELOG.md>`_
- `Arctop <https://arctop.com>`_

Indices
-------

- :ref:`genindex`
- :ref:`modindex`
