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
