Installation
============

Requirements
------------

- **Python** 3.11 or newer
- **To stream from the headset**: macOS or Windows 11, with MW75 Neuro headphones
  paired in the system Bluetooth settings
- **Linux**: mock mode (``--mock``) only for now; there is no Linux RFCOMM
  implementation yet (`contributions welcome
  <https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md>`_)

Install from PyPI
-----------------

.. code-block:: bash

   pip install mw75-streamer          # library and command-line tools
   uv tool install mw75-streamer      # or: just the command-line tools
   uv add mw75-streamer               # or: add it to a uv project

To try it without installing anything, let `uv <https://docs.astral.sh/uv/>`_ run it:

.. code-block:: bash

   uvx mw75-streamer --mock --browser

The package installs three commands. Each also runs as a Python module, and
each accepts ``--help`` and ``--version``.

======================  =====================================  ==============================================
Command                 Module form                            Purpose
======================  =====================================  ==============================================
``mw75-streamer``       ``python -m mw75_streamer``            Stream to CSV, WebSocket, LSL, stdout or the
                                                               browser dashboard (:doc:`quickstart`)
``mw75-server``         ``python -m mw75_streamer.server``     Remote-control WebSocket server (:doc:`server`)
``mw75-test-server``    ``python -m mw75_streamer.testing``    WebSocket sink for testing ``--ws`` output
======================  =====================================  ==============================================

Lab Streaming Layer (optional)
------------------------------

.. code-block:: bash

   pip install "mw75-streamer[lsl]"
   uv tool install "mw75-streamer[lsl]"    # command-line tools with LSL

The ``lsl`` extra installs ``pylsl`` 1.16 or newer, which bundles the LSL library,
so no separate library install or environment variable is needed. The ``all``
extra currently installs the same thing.

``websockets`` and ``websocket-client`` are regular dependencies, so ``--browser``,
``--ws`` and both servers work after a plain install. The ``websocket``, ``testing``
and ``server`` extras from 1.0.x are still accepted, so existing install commands
keep working, but they add nothing.

From source
-----------

.. code-block:: bash

   git clone https://github.com/arctop/mw75-streamer.git
   cd mw75-streamer
   uv sync                                 # creates .venv with the package and dev tools
   uv run mw75-streamer --mock --browser

``uv sync --extra lsl`` adds LSL support. ``make check`` runs the same lint, type
checks and tests as CI, and ``make docs`` builds this documentation into
``docs/api/``. See `CONTRIBUTING.md
<https://github.com/arctop/mw75-streamer/blob/main/CONTRIBUTING.md>`_ for the full
workflow.

.. _headset-setup:

Headset setup
-------------

1. **Pair the headphones** in the system Bluetooth settings: System Settings >
   Bluetooth on macOS, Settings > Bluetooth & devices on Windows 11.
2. **macOS**: allow Bluetooth access for your terminal app when macOS asks (System
   Settings > Privacy & Security > Bluetooth).
3. **Wear the headset** before you start streaming. The electrodes need skin contact
   for a usable signal, and on Windows the firmware tested so far only starts
   streaming while the headset is on your head.
4. **Free the BLE link**: the streamer activates the headset over Bluetooth LE, so
   it must not be connected to another app over BLE (such as a phone app).

Check the installation
----------------------

.. code-block:: bash

   mw75-streamer --version
   mw75-streamer --mock              # prints CSV rows to stdout; press Ctrl+C to stop
   mw75-streamer --mock --browser    # opens the dashboard with synthetic data

Next, see the :doc:`quickstart`. If something goes wrong, the
:doc:`troubleshooting` guide lists the common problems and the messages they produce.
