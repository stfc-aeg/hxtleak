# hxtleak
HEXTIEC leak detector, environmental protection &amp; monitoring system


## Control software

The `control` directory contains an [odin-control](https://github.com/odin-detector/odin-control)
(2.x) adapter and React web app which run on a BeagleBone Black (BBB) running the Debian 13
(trixie) IoT image. The adapter is packaged with `pyproject.toml` and versioned from git tags with
`setuptools_scm`.

### GPIO access

GPIO pins are accessed through [libgpiod](https://git.kernel.org/pub/scm/libs/libgpiod/libgpiod.git)
(v2) python bindings. On the BBB these are provided by the `python3-libgpiod` Debian package, with
the command line tools provided by the `gpiod` package. Both are installed by the ansible playbook
in `deploy/ansible`.

Pins are referred to by the traditional BeagleBone header names, e.g. `P9_23`. The BeagleBoard
kernel device tree assigns these as GPIO line names, so the GPIO chip and line offset for a header
pin can be found with `gpioinfo`:

```
gpioinfo | grep -E 'P8_1[246]|P9_2[37]'   # show the lines used by hxtleak
gpioinfo P9_23                            # look up a single line by exact name
```

Depending on the kernel version, line names are either bare (`"P9_23"`) or carry a pinmux suffix
(`"P9_23 [gpmc_a1]"`). The adapter matches on the header name, i.e. the first word of the line
name. Note that the `gpiochipN` numbering does not necessarily follow the AM335x GPIO bank order, so
lines should always be found by name rather than by chip number.

The pins used by hxtleak, with their AM335x GPIO bank and bit for cross-reference, are:

| Header pin | AM335x GPIO | Function                     |
|------------|-------------|------------------------------|
| P8_12      | GPIO1_12    | Fault detect input           |
| P8_14      | GPIO0_26    | Chiller outlet relay output  |
| P8_16      | GPIO1_14    | DAQ outlet relay output      |
| P9_23      | GPIO1_17    | RS485 driver RO control      |
| P9_27      | GPIO3_19    | RS485 driver DI control      |

Unlike Adafruit_BBIO, libgpiod does not configure the pin multiplexing. These pins must be in GPIO
mode in the device tree loaded at boot; this can be checked with `config-pin -q <pin>` (if
available) or in `/sys/kernel/debug/pinctrl/44e10800.pinmux-pinctrl-single/pinmux-pins`.

### Development

```
cd control
pip install -e ".[test]"
pytest
```

The tests use a fake libgpiod implementation (see `test/conftest.py`) so can be run on a
development machine without GPIO hardware.

### Emulation mode

With the `emulate = true` adapter option, the adapter runs without GPIO hardware or a leak detector
board, so it runs on a development machine without libgpiod. GPIO pins are emulated in memory, and
an emulated leak detector board sends packets every 500 ms through the normal packet decoding, so
the receive status, counters, fault handling and event log all behave as on the real system. The
emulated board follows the firmware logic:

- each reading exceeds its threshold at or above it, and stays exceeded until it drops more than
  1.0 below it;
- warning is set when the board temperature or humidity exceeds its threshold;
- fault is set when a leak is detected, leak continuity is lost, or either probe temperature
  exceeds its threshold. Fault also drives the emulated fault input (P8_12), so the outlets are
  turned off and disabled, as on the real system.

To run the adapter in emulation mode with the web app development server, use two terminals:

```
cd control
odin_control --config test/config/hxtleak_emulate.cfg
```

```
cd control/app
npm run dev
```

Then open http://localhost:3000. The development server forwards API requests to the adapter on
port 8888. If that port is in use, start the adapter with `--http_port <port>` and the development
server with `HXTLEAK_URL=http://localhost:<port> npm run dev`.

The emulated board is controlled through the `emulator` subtree of the adapter's parameter tree.
For example, to set the probe 1 temperature over its threshold:

```
curl -X PUT -H 'Content-Type: application/json' -d '{"probe_temp_1": 45}' \
    http://localhost:8888/api/hxtleak/emulator
```

| Parameter | Default | Effect |
|---|---|---|
| `board_temp`, `board_humidity` | 25.0, 45.0 | warning if over threshold |
| `probe_temp_1`, `probe_temp_2` | 21.0, 22.0 | fault if over threshold |
| `board_temp_threshold`, `board_humidity_threshold` | 30.0, 60.0 | warning thresholds |
| `probe_temp_1_threshold`, `probe_temp_2_threshold` | 40.0, 40.0 | fault thresholds |
| `leak_detected` | false | fault if true |
| `leak_continuity` | true | fault if false |
| `transmit` | true | if false, no packets are sent, and the receive status times out after `packet_recv_timeout` (5 s) |
| `bad_checksum` | false | if true, packets are sent with bad checksums |
| `packet_interval` | 0.5 | seconds between packets |
| `fault`, `warning`, `sensor_status` | | the resulting state (read-only) |

Set a parameter back to its default to clear the condition. `GET /api/hxtleak/emulator` shows
the current values. Readings and thresholds are sent as 32-bit floats, so values that aren't finite
or are out of range (beyond about ±3.4e38) are rejected with a 400.

If an error occurs while receiving packets, in emulation mode or on the real system, the receive
status is set to `receive error` and the error is reported once in the event log. The adapter
keeps trying to receive packets, and the status returns to `OK` when packets are received again.
