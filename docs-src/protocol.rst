How It Works
============

This page describes how mw75-streamer talks to the headset and processes its data.
The protocol constants (command bytes, UUIDs, timings, packet layout) live in
:mod:`mw75_streamer.config`.

Overview
--------

A session has four steps:

1. **Activation over Bluetooth LE.** Find the headset and send the commands that
   switch EEG streaming on, then close the Bluetooth LE connection.
2. **Data over Bluetooth Classic.** Open RFCOMM channel 25 on the paired headset
   and receive 63-byte packets.
3. **Processing.** Frame and validate the packets, convert them to microvolts and
   pass them to every output.
4. **Shutdown.** Close the data channel, reconnect over Bluetooth LE and send the
   commands that switch EEG streaming off.

Activation over Bluetooth LE
----------------------------

**Discovery.** The streamer scans for a Bluetooth LE device whose advertised name
contains ``MW75`` (in any case) and stops at the first match. The scan gives up
after 4 seconds; the headset must be powered on, nearby and not connected to
another app over Bluetooth LE.

**Commands.** The streamer connects, subscribes to the headset's status
characteristic and writes three commands to its command characteristic:

1. ``ENABLE_EEG``, then waits 100 ms
2. ``ENABLE_RAW_MODE``, then waits 500 ms
3. ``BATTERY``, then waits 500 ms

======================  ====================  ==================================
Command                 Bytes                 Sent
======================  ====================  ==================================
``ENABLE_EEG``          ``09 9A 03 60 01``    At activation
``ENABLE_RAW_MODE``     ``09 9A 03 41 01``    At activation
``BATTERY``             ``09 9A 03 14 FF``    At activation, for the battery level
``DISABLE_RAW_MODE``    ``09 9A 03 41 00``    At shutdown
``DISABLE_EEG``         ``09 9A 03 60 00``    At shutdown
======================  ====================  ==================================

**Acknowledgments are informational.** The headset may not acknowledge the
commands and still start streaming, so the streamer does not wait for replies.
Only an explicit failure status in the reply to ``ENABLE_RAW_MODE`` stops
activation, with the message "The headset reported that EEG streaming could not
start". Data arriving on the data channel is the real confirmation. The streamer
logs which commands were acknowledged.

**Battery level.** The battery level comes from the reply to ``BATTERY`` or from a
battery-level notification the headset sends during activation. It is shown in the
dashboard and reported by ``mw75-server``; it is not updated while streaming.

**Closing Bluetooth LE.** After activation the streamer disconnects Bluetooth LE
and waits half a second before opening the data channel. macOS 26 (Tahoe) requires
this: while the Bluetooth LE connection stays open, the data channel never delivers
its events. The streamer does it on every platform.

Data over Bluetooth Classic
---------------------------

The streamer looks up the paired Bluetooth Classic device whose name contains the
name found during discovery, and opens RFCOMM (serial port) channel 25 on it,
waiting up to 10 seconds for the channel to open.

**macOS.** The channel is opened with IOBluetooth through PyObjC. IOBluetooth
delivers channel events only while the main thread's ``NSRunLoop`` runs, so
``mw75-streamer`` runs the loop in 1 ms slices on the main thread, and
``mw75-server`` interleaves those slices with its asyncio event loop.

**Windows.** The channel is a Python ``socket`` with the built-in ``AF_BLUETOOTH``
and ``BTPROTO_RFCOMM`` constants, read in a blocking loop. Paired devices are listed
through the Windows Bluetooth API (``bthprops.cpl``, via ``ctypes``), and devices
that are currently connected are tried first.

**Both platforms** use `bleak <https://github.com/hbldh/bleak>`_ for Bluetooth LE
(CoreBluetooth on macOS, WinRT on Windows).

**Mock device.** ``--mock`` skips Bluetooth entirely: a worker thread generates
valid packets (correct sync byte, counter and checksum) with random values at an
average of 500 per second.

**Linux** has no RFCOMM implementation yet, so it supports mock mode only.
Contributions are welcome; see `CONTRIBUTING.md
<https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md>`_.

