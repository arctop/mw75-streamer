Quick Start
===========

Try it without a headset
------------------------

The mock device generates valid EEG packets with synthetic data at 500 Hz on any
operating system:

.. code-block:: bash

   mw75-streamer --mock --browser

This serves the dashboard at http://localhost:8090/ and opens it in your default
browser. Press Ctrl+C in the terminal to stop. ``--mock`` works with every output
below.

Stream from the headset
-----------------------

Pair the headphones and put them on (see :ref:`headset-setup`), then run:

.. code-block:: bash

   mw75-streamer --browser

The streamer finds the headset over Bluetooth LE, switches on EEG streaming, opens
the Bluetooth Classic data channel and starts delivering packets (the details are in
:doc:`protocol`). Press Ctrl+C to stop; the streamer then reconnects over
Bluetooth LE and sends the commands that switch EEG streaming off.

The streamer stops with an error if no data arrives within 8 seconds of
connecting (it then suggests making sure the headset is powered on and worn), or
if data stops arriving for 8 seconds during a session, for example because the
headset was switched off or moved out of range.

Outputs
-------

Outputs can be combined in a single command:

.. code-block:: bash

   mw75-streamer --csv eeg.csv                       # EEG packets to a CSV file
   mw75-streamer --csv eeg.csv --extra events.csv    # ... plus non-EEG device events
   mw75-streamer --ws ws://localhost:8080            # JSON packets to a WebSocket server
   mw75-streamer --lsl MW75_EEG                      # Lab Streaming Layer outlet
   mw75-streamer --browser                           # live dashboard
   mw75-streamer                                     # CSV rows to stdout
   mw75-streamer --csv eeg.csv --ws ws://localhost:8080 --browser

Command-line options
~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Effect
   * - ``--csv PATH``
     - Write EEG packets to a CSV file (missing parent directories are created).
       Also accepted: ``--csv-file``, ``-csv``.
   * - ``--extra PATH``
     - Write non-EEG device events to a second CSV file; without it they are
       discarded. Also accepted: ``--extra-file``, ``-extra``.
   * - ``--ws URL``
     - Send each EEG packet as JSON to a WebSocket server (``ws://`` or ``wss://``).
       Also accepted: ``--websocket``, ``-ws``.
   * - ``--lsl NAME``
     - Publish a Lab Streaming Layer outlet with this name. Needs the ``lsl`` extra.
       Also accepted: ``--lsl-stream``, ``-lsl``.
   * - ``-b``, ``--browser``
     - Serve the dashboard and open it in the default browser.
   * - ``--panel-host HOST``
     - Interface the dashboard server listens on (default ``localhost``).
   * - ``--panel-port PORT``
     - Port of the dashboard server (default ``8090``).
   * - ``--mock``
     - Use the simulated headset: no hardware needed, works on every platform.
   * - ``-v``, ``--verbose``
     - Enable debug logging. It logs every packet, so use it to diagnose problems,
       not for long sessions.
   * - ``--version``
     - Print the version and exit.

Without ``--csv``, ``--ws``, ``--lsl`` or ``--browser``, EEG packets are printed to
stdout as CSV rows, header first. Log messages go to stderr, so
``mw75-streamer > eeg.csv`` produces a clean CSV file.

``--ws`` takes a single URL. The streamer connects at startup and waits up to two
seconds for the handshake. If the server cannot be reached, or closes the
connection later, the streamer logs the error and keeps streaming to its other
outputs; it does not reconnect. While the WebSocket is not connected and no other
output is set, rows are printed to stdout instead.

Exit status
~~~~~~~~~~~

``mw75-streamer`` exits with:

- **0** after Ctrl+C;
- **1** when streaming fails: the headset is not found or cannot be activated, the
  data stream ends unexpectedly, the ``--csv`` or ``--extra`` path cannot be
  written, the dashboard port is in use, ``--lsl`` is used without ``pylsl``, or
  the platform has no headset support and ``--mock`` was not given;
- **2** for invalid arguments.

Browser dashboard
-----------------

``--browser`` serves the dashboard at http://localhost:8090/ (change it with
``--panel-host`` and ``--panel-port``) and opens it in your default browser. The
page is self-contained, with no scripts, fonts or images from the internet, so it
works offline. It connects back over a WebSocket on the same port (path ``/ws``)
and shows:

- live EEG traces that scroll smoothly, a little behind the newest data
- display filters: a 0.5-45 Hz band-pass by default (also 1-30 Hz, a 0.5 Hz
  high-pass, DC removed or raw) and a mains filter for 50 and 60 Hz hum and its
  harmonics. They change only what the page shows; the CSV, LSL and WebSocket
  outputs are never filtered
- per-channel status, including electrodes without skin contact (lead-off)
- packet rate, dropped packets and packet loss; short gaps in the traces are
  bridged and drawn faded, longer ones shaded
- battery level and headset state
- the streamer's log

It has light and dark themes. The same page is served by ``mw75-server`` at
http://localhost:8080/, where it also has Connect and Disconnect buttons (see
:doc:`server`), and by ``mw75-test-server --advanced`` at http://localhost:8080/.
Adding ``?ws=ws://host:port/path`` to the page address makes it connect to another
WebSocket URL.

Open the dashboard from its ``http://`` address. The servers refuse WebSocket
connections from pages served by other websites and from pages opened as local
files, so a copy of the page opened from disk cannot connect unless ``mw75-server``
was started with ``--allow-origin null`` (see :ref:`server-origins`).

Testing a WebSocket consumer
----------------------------

``mw75-test-server`` is a WebSocket sink that receives what ``--ws`` sends:

.. code-block:: bash

   mw75-test-server --advanced                       # terminal 1
   mw75-streamer --mock --ws ws://localhost:8080     # terminal 2

In advanced mode it tracks packet rate, dropped packets and per-channel values, and
serves the dashboard at http://localhost:8080/. Type a command and press Enter in
its terminal: ``b`` opens the dashboard, ``s`` prints statistics, ``h`` lists the
commands and ``q`` stops the server. Without ``--advanced`` it only receives
packets; with ``-v`` it prints every tenth one. ``--host`` and ``--port`` (default
``localhost`` and ``8080``) change where it listens.

Data formats
------------

CSV
~~~

One row per EEG packet. The header is a public format and has not changed:

.. code-block:: text

   Timestamp,EventId,Counter,Ref,DRL,Ch1RawEEG,Ch2RawEEG,Ch3RawEEG,Ch4RawEEG,Ch5RawEEG,Ch6RawEEG,Ch7RawEEG,Ch8RawEEG,Ch9RawEEG,Ch10RawEEG,Ch11RawEEG,Ch12RawEEG,FeatureStatus

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Column
     - Content
   * - ``Timestamp``
     - Time the host received the packet, in Unix seconds with three decimals. The
       packets carry no device clock.
   * - ``EventId``
     - ``239`` for EEG packets.
   * - ``Counter``
     - Packet counter from 0 to 255, wrapping around; a gap means dropped packets.
   * - ``Ref``, ``DRL``
     - REF and DRL electrode values in microvolts.
   * - ``Ch1RawEEG`` ... ``Ch12RawEEG``
     - The 12 EEG channels in microvolts. The ``RawEEG`` names are historical; the
       values are already converted.
   * - ``FeatureStatus``
     - The packet's feature status byte, as an integer.

Values are written with up to six significant digits.

``--extra`` writes non-EEG device events to a second file with the header
``Timestamp,EventId,Counter,DataLength,RawPayloadHex,FeatureStatus``: the host
time, the event ID, the counter, the packet's length byte, bytes 4 to 59 of the
packet in hexadecimal and the feature status byte.

WebSocket JSON
~~~~~~~~~~~~~~

``--ws`` sends one text message per EEG packet:

.. code-block:: json

   {
     "timestamp": 1765000000.123,
     "event_id": 239,
     "counter": 42,
     "ref": 1.5,
     "drl": -2.5,
     "channels": {"ch1": 12.3, "ch2": -4.5, "ch3": 8.1, "ch4": 0.7, "ch5": -3.2, "ch6": 5.5,
                  "ch7": 9.9, "ch8": -1.4, "ch9": 2.2, "ch10": 6.6, "ch11": -7.0, "ch12": 7.8},
     "feature_status": 0,
     "type": "eeg_data"
   }

