Troubleshooting
===============

Start with verbose logging, which shows each step of the connection:

.. code-block:: bash

   mw75-streamer --verbose --browser

The quoted messages below are the ones the streamer logs for each problem; ``...``
stands for details that vary. For the remote-control server, see also
:ref:`its troubleshooting section <server-troubleshooting>`.

Installation and platform
-------------------------

**"LSL support is not installed"**
   ``--lsl`` needs the ``lsl`` extra: ``pip install "mw75-streamer[lsl]"`` (or
   ``uv tool install "mw75-streamer[lsl]"`` for the command-line tools). ``pylsl``
   1.16 and newer bundles the LSL library, so no Homebrew package or
   ``DYLD_LIBRARY_PATH`` setting is needed.

**PyObjC fails to install (macOS)**
   PyObjC is installed from prebuilt wheels on supported Python versions. If pip
   tries to build it from source, upgrade pip (``python -m pip install --upgrade
   pip``) and check that you use Python 3.11 or newer.

**"MW75 device support is only available on macOS and Windows"**
   Streaming from the headset is not implemented on Linux yet. Use ``--mock`` for
   development there.

Finding and activating the headset
----------------------------------

**"MW75 not found within 4s. Make sure the headset is powered on, nearby, and not connected to another app over BLE"**
   - Switch the headset on and keep it close to the computer.
   - Close other apps that use the headset over Bluetooth LE, such as a phone app,
     or turn off Bluetooth on that phone.
   - On macOS, check that your terminal app may use Bluetooth (System Settings >
     Privacy & Security > Bluetooth).

**"No paired device found matching '...'"**
   The headset was found over Bluetooth LE, but there is no paired Bluetooth
   Classic device with that name. Pair the headphones in System Settings >
   Bluetooth (macOS) or Settings > Bluetooth & devices (Windows 11).

**"The headset reported that EEG streaming could not start. Make sure it is powered on and worn, then try again"**
   Put the headset on and try again. If it keeps failing, switch the headset off
   and on.

**"BLE activation error: ..."**
   The Bluetooth LE connection failed during activation. Move closer, switch the
   headset off and on, or turn Bluetooth off and on in the system settings.

Opening the data channel
------------------------

**macOS: "Could not open RFCOMM channel 25 (IOReturn 0x...). Is the headset connected to this Mac?"**
   Make sure the headphones are connected to this Mac, not only paired, in System
   Settings > Bluetooth, and not connected to another computer.

**macOS: "RFCOMM connection timeout after 10.0s"**
   The channel did not open in time. Switch the headset off and on, or turn
   Bluetooth off and on, and try again.

**Windows: "No paired Classic Bluetooth devices were available (Windows error ...)"**
   Pair the headphones in Settings > Bluetooth & devices.

**Windows: "RFCOMM connection failed for ... channel 25: ..."**
   Make sure the headset is connected to this PC and not to another device, and
   that you are wearing it.

Streaming stops
---------------

Each of these ends the session with "Data streaming ended unexpectedly: ..." and
exit status 1.

**"No data received for ...s after connecting (threshold 8s). Make sure the headset is powered on and worn, then try again"**
   The data channel opened, but the headset never started streaming. Put the
   headset on before starting: on Windows, the firmware tested so far only streams
   while the headset is worn.

**"No data received for ...s (threshold 8s); the headset may have been powered off or moved out of range"**
   Data stopped in the middle of a session. Check that the headset is on, charged
   and close to the computer.

**"RFCOMM channel closed by device"**
   The headset closed the data channel, for example because it was switched off.
   On Windows, "RFCOMM read failed: ..." means the link failed while reading.

Signal and data quality
-----------------------

**A channel reads about 200001 µV**
   That electrode has no skin contact (lead-off); see :ref:`lead-off`. Adjust the
   fit and move hair away from the electrodes.

**Dropped packets** (gaps in ``Counter``, or the dashboard's drop count)
   - Move closer to the computer and away from Wi-Fi routers and other 2.4 GHz
     devices.
   - Keep callbacks fast; they run on the thread that receives the data.
   - Use ``--verbose`` only while diagnosing: it logs every packet.

**Checksum errors**
   Packets with a bad checksum are dropped and counted; the statistics logged at
   shutdown show how many. ``--verbose`` logs each one.

Outputs
-------

**"Could not start the streamer: ..." with a file error**
   The ``--csv`` or ``--extra`` path cannot be written. Missing parent directories
   are created, so check permissions and free disk space.

**"Could not start the dashboard on port 8090: ..."**
   Another program uses the port. Pick another one with ``--panel-port``.

**The dashboard cannot connect**
   Open it from its ``http://`` address (http://localhost:8090/ by default), not
   from a saved file: the servers refuse connections from pages opened as local
   files and from other websites (see :ref:`server-origins`).

**"WebSocket error: ..." with --ws**
   The streamer connects to the ``--ws`` URL once, at startup, and does not
   reconnect. Start the WebSocket server first, then the streamer. To check the
   output, use ``mw75-test-server --advanced`` (see :doc:`quickstart`). That test
   server, like the other servers in this package, checks the ``Origin`` header the
   streamer sends: connect to it through ``localhost``, an IP address or a local
   host name.

**The LSL stream is not visible**
   Check the name you passed to ``--lsl``, and look for the stream from Python:

   .. code-block:: bash

      python -c "import pylsl; print([s.name() for s in pylsl.resolve_byprop('type', 'EEG', timeout=5)])"

   If the list is empty, check that a firewall is not blocking LSL on your network.

Performance and priority
------------------------

- Callbacks run on the thread that receives the data. Keep them well under 2 ms
  per packet, or hand the work to another thread.
- ``--verbose`` logs every packet and costs CPU time; leave it off for long
  sessions.
- ``sudo`` is not needed. On macOS, the streaming thread already runs at the
  user-interactive quality-of-service class; ``sudo`` only lowers the process
  niceness. On Windows, the streamer raises its own process and thread priority.
  See :doc:`protocol` for details.

Getting help
------------

If a problem persists, open an issue at
https://github.com/arctop/mw75-streamer/issues and include:

- the output of ``mw75-streamer --version`` and ``python --version``
- your operating system and its version
- the command you ran and its output with ``--verbose``