Packet format
-------------

Each packet is 63 bytes. Multi-byte values are little-endian.

============  ===================================================================
Bytes         Content
============  ===================================================================
0             Sync byte ``0xAA``
1             Event ID: ``239`` (``0xEF``) for EEG data
2             Payload length: ``0x3C`` (60) for EEG packets
3             Counter, 0 to 255, incremented for each packet and wrapping around
4 to 7        REF, float32, in microvolts
8 to 11       DRL, float32, in microvolts
12 to 59      12 EEG channels, float32 each, in raw ADC counts
60            Feature status byte
61 to 62      Checksum: the sum of bytes 0 to 60, lowest 16 bits
============  ===================================================================

**Conversion.** Each EEG channel is multiplied by ``0.023842``
(``config.EEG_SCALING_FACTOR``) to give microvolts. REF and DRL are already in
microvolts and are passed through unchanged.

**Lead-off.** A channel whose electrode has no skin contact reports the raw value
8388607 (``0x7FFFFF``). It is scaled like every other sample and arrives as about
200001.17 µV (``config.SENTINEL_UV``); see :ref:`lead-off`.

Framing and validation
----------------------

The data channel delivers bytes in chunks that do not line up with packets, so the
packet processor keeps a buffer across chunks:

1. It looks for the sync byte ``0xAA``.
2. Once 63 bytes are available from there, it verifies the checksum. On a mismatch
   it counts an invalid packet and moves on by one byte, because ``0xAA`` can also
   occur inside a packet.
3. A packet with a valid checksum is passed on. Event ID 239 is parsed as EEG; any
   other event ID is passed on unparsed (to ``--extra`` and
   ``other_event_callback``).
4. A partial packet stays in the buffer for the next chunk. If more than ten
   packets' worth of bytes accumulates without a valid packet, the older bytes are
   discarded and the search for the sync byte starts again.

Checksum failures are counted in the statistics logged at shutdown, and
``--verbose`` logs each one.

**Dropped packets.** Consecutive packets have consecutive counters (modulo 256), so
a jump in the counter shows how many packets were lost. The dashboard and
``mw75-test-server --advanced`` count drops this way.

**Rate.** The nominal rate is 500 packets per second, or 31.5 kB/s of packet data.
The rate actually received depends on the Bluetooth link; the dashboard shows it
along with the drop count.

Stream health
-------------

Once activated, the headset streams continuously, so a quiet channel means
something went wrong. The data channel is watched for three conditions:

- **No data within 8 seconds of connecting.** The headset never started streaming.
  The streamer stops with "No data received for ... after connecting ... Make sure
  the headset is powered on and worn, then try again". On Windows, the firmware
  tested so far only streams while the headset is worn, so starting with the
  headset off your head produces this error.
- **Data stops for 8 seconds.** The headset was most likely switched off or moved
  out of range.
- **The headset closes the channel** ("RFCOMM channel closed by device"). On
  Windows, a failed read also ends the stream.

``mw75-streamer`` then exits with status 1. ``mw75-server`` reports these cases to
its clients as ``DATA_STREAM_TIMEOUT`` or ``DEVICE_ERROR`` (see :doc:`server`).

Shutdown
--------

On Ctrl+C, or when the stream ends, the streamer closes the data channel, scans
for the same headset again (by its Bluetooth LE address, then by name if the
address is not found), reconnects over Bluetooth LE and sends
``DISABLE_RAW_MODE``, waits 100 ms, sends ``DISABLE_EEG``, waits 500 ms and
disconnects. If it cannot find the headset, for example because it
was switched off, it logs a warning and finishes anyway.

Thread priority
---------------

The receive loop runs at raised priority, best effort:

- **macOS:** the streaming thread's quality-of-service class is set to
  user-interactive, which needs no special privileges. Only when run as root (with
  ``sudo``) does the streamer also lower the process niceness to -10. Running with
  ``sudo`` is not needed, and not recommended for normal use.
- **Windows:** the process priority class is raised to high and the receive
  thread's priority to highest.

Neither is real-time scheduling.
