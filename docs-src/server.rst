Remote-Control Server
=====================

``mw75-server`` runs a WebSocket server that lets other applications control the
headset: connect it, receive EEG packets, status updates and logs, and disconnect
it. Several clients can be connected at once.

``mw75-streamer --ws`` works the other way around: it connects *to* your WebSocket
server and only sends EEG packets. ``mw75-server`` *is* the server: clients connect
to it and send commands.

The JSON messages described on this page are a public API for third-party
applications. New fields may be added over time, so ignore fields you do not know.

Starting the server
-------------------

.. code-block:: bash

   mw75-server                                         # ws://localhost:8080
   mw75-server --mock                                  # simulated headset, any OS
   mw75-server --port 9000                             # another port
   mw75-server --allow-origin https://app.example.com  # accept a web app hosted elsewhere
   mw75-server --verbose                               # debug logging

``python -m mw75_streamer.server`` works the same way.

.. list-table::
   :header-rows: 1
   :widths: 32 68

   * - Option
     - Effect
   * - ``--host HOST``
     - Interface to listen on (default ``localhost``). ``0.0.0.0`` listens on all
       interfaces; read :ref:`server-security` first.
   * - ``-p``, ``--port PORT``
     - Port for the WebSocket server and the dashboard (default ``8080``).
   * - ``--allow-origin ORIGIN``
     - Also accept browser pages from this origin; repeatable. See
       :ref:`server-origins`.
   * - ``--mock``
     - Use the simulated headset: no hardware needed, works on every platform.
   * - ``-v``, ``--verbose``
     - Debug logging. Without it, the package's log output, on the console and
       forwarded to clients, only includes warnings and errors; the server still
       prints its progress.
   * - ``--version``
     - Print the version and exit.

The server starts idle: it does not touch the headset until a client sends
``connect``. Stop it with Ctrl+C.

The same port serves the :ref:`dashboard <server-dashboard>` at
http://localhost:8080/. WebSocket clients may connect on any path, so
``ws://localhost:8080`` (as in 1.0.x) and ``ws://localhost:8080/ws`` (used by the
dashboard) both work.

Connection model
----------------

- **Many clients.** Any number of clients can be connected at once. Every client
  receives status updates, EEG data, heartbeats, device errors and, once a client
  has sent ``connect``, log messages.
- **One controller.** The client that sends ``connect`` controls the headset. While
  it is connected, ``connect`` and ``disconnect`` from other clients get a
  ``DEVICE_CONTROL_TAKEN`` error.
- **Control is released** when the controlling client disconnects. The headset stays
  connected while other clients remain, and every remaining client is told that
  control is available. While no client has control, any client can send
  ``disconnect``; ``connect`` returns ``ALREADY_CONNECTED`` until the headset has
  been disconnected.
- **The last client leaving** disconnects the headset and stops auto-reconnect.
- **Broadcasts** let clients relay their own messages to each other.

Message format
--------------

Every message, in both directions, is a JSON object with three fields:

.. code-block:: json

   {
     "id": "unique-message-id",
     "type": "message-type",
     "data": {}
   }

- ``id``: an identifier such as a UUID. Replies to a command (``command_ack``,
  ``pong``, the ``status`` reply and errors about the command) carry the ``id`` of
  the command; if the command had none, or could not be parsed, the server
  generates one. Messages the server sends on its own get a new UUID.
- ``type``: the message type, listed below.
- ``data``: the payload. Commands without parameters may omit it.

Client commands
---------------

connect
~~~~~~~

Connect to the headset and take control of it:

.. code-block:: json

   {
     "id": "msg-1",
     "type": "connect",
     "data": {
       "auto_reconnect": true,
       "log_level": "ERROR"
     }
   }

**Parameters:**

- ``auto_reconnect`` (boolean, default ``false``): reconnect automatically when the
  connection fails or drops; see :ref:`server-auto-reconnect`.
- ``log_level`` (string, default ``"ERROR"``): the lowest level of log messages
  forwarded to clients: ``"DEBUG"``, ``"INFO"``, ``"WARNING"`` or ``"ERROR"``
  (case does not matter). See :ref:`server-logs`.

**Response:** a ``command_ack`` to the sender, then ``status`` updates to every
client (``connecting``, then ``connected``) and ``eeg_data`` messages. The
acknowledgment only confirms the command; if the connection fails, an ``error``
message follows (for example ``BLE_ACTIVATION_FAILED``).

