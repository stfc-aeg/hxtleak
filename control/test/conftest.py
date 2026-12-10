"""Shared test configuration for hxtleak tests.

This module installs a fake implementation of the libgpiod (v2) python bindings into sys.modules
before any hxtleak modules are imported. This allows the tests to run on hosts without GPIO
hardware or libgpiod installed, and prevents the tests from touching real GPIO lines when run on
the target hardware.

Tim Nicholls, STFC Detector Systems Software Group
"""
import asyncio
import enum
import sys
import threading
import types
from datetime import timedelta

import pytest


class Direction(enum.Enum):
    """Fake gpiod line direction enumeration."""

    AS_IS = 1
    INPUT = 2
    OUTPUT = 3


class Value(enum.Enum):
    """Fake gpiod line value enumeration."""

    INACTIVE = 0
    ACTIVE = 1


class Edge(enum.Enum):
    """Fake gpiod line edge enumeration."""

    NONE = 1
    RISING = 2
    FALLING = 3
    BOTH = 4


class LineSettings():
    """Fake gpiod line settings class."""

    def __init__(self, direction=Direction.AS_IS, edge_detection=Edge.NONE,
                 output_value=Value.INACTIVE, debounce_period=timedelta()):
        """Initialise the line settings."""
        self.direction = direction
        self.edge_detection = edge_detection
        self.output_value = output_value
        self.debounce_period = debounce_period


class FakeLine():
    """Fake GPIO line state, shared between chips and requests."""

    def __init__(self, name):
        """Initialise the line state."""
        self.name = name
        self.value = Value.INACTIVE
        self.settings = None
        self.requested = False
        self.consumer = None


class FakeChipInfo():
    """Fake gpiod chip info."""

    def __init__(self, num_lines):
        """Initialise the chip info."""
        self.num_lines = num_lines


class FakeLineInfo():
    """Fake gpiod line info."""

    def __init__(self, name):
        """Initialise the line info."""
        self.name = name


class FakeGpioSystem():
    """Fake GPIO system, modelling a set of GPIO chips with named lines."""

    def __init__(self, chips):
        """Initialise the fake system.

        :param chips: dict mapping chip path to a list of line names (None for unnamed lines)
        """
        self.chips = {
            path: [FakeLine(name) for name in names] for (path, names) in chips.items()
        }
        self.requests = []

    def line(self, chip_path, offset):
        """Return the fake line at the specified chip path and offset."""
        return self.chips[chip_path][offset]

    def find(self, name):
        """Return the fake line whose name (or first token of name) matches."""
        for lines in self.chips.values():
            for line in lines:
                if line.name and (line.name == name or line.name.split()[0] == name):
                    return line
        raise KeyError(name)

    def trigger_edge(self, name, value):
        """Set the value of an input line and generate an edge event on any request for it."""
        line = self.find(name)
        line.value = Value.ACTIVE if value else Value.INACTIVE
        for request in self.requests:
            if line in request.lines.values():
                request.queue_event()


class FakeLineRequest():
    """Fake gpiod line request."""

    def __init__(self, system, chip_path, consumer, config):
        """Initialise the line request."""
        self.system = system
        self.chip_path = chip_path
        self.consumer = consumer
        self.lines = {}
        self.released = False
        self._events = []
        self._event_cond = threading.Condition()
        self.reconfigure_lines(config)
        for line in self.lines.values():
            if line.requested:
                raise OSError("Device or resource busy")
            line.requested = True
            line.consumer = consumer

    def reconfigure_lines(self, config):
        """Reconfigure the requested lines."""
        for (offset, settings) in config.items():
            line = self.system.line(self.chip_path, offset)
            line.settings = settings
            if settings.direction == Direction.OUTPUT:
                line.value = settings.output_value
            self.lines[offset] = line

    def get_value(self, offset):
        """Get the value of a line."""
        return self.lines[offset].value

    def set_value(self, offset, value):
        """Set the value of a line."""
        self.lines[offset].value = value

    def queue_event(self):
        """Queue an edge event on the request."""
        with self._event_cond:
            self._events.append(object())
            self._event_cond.notify_all()

    def wait_edge_events(self, timeout=None):
        """Wait for edge events to be available."""
        if isinstance(timeout, timedelta):
            timeout = timeout.total_seconds()
        with self._event_cond:
            return self._event_cond.wait_for(lambda: len(self._events) > 0, timeout)

    def read_edge_events(self):
        """Read and clear pending edge events."""
        with self._event_cond:
            events, self._events = self._events, []
        return events

    def release(self):
        """Release the requested lines."""
        for line in self.lines.values():
            line.requested = False
            line.consumer = None
        self.released = True


