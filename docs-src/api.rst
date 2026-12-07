API Reference
=============

The package's top level re-exports the classes most programs need:

.. code-block:: python

   from mw75_streamer import EEGPacket, MW75Streamer

``mw75_streamer`` also exports ``PacketProcessor``, ``ChecksumStats``, the output
classes (``CSVWriter``, ``WebSocketStreamer``, ``LSLStreamer``, ``StdoutStreamer``)
and the device classes ``MW75Device``, ``BLEManager`` and ``RFCOMMManager``. The
device classes are ``None`` on platforms without headset support (Linux), and
``RFCOMMManager`` is the macOS or the Windows implementation depending on the
platform. :doc:`quickstart` shows a complete callback example.

.. contents:: Modules
   :local:
   :depth: 1

Streamer
--------

.. automodule:: mw75_streamer.main

Data processing
---------------

Packets
~~~~~~~

.. automodule:: mw75_streamer.data.packet_processor

Outputs
~~~~~~~

.. automodule:: mw75_streamer.data.streamers

Device
------

Device coordinator
~~~~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.device.mw75_device

Bluetooth LE activation
~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.device.ble_manager

RFCOMM on macOS
~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.device.rfcomm_manager

RFCOMM on Windows
~~~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.device.windows_rfcomm_manager

Mock device
~~~~~~~~~~~

.. automodule:: mw75_streamer.device.mock_rfcomm_manager

Stream watchdog
~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.device.stream_watchdog

Servers and dashboard
---------------------

Remote-control server
~~~~~~~~~~~~~~~~~~~~~

The message protocol is described in :doc:`server`.

.. automodule:: mw75_streamer.server.ws_server

Dashboard panel server
~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.panel.panel_server

Dashboard page and origin policy
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.web

WebSocket test servers
~~~~~~~~~~~~~~~~~~~~~~

.. automodule:: mw75_streamer.testing.websocket_server

Configuration
-------------

.. automodule:: mw75_streamer.config