**Errors:** ``DEVICE_CONTROL_TAKEN`` (another client has control),
``ALREADY_CONNECTED`` (the headset is connected or connecting) and
``INVALID_LOG_LEVEL``.

disconnect
~~~~~~~~~~

Disconnect from the headset and stop auto-reconnect:

.. code-block:: json

   {
     "id": "msg-2",
     "type": "disconnect",
     "data": {}
   }

**Response:** a ``command_ack`` to the sender, then ``status`` updates to every
client: ``disconnecting`` and finally ``idle`` (a ``disconnected`` update may come
in between). If no headset is connected, every client receives an ``idle`` status
with the message "No active device connection" instead. In mock mode,
``disconnect`` stops the synthetic stream.

**Errors:** ``DEVICE_CONTROL_TAKEN`` (another client has control).

status
~~~~~~

Ask for the current state:

.. code-block:: json

   {
     "id": "msg-3",
     "type": "status",
     "data": {}
   }

**Response,** to the sender only:

.. code-block:: json

   {
     "id": "msg-3",
     "type": "status",
     "data": {
       "device_state": "connected",
       "auto_reconnect": true,
       "log_level": "ERROR",
       "battery_level": 85,
       "device_address": "AA:BB:CC:DD:EE:FF",
       "has_control": true,
       "total_clients": 3
     }
   }

- ``device_state``: the connection state (see :ref:`connection states
  <server-states>`). This reply calls it ``device_state``; status updates call it
  ``state``.
- ``auto_reconnect``: whether auto-reconnect is enabled.
- ``log_level``: the log level set by the last ``connect`` (``"ERROR"`` if none).
- ``battery_level``: battery percentage (0 to 100), or ``null`` if unknown.
- ``device_address``: the headset's Bluetooth address as reported by the operating
  system, or ``null`` when no headset is connected.
- ``has_control``: whether this client controls the headset.
- ``total_clients``: the number of connected clients.

ping
~~~~

Optional keepalive; the server also sends heartbeats on its own.

.. code-block:: json

   {
     "id": "msg-4",
     "type": "ping",
     "data": {}
   }

**Response:**

.. code-block:: json

   {
     "id": "msg-4",
     "type": "pong",
     "data": {
       "timestamp": 1765000000.123
     }
   }

broadcast
~~~~~~~~~

Relay any JSON object to every other connected client. It does not need control of
the headset.

.. code-block:: json

   {
     "id": "msg-5",
     "type": "broadcast",
     "data": {
       "custom_field": "your data",
       "another_field": 123
     }
   }

**Response** to the sender:

.. code-block:: json

   {
     "id": "msg-5",
     "type": "command_ack",
     "data": {
       "command": "broadcast",
       "message": "Message broadcast to 2 other client(s)",
       "recipients": 2
     }
   }

**Received by every other client,** with the sender's ``id``:

.. code-block:: json

   {
     "id": "msg-5",
     "type": "broadcast",
     "data": {
       "from": "192.168.1.100:54321",
       "data": {
         "custom_field": "your data",
         "another_field": 123
       },
       "timestamp": 1765000000.123
     }
   }

``from`` is the sender's IP address and port as seen by the server.

Server messages
---------------

command_ack
~~~~~~~~~~~

Confirms that a command was received. The ``data`` depends on the command:

.. code-block:: json

   {
     "id": "msg-1",
     "type": "command_ack",
     "data": {
       "command": "connect",
       "message": "Connect command received, initiating device connection",
       "auto_reconnect": true,
       "log_level": "INFO"
     }
   }