The fields match the CSV columns; ``timestamp`` and the channel values are sent at
full precision.

Lab Streaming Layer
~~~~~~~~~~~~~~~~~~~

``--lsl NAME`` publishes an outlet named ``NAME`` with type ``EEG``, source ID
``MW75_NAME``, 14 float32 channels (REF, DRL, Ch1 to Ch12, in microvolts) and a
nominal rate of 500 Hz. The channel labels and units are in the stream
description. Each sample is stamped with its receive time converted to the LSL
clock (``pylsl.local_clock()``), so it lines up with other LSL streams; 1.0.x used
Unix time, which did not.

.. _lead-off:

Lead-off
~~~~~~~~

A channel whose electrode has no skin contact reports the raw sentinel value
8388607. Like every sample it is converted to microvolts, so it arrives as about
200001.17 µV, or ``200001`` in CSV files. Comparing data with 8388607 never
matches. Use these helpers instead:

- ``mw75_streamer.data.is_lead_off(value_uv)``: whether a value is the sentinel
  (accepts the rounded CSV value too)
- ``EEGPacket.disconnected_channels``: 0-based indices of the channels in lead-off
- ``mw75_streamer.config.SENTINEL_UV``: the sentinel in microvolts

Use it from Python
------------------

.. code-block:: python

   import asyncio

   from mw75_streamer import EEGPacket, MW75Streamer


   def on_eeg(packet: EEGPacket) -> None:
       # Runs for every packet (nominally 500 times per second): keep it fast
       if packet.disconnected_channels:
           return  # at least one electrode has no skin contact
       print(f"#{packet.counter:3d}  Ch1 {packet.channels[0]:8.1f} µV")


   async def main() -> None:
       streamer = MW75Streamer(eeg_callback=on_eeg, use_mock=True)  # False for the headset
       if not await streamer.start_streaming():
           print("Streaming failed")


   try:
       asyncio.run(main())  # runs until Ctrl+C or until the stream ends
   except KeyboardInterrupt:
       pass

``MW75Streamer`` accepts the same outputs as the command line (``csv_file``,
``extra_file``, ``websocket_url``, ``lsl_stream_name``) plus three callbacks:

- ``eeg_callback(packet)`` receives each valid EEG packet as an ``EEGPacket``;
- ``raw_data_callback(data)`` receives every chunk of bytes from the headset,
  before parsing;
- ``other_event_callback(packet)`` receives each valid non-EEG packet as 63 bytes.

``await streamer.start_streaming()`` returns ``True`` when streaming stops cleanly
and ``False`` when it fails, for example when the headset cannot be found or the
data stream ends unexpectedly. With a headset, Ctrl+C stops streaming and the call
returns ``True``; with ``use_mock=True``, Ctrl+C reaches ``asyncio.run`` as
``KeyboardInterrupt`` after the streamer has cleaned up, as in the example. Output
files are closed in both cases.

Keep in mind:

- Callbacks run on the thread that receives the device data, so keep them well
  under 2 ms per packet, or hand the work to another thread (see
  `examples/threaded_processing.py
  <https://github.com/arctop/mw75-streamer/blob/main/examples/threaded_processing.py>`_).
  An exception raised in a callback is logged and does not stop streaming.
- With a headset, ``start_streaming()`` runs the Bluetooth receive loop on the
  calling thread, so other tasks in the same event loop do not run until streaming
  stops. On macOS, run it on the main thread: IOBluetooth delivers data only while
  the main thread's run loop runs.

An ``EEGPacket`` has these fields:

- ``timestamp``: host receive time in Unix seconds
- ``event_id``: ``239``
- ``counter``: packet counter, 0 to 255, wrapping
- ``ref``, ``drl``: REF and DRL in microvolts
- ``channels``: list of 12 values in microvolts; ``channels[0]`` is Ch1
- ``feature_status``: the feature status byte
- ``checksum_valid``: always ``True`` for delivered packets (packets with a bad
  checksum are dropped)

``packet.to_dict()`` returns the WebSocket JSON shown above without the ``type``
field. The full reference is in :doc:`api`, and the `examples folder
<https://github.com/arctop/mw75-streamer/tree/main/examples>`_ has complete
programs.
