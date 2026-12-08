"""Simple GPIO pin class.

This module implements a simple wrapper around the libgpiod (v2) python bindings, providing a
class-based interface to use GPIO pins. Pins are identified by their GPIO line name as exposed by
the kernel device tree, e.g. the traditional BeagleBone header names such as P9_23. On some kernels
the line names include a pinmux suffix (e.g. "P9_23 [gpmc_a1]"), so lines are matched on the first
whitespace-separated token of the name. Use the gpioinfo tool to list available line names.

Tim Nicholls, STFC Detector Systems Software Group
"""
import glob
import logging
import threading
from datetime import timedelta

import gpiod
from gpiod.line import Direction, Edge, Value

from .util import HxtleakError

CONSUMER = "hxtleak"

_line_map = None
_line_map_lock = threading.Lock()


def _build_line_map():
    """Build a map of GPIO line names to (chip path, line offset) for all GPIO chips.

    :return dict mapping line name to (chip path, offset) tuples
    """
    line_map = {}
    for chip_path in sorted(glob.glob("/dev/gpiochip*")):
        if not gpiod.is_gpiochip_device(chip_path):
            continue
        with gpiod.Chip(chip_path) as chip:
            for offset in range(chip.get_info().num_lines):
                name = chip.get_line_info(offset).name
                if not name:
                    continue
                for key in {name, name.split()[0]}:
                    line_map.setdefault(key, (chip_path, offset))
    return line_map


def find_line(name):
    """Find the GPIO chip and line offset for a named GPIO line.

    :param name: GPIO line name, e.g. P9_23
    :return tuple of (chip path, line offset)
    """
    global _line_map
    with _line_map_lock:
        if _line_map is None:
            _line_map = _build_line_map()
        line_map = _line_map

    try:
        return line_map[name]
    except KeyError:
        raise HxtleakError(f"GPIO line {name} not found on any GPIO chip") from None


class Gpio():
    """
    GPIO pin class.

    The class implements a simple wrapper around the libgpiod library, allowing GPIO objects
    to be instantiated and used.
    """

    # Expose GPIO constants for use
    IN = Direction.INPUT
    OUT = Direction.OUTPUT
    HIGH = 1
    LOW = 0
    FALLING = Edge.FALLING
    RISING = Edge.RISING
    BOTH = Edge.BOTH

    def __init__(self, pin, mode=None):
        """
        Initialise the GPIO pin instance.

        This method initialises the GPIO pin instance, optionally setting the input/output mode as
        desired.

        :param pin: GPIO pin descriptor, i.e. GPIO line name
        :param mode: GPIO I/O mode (one of IN or OUT), not set if None
        """
        self.pin = pin
        self.chip_path, self.offset = find_line(pin)

        self._request = None
        self._event_thread = None
        self._event_stop = threading.Event()

        if mode is not None:
            self.setup(mode)

    def _configure(self, settings):
        """Request or reconfigure the GPIO line with the specified settings.

        :param settings: gpiod LineSettings instance
        """
        config = {self.offset: settings}
        if self._request is None:
            self._request = gpiod.request_lines(
                self.chip_path, consumer=CONSUMER, config=config
            )
        else:
            self._request.reconfigure_lines(config)

    def _check_request(self):
        """Raise an error if the GPIO line has not been configured."""
        if self._request is None:
            raise HxtleakError(f"GPIO line {self.pin} has not been configured")

    def setup(self, mode):
        """
        Set the mode of the GPIO pin.

        :param mode: GPIO I/O mode (one of IN or OUT)
        """
        if mode == self.OUT:
            settings = gpiod.LineSettings(direction=mode, output_value=Value.INACTIVE)
        else:
            settings = gpiod.LineSettings(direction=mode)
        self._configure(settings)

    def read(self):
        """
        Read the state of the GPIO pin.

        This method returns the current state of a pin. If in output mode, the value returned is
        the currently driven output state.

        :return the current state of the GPIO pin (1/HIGH, 0/LOW)
        """
        self._check_request()
        return self.HIGH if self._request.get_value(self.offset) == Value.ACTIVE else self.LOW

    def write(self, value):
        """
        Write the state of the GPIO pin.

        This method sets the current state of a pin when set to output mode.

        :param value: desired output state of the GPIO pin (1/HIGH, 0/LOW)
        """
        self._check_request()
        self._request.set_value(self.offset, Value.ACTIVE if value else Value.INACTIVE)

    def add_event_detect(self, edge, callback=None, bouncetime=0):
        """
        Add an event detect callback to the pin.

        This method configures the pin as an input with edge detection and starts a background
        thread which calls the callback when the requested edge transition is detected.

        :param edge: which edge to trigger the callback (RISING, FALLING or BOTH)
        :param callback: function to be called when edge transition is detected. The callback is
                         passed an argument which is the pin descriptor
        :param bouncetime: debounce detect holdoff time in milliseconds
        """
        if self._event_thread is not None:
            raise HxtleakError(f"Event detection already enabled on GPIO line {self.pin}")

        settings = gpiod.LineSettings(
            direction=Direction.INPUT,
            edge_detection=edge,
            debounce_period=timedelta(milliseconds=bouncetime),
        )
        self._configure(settings)

        self._event_stop.clear()
        self._event_thread = threading.Thread(
            target=self._event_loop, args=(callback,),
            name=f"gpio-{self.pin}-events", daemon=True
        )
        self._event_thread.start()

    def _event_loop(self, callback):
        """Wait for edge events on the pin and call the callback for each event.

        :param callback: function to call with the pin descriptor on each event
        """
        while not self._event_stop.is_set():
            if self._request.wait_edge_events(timedelta(seconds=1)):
                for _ in self._request.read_edge_events():
                    if callback is None:
                        continue
                    try:
                        callback(self.pin)
                    except Exception:
                        logging.exception("Error in GPIO %s event callback", self.pin)

    def close(self):
        """
        Close the GPIO pin.

        This method stops any event detection thread and releases the GPIO line.
        """
        if self._event_thread is not None:
            self._event_stop.set()
            self._event_thread.join()
            self._event_thread = None

        if self._request is not None:
            self._request.release()
            self._request = None