For ``disconnect``, ``data`` is ``{"command": "disconnect", "message": "Disconnect
command received"}``; for ``broadcast`` it also has ``recipients`` (see above).

status
~~~~~~

Status updates are sent to every client when the connection state changes, to each
client right after it connects, and to the remaining clients when the controlling
client leaves:

.. code-block:: json

   {
     "id": "uuid",
     "type": "status",
     "data": {
       "state": "connected",
       "message": "Successfully connected to MW75 device, streaming EEG data",
       "timestamp": 1765000000.123,
       "battery_level": 85,
       "device_address": "AA:BB:CC:DD:EE:FF"
     }
   }

- ``state``: the connection state (see below).
- ``message``: a human-readable description. The wording may change; do not parse it.
- ``timestamp``: when the update was sent, in Unix seconds.
- ``battery_level``: battery percentage (0 to 100), or ``null`` if unknown.
- ``device_address``: the headset's Bluetooth address, or ``null``.

.. _server-states:

**Connection states:**

- ``idle``: no headset connection
- ``connecting``: connecting to the headset
- ``connected``: connected and streaming
- ``disconnecting``: disconnecting from the headset
- ``disconnected``: the connection ended (on request, or because the stream ended)
- ``reconnecting``: auto-reconnect is waiting before its next attempt (status
  updates only; the ``status`` reply never reports it)
- ``error``: the last operation on the headset failed; an ``error`` message gave
  the reason

eeg_data
~~~~~~~~

One message per EEG packet, sent to every client (nominally 500 per second):

.. code-block:: json

   {
     "id": "uuid",
     "type": "eeg_data",
     "data": {
       "timestamp": 1765000000.123,
       "event_id": 239,
       "counter": 42,
       "ref": 123.45,
       "drl": 67.89,
       "channels": {
         "ch1": 10.5,
         "ch2": 12.3,
         "ch3": -5.2,
         "ch4": 8.7,
         "ch5": -2.1,
         "ch6": 15.3,
         "ch7": 4.8,
         "ch8": -7.6,
         "ch9": 11.2,
         "ch10": 3.4,
         "ch11": -9.8,
         "ch12": 6.1
       },
       "feature_status": 0
     }
   }

- ``timestamp``: time the host received the packet, in Unix seconds (a float)
- ``event_id``: always ``239`` for EEG data
- ``counter``: packet counter from 0 to 255, wrapping around; a gap means dropped
  packets
- ``ref``, ``drl``: REF and DRL electrode values in µV
- ``channels``: the 12 EEG channels in µV, ``ch1`` to ``ch12``. A channel without
  skin contact reads about 200001.17 µV (see :ref:`lead-off <lead-off>`).
- ``feature_status``: the packet's feature status byte

The fields are the same as in the ``--ws`` output of ``mw75-streamer``, without its
``type`` field.

.. _server-logs:

log
~~~

Log records from the ``mw75_streamer`` package, sent to every client once a client
has sent ``connect``:

.. code-block:: json

   {
     "id": "uuid",
     "type": "log",
     "data": {
       "level": "ERROR",
       "message": "12:34:56 - mw75_streamer.device.ble_manager - ERROR - MW75 not found within 4s. ...",
       "logger": "mw75_streamer.device.ble_manager",
       "timestamp": 1765000000.123
     }
   }

- ``level``: ``DEBUG``, ``INFO``, ``WARNING`` or ``ERROR``
- ``message``: the formatted log line (time, logger, level and text)
- ``logger``: the name of the logger that produced the record
- ``timestamp``: when the record was forwarded, in Unix seconds

Records below the ``log_level`` of the last ``connect`` are not sent. The
``mw75-server`` command only produces ``WARNING`` and ``ERROR`` records unless it
was started with ``--verbose``, so ``INFO`` and ``DEBUG`` messages reach clients
only then. ``DEBUG`` includes records for the incoming data itself, which can
amount to hundreds per second.

error
~~~~~

.. code-block:: json

   {
     "id": "uuid",
     "type": "error",
     "data": {
       "code": "BLE_ACTIVATION_FAILED",
       "message": "MW75 device not found or BLE activation failed",
       "timestamp": 1765000000.123
     }
   }

Errors about a command go to the client that sent it, with the command's ``id``
when it could be read. Errors about the headset go to every client. Match on
``code``; the ``message`` wording may change.

.. list-table::
   :header-rows: 1
   :widths: 30 12 58

   * - Code
     - Sent to
     - Meaning
   * - ``INVALID_JSON``
     - Sender
     - The message is not valid JSON.
   * - ``INVALID_MESSAGE``
     - Sender
     - The message is valid JSON but not an object.
   * - ``MISSING_TYPE``
     - Sender
     - The message has no ``type``.
   * - ``UNKNOWN_COMMAND``
     - Sender
     - The ``type`` is not a known command.
   * - ``INVALID_LOG_LEVEL``
     - Sender
     - ``connect`` asked for a log level other than ``DEBUG``, ``INFO``,
       ``WARNING`` or ``ERROR``.
   * - ``ALREADY_CONNECTED``
     - Sender
     - ``connect`` while the headset is connected or connecting.
   * - ``DEVICE_CONTROL_TAKEN``
     - Sender
     - ``connect`` or ``disconnect`` while another client controls the headset.
   * - ``MESSAGE_PROCESSING_ERROR``
     - Sender
     - Unexpected error while handling the message.
   * - ``BLE_ACTIVATION_FAILED``
     - All
     - The headset was not found over Bluetooth LE, or activation failed.
   * - ``RFCOMM_CONNECTION_FAILED``
     - All
     - The Bluetooth Classic data channel could not be opened.
   * - ``CONNECTION_FAILED``
     - All
     - The connection could not be started.
   * - ``DEVICE_ERROR``
     - All
     - Unexpected error during the connection. Since 1.1.0 also sent when the
       headset closes the data channel or reading from it fails.
   * - ``DATA_STREAM_TIMEOUT``
     - All
     - No data for 8 seconds. Sent by the server's data monitor and, since 1.1.0,
       when the data channel reports that data stopped or never started after
       connecting (the message then suggests wearing the headset).
   * - ``DISCONNECT_ERROR``
     - All
     - Error while disconnecting from the headset.
   * - ``RECONNECT_FAILED``
     - All
     - An auto-reconnect attempt raised an error.
   * - ``RECONNECT_EXHAUSTED``
     - All
     - Auto-reconnect gave up after 10 attempts.
   * - ``TIMEOUT_HANDLER_ERROR``
     - All
     - Error while cleaning up after a data timeout.
   * - ``MOCK_CONNECTION_FAILED``
     - All
     - Mock mode only: the simulated headset could not start.
   * - ``MOCK_DEVICE_ERROR``
     - All
     - Mock mode only: unexpected error in the simulated headset.

When the data stream ends this way (``DATA_STREAM_TIMEOUT``, or ``DEVICE_ERROR``
for a closed channel), the server closes the connection to the headset, sends a
``disconnected`` status and, if enabled, starts auto-reconnect.

heartbeat
~~~~~~~~~

Sent to each client every 30 seconds, starting 30 seconds after it connects, whether
or not a headset is connected:

.. code-block:: json

   {
     "id": "uuid",
     "type": "heartbeat",
     "data": {
       "timestamp": 1765000000.123,
       "battery_level": 85,
       "device_address": "AA:BB:CC:DD:EE:FF"
     }
   }

``battery_level`` and ``device_address`` are as in status messages. The WebSocket
library also pings every client and closes connections that stop responding.

Features
--------

.. _server-auto-reconnect:

Auto-reconnect
~~~~~~~~~~~~~~

With ``"auto_reconnect": true`` in ``connect``, the server reconnects when
activation or the data channel fails, and when a streaming session ends without a
``disconnect`` command (for example, the headset closed the data channel or data
stopped for 8 seconds).

- Before each attempt the server sends a ``reconnecting`` status and waits 1, 2, 4,
  8 and 16 seconds, then 30 seconds for each further attempt.
- It makes at most 10 attempts. After a successful one it sends a ``connected``
  status; after the last failed one, ``RECONNECT_EXHAUSTED``, and auto-reconnect is
  switched off.
- ``disconnect``, or the last client leaving, stops it.

Data stream monitoring
~~~~~~~~~~~~~~~~~~~~~~

Once data has started arriving, the server checks every 2 seconds that it still
does. After 8 seconds without data it sends ``DATA_STREAM_TIMEOUT``,
disconnects from the headset and, if enabled, starts auto-reconnect. The data
channel itself also detects when data never starts, or stops for 8 seconds, and
when the headset closes the channel (see the error table).

Battery level
~~~~~~~~~~~~~

The battery level is read while the headset is activated over Bluetooth LE, from
the headset's reply to the battery command or its battery notification. It is not
refreshed during a session, because the Bluetooth LE link is closed while
streaming. It appears in status updates, status replies and heartbeats, and is
``null`` when unknown or when no headset is connected. In mock mode it is ``84``
while the simulated headset is connected.

Mock mode
~~~~~~~~~

``mw75-server --mock`` needs no Bluetooth and runs on any operating system.
``connect`` starts a synthetic 500 Hz stream with the device address
``00:00:00:00:00:00`` and a battery level of ``84``, and ``disconnect`` stops it.

.. _server-dashboard:

Dashboard
~~~~~~~~~

http://localhost:8080/ (or your ``--host`` and ``--port``) serves the same
dashboard as ``mw75-streamer --browser``, with Connect and Disconnect buttons. It
is a regular client of this protocol: it sends ``connect``, ``disconnect`` and
``status`` commands and follows the same control rules as any other client.

Connection lifecycle
~~~~~~~~~~~~~~~~~~~~

**Single client:**

1. The client connects and receives a welcome ``status`` message.
2. It sends ``connect`` (and gains control); the server acknowledges and connects to
   the headset.
3. ``status`` updates report ``connecting`` and ``connected``; ``eeg_data`` messages
   follow.
4. The client sends ``disconnect`` or closes its WebSocket; the server disconnects
   from the headset.

**Multiple clients:**

1. Client A connects and sends ``connect`` (gains control).
2. Client B connects while the headset is streaming; it receives the current status
   and then the same ``eeg_data`` as client A.
3. Client A disconnects: control is released, the headset stays connected, and
   client B receives a status update saying that control is available.
4. Client B can now send ``disconnect``; after that, its ``connect`` gives it
   control.
5. When the last client disconnects, the server disconnects from the headset.

.. _server-origins:

Browser origins
---------------

Browsers let any website open a WebSocket connection to ``localhost``. To keep the
pages you visit from reading your EEG data or connecting and disconnecting the
headset, the server checks the ``Origin`` header of every WebSocket connection. It
accepts:

- **Clients that send no** ``Origin`` **header.** Python's ``websockets``, native
  apps and most other non-browser clients send none.
- **Pages served by this computer:** ``localhost``, ``127.0.0.1`` or ``[::1]`` on
  any port, such as a web app in development at ``http://localhost:5173``.
- **Its own dashboard reached through an IP address or a local name,** such as
  ``http://192.168.1.5:8080/``. The page's origin must match the address used to
  reach the server, and the host must be an IP address, a name without dots, or a
  name ending in ``.local``. Names are accepted only from other computers, because
  someone on your network could point such a name at your computer; on the
  computer running the server, use ``localhost``.
- **Origins given with** ``--allow-origin``.

Everything else gets HTTP 403, and the server logs a warning that names the refused
origin (once per origin). That includes pages from other websites, pages opened from local files or
sandboxed frames (they send ``Origin: null``), and DNS names a website could point
at your computer.

To accept a web app hosted elsewhere, pass its origin exactly as the browser sends
it: scheme, host and, if not the default, port, with no path or trailing slash. The
option can be repeated:

.. code-block:: bash

   mw75-server --allow-origin https://app.example.com
   mw75-server --allow-origin https://app.example.com --allow-origin https://staging.example.com
   mw75-server --allow-origin null    # pages opened from local files
   mw75-server --allow-origin '*'     # any origin, as in 1.0.x

Some non-browser clients do send an ``Origin`` header. The Python
``websocket-client`` library sends one built from the URL, which is accepted for
``localhost``, IP addresses and local names; to connect through another DNS name,
pass ``suppress_origin=True`` to the library or allow that origin.

``mw75-streamer --browser`` and ``mw75-test-server --advanced`` apply the same
rules. ``mw75-test-server`` also has ``--allow-origin``, for a streamer that connects
to it through a DNS name; ``mw75-streamer --browser`` has none, because only its own
dashboard needs to connect.

.. _server-security:

Security
--------

- **No authentication or encryption.** Any program that can reach the port can
  connect, read the EEG stream and control the headset. The origin check above
  protects against web pages in your browser, not against other programs or
  devices.
- **Local by default.** The server listens on ``localhost``. ``--host 0.0.0.0``
  makes it reachable from your network; do that only on networks you trust.
- **Remote access:** put the server behind a reverse proxy that adds TLS and
  authentication, rather than exposing it directly.
- **Keep** ``--allow-origin`` **narrow.** ``'*'`` lets every website you visit use
  the server.

Client examples
---------------

Python
~~~~~~

.. code-block:: python

   import asyncio
   import json
   import uuid

   import websockets


   async def mw75_client() -> None:
       async with websockets.connect("ws://localhost:8080") as ws:
           await ws.send(json.dumps({
               "id": str(uuid.uuid4()),
               "type": "connect",
               "data": {"auto_reconnect": True, "log_level": "INFO"},
           }))

           async for message in ws:
               msg = json.loads(message)
               kind, data = msg["type"], msg["data"]

               if kind == "eeg_data":
                   print(f"Ch1: {data['channels']['ch1']:.1f} µV")
               elif kind == "status":
                   battery = data.get("battery_level")
                   suffix = f" (battery {battery}%)" if battery is not None else ""
                   print(f"Status: {data.get('state', data.get('device_state'))}{suffix}")
               elif kind == "error":
                   print(f"Error [{data['code']}]: {data['message']}")
               elif kind == "log":
                   print(f"[{data['level']}] {data['message']}")


   asyncio.run(mw75_client())

`examples/websocket_server_client.py
<https://github.com/arctop/mw75-streamer/blob/main/examples/websocket_server_client.py>`_
is a complete example. Try it without a headset:

.. code-block:: bash

   mw75-server --mock                          # terminal 1
   python examples/websocket_server_client.py  # terminal 2

JavaScript
~~~~~~~~~~

In a browser, the page must be served from ``localhost`` (or an origin allowed with
``--allow-origin``):

.. code-block:: javascript

   const ws = new WebSocket('ws://localhost:8080');

   ws.onopen = () => {
     ws.send(JSON.stringify({
       id: crypto.randomUUID(),
       type: 'connect',
       data: { auto_reconnect: true, log_level: 'ERROR' }
     }));
   };

   ws.onmessage = (event) => {
     const msg = JSON.parse(event.data);

     switch (msg.type) {
       case 'eeg_data':
         console.log(`Ch1: ${msg.data.channels.ch1.toFixed(1)} µV`);
         break;
       case 'status':
         console.log(`Status: ${msg.data.state ?? msg.data.device_state}`);
         break;
       case 'heartbeat': {
         const battery = msg.data.battery_level;
         console.log(battery === null ? 'Battery: unknown' : `Battery: ${battery}%`);
         break;
       }
       case 'error':
         console.error(`Error [${msg.data.code}]: ${msg.data.message}`);
         break;
     }
   };

Embedding the server
~~~~~~~~~~~~~~~~~~~~

:class:`~mw75_streamer.server.ws_server.MW75WebSocketServer` runs the same server
inside your own asyncio program:

.. code-block:: python

   import asyncio

   from mw75_streamer.server import MW75WebSocketServer

   server = MW75WebSocketServer(
       host="localhost",
       port=8080,
       use_mock=True,  # False for the headset
       allowed_origins=["https://app.example.com"],
   )
   asyncio.run(server.start())  # serves until canceled

With a headset on macOS, run it on the main thread: the server interleaves the
macOS Bluetooth run loop with the asyncio event loop.

.. _server-troubleshooting:

Troubleshooting
---------------

**Connection refused.** Make sure the server is running and listening on the port
you use (``mw75-server --port 8080``), and try ``ws://localhost:8080`` first. If
another program holds the port, start the server with another ``--port``.

**HTTP 403 when connecting.** The server refused the page's origin and logged a
warning naming it. Serve the page from ``localhost``, or restart the server with
``--allow-origin`` followed by that origin (see :ref:`server-origins`).

**DEVICE_CONTROL_TAKEN.** Another client controls the headset. Send ``status``
and check ``has_control``; wait until the controlling client disconnects.

**Status stays at connecting, or BLE_ACTIVATION_FAILED.** Make sure the headset is
paired, powered on, worn and not connected to another app over Bluetooth LE. Run
the server with ``--verbose`` for details, and see :doc:`troubleshooting`.

**No eeg_data messages.** Send ``status`` and check that ``device_state`` is
``connected``, and watch for ``error`` messages such as ``DATA_STREAM_TIMEOUT``.

**No log messages.** Logs are only forwarded after a client sends ``connect``, at
or above its ``log_level``. ``INFO`` and ``DEBUG`` records need a server started
with ``--verbose``.

API reference
-------------

See :mod:`mw75_streamer.server.ws_server` in the :doc:`api`.