class FakeChip():
    """Fake gpiod chip."""

    def __init__(self, system, path):
        """Initialise the fake chip."""
        self.lines = system.chips[path]

    def __enter__(self):
        """Enter the chip context."""
        return self

    def __exit__(self, *args):
        """Exit the chip context."""
        return False

    def get_info(self):
        """Return the chip info."""
        return FakeChipInfo(len(self.lines))

    def get_line_info(self, offset):
        """Return the info for a line."""
        return FakeLineInfo(self.lines[offset].name or "")


# Default fake GPIO layout. Line names are a mix of bare and pinmux-suffixed names, as seen on
# different BeagleBone kernels, and chips are deliberately not in bank order.
DEFAULT_CHIPS = {
    "/dev/gpiochip0": [None] * 12 + ["P8_12"] + [None, "P8_16 [gpmc_ad14]"] + [None] * 2 +
                      ["P9_23 [gpmc_a1]"],
    "/dev/gpiochip1": [None] * 26 + ["P8_14"],
    "/dev/gpiochip3": [None] * 19 + ["P9_27"],
}


def _make_gpiod_module(system):
    """Build a fake gpiod module bound to the specified fake GPIO system."""
    gpiod = types.ModuleType("gpiod")
    line = types.ModuleType("gpiod.line")
    line.Direction = Direction
    line.Value = Value
    line.Edge = Edge

    gpiod.line = line
    gpiod.LineSettings = LineSettings
    gpiod.is_gpiochip_device = lambda path: path in system.chips
    gpiod.Chip = lambda path: FakeChip(system, path)

    def request_lines(path, consumer=None, config=None):
        request = FakeLineRequest(system, path, consumer, config or {})
        system.requests.append(request)
        return request

    gpiod.request_lines = request_lines
    return gpiod, line


_system = FakeGpioSystem(DEFAULT_CHIPS)
_gpiod, _gpiod_line = _make_gpiod_module(_system)
sys.modules["gpiod"] = _gpiod
sys.modules["gpiod.line"] = _gpiod_line


@pytest.fixture(scope="session", autouse=True)
def event_loop_for_executor_tasks():
    """Provide a current asyncio event loop for controller tasks using tornado run_on_executor.

    The controller launches its packet receive task with the tornado run_on_executor decorator,
    which wraps the executor future in an asyncio future and so requires a current event loop.
    Since Python 3.14, asyncio.get_event_loop() raises a RuntimeError if no loop is set, rather
    than creating one. When running under odin-control, tornado sets the loop.

    The loop is session-scoped since receive tasks may complete, and post their result to the
    loop, after the test that started them has finished. The loop never needs to run.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    asyncio.set_event_loop(None)
    loop.close()


@pytest.fixture
def fake_gpio(monkeypatch):
    """Provide a fresh fake GPIO system for a test.

    The fixture resets the fake GPIO system state and the hxtleak.gpio line map cache, and patches
    the glob used for chip discovery to return the fake chip paths.
    """
    import hxtleak.gpio

    system = FakeGpioSystem(DEFAULT_CHIPS)
    gpiod, _ = _make_gpiod_module(system)
    for attr in ("is_gpiochip_device", "Chip", "request_lines"):
        monkeypatch.setattr(_gpiod, attr, getattr(gpiod, attr))
    monkeypatch.setattr(hxtleak.gpio.glob, "glob", lambda _: list(system.chips.keys()))
    monkeypatch.setattr(hxtleak.gpio, "_line_map", None)
    return system
