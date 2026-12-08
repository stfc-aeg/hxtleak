"""Test the GPIO class using a fake gpiod implementation.

Tim Nicholls, STFC Detector Systems Software Group
"""
import threading

import pytest

from hxtleak.gpio import Gpio, find_line
from hxtleak.util import HxtleakError


class TestFindLine():
    """Test GPIO line lookup by name."""

    def test_bare_name(self, fake_gpio):
        """Test that a line with a bare name is found."""
        assert find_line("P8_14") == ("/dev/gpiochip1", 26)

    def test_suffixed_name(self, fake_gpio):
        """Test that a line with a pinmux-suffixed name is found by the header name."""
        assert find_line("P9_23") == ("/dev/gpiochip0", 17)

    def test_full_suffixed_name(self, fake_gpio):
        """Test that a line can be found by its full suffixed name."""
        assert find_line("P9_23 [gpmc_a1]") == ("/dev/gpiochip0", 17)

    def test_missing_name(self, fake_gpio):
        """Test that looking up a missing line raises an error."""
        with pytest.raises(HxtleakError, match="GPIO line P9_99 not found"):
            find_line("P9_99")


class TestGpio():
    """Test the GPIO class."""

    def test_output_write(self, fake_gpio):
        """Test that an output pin is requested inactive and can be written."""
        gpio = Gpio("P8_14", Gpio.OUT)
        line = fake_gpio.find("P8_14")
        assert line.requested
        assert line.consumer == "hxtleak"
        assert gpio.read() == Gpio.LOW

        gpio.write(Gpio.HIGH)
        assert line.value.value == 1
        assert gpio.read() == Gpio.HIGH

        gpio.write(False)
        assert line.value.value == 0

    def test_input_read(self, fake_gpio):
        """Test that an input pin reads the line value."""
        gpio = Gpio("P8_12", Gpio.IN)
        assert gpio.read() == Gpio.LOW
        fake_gpio.trigger_edge("P8_12", 1)
        assert gpio.read() == Gpio.HIGH

    def test_unconfigured_access(self, fake_gpio):
        """Test that accessing a pin with no mode set raises an error."""
        gpio = Gpio("P8_14")
        with pytest.raises(HxtleakError, match="has not been configured"):
            gpio.read()
        with pytest.raises(HxtleakError, match="has not been configured"):
            gpio.write(1)

    def test_setup_reconfigures(self, fake_gpio):
        """Test that calling setup on a requested pin reconfigures rather than re-requesting it."""
        gpio = Gpio("P8_14", Gpio.OUT)
        gpio.setup(Gpio.IN)
        assert len(fake_gpio.requests) == 1
        assert fake_gpio.find("P8_14").settings.direction == Gpio.IN

    def test_event_detect(self, fake_gpio):
        """Test that edge events call the callback with the pin descriptor."""
        called = threading.Event()
        pins = []

        def callback(pin):
            pins.append(pin)
            called.set()

        gpio = Gpio("P8_12", Gpio.IN)
        gpio.add_event_detect(Gpio.BOTH, callback, bouncetime=10)

        settings = fake_gpio.find("P8_12").settings
        assert settings.edge_detection == Gpio.BOTH
        assert settings.debounce_period.total_seconds() == pytest.approx(0.01)

        fake_gpio.trigger_edge("P8_12", 1)
        assert called.wait(2.0)
        assert pins == ["P8_12"]
        gpio.close()

    def test_event_callback_exception(self, fake_gpio):
        """Test that an exception in the callback does not stop event handling."""
        calls = []
        second_call = threading.Event()

        def callback(pin):
            calls.append(pin)
            if len(calls) == 1:
                raise RuntimeError("callback failure")
            second_call.set()

        gpio = Gpio("P8_12", Gpio.IN)
        gpio.add_event_detect(Gpio.BOTH, callback)
        fake_gpio.trigger_edge("P8_12", 1)
        fake_gpio.trigger_edge("P8_12", 0)
        assert second_call.wait(2.0)
        gpio.close()

    def test_event_detect_twice(self, fake_gpio):
        """Test that enabling event detection twice raises an error."""
        gpio = Gpio("P8_12", Gpio.IN)
        gpio.add_event_detect(Gpio.BOTH, lambda pin: None)
        with pytest.raises(HxtleakError, match="already enabled"):
            gpio.add_event_detect(Gpio.BOTH, lambda pin: None)
        gpio.close()

    def test_close(self, fake_gpio):
        """Test that closing a pin stops event detection and releases the line."""
        gpio = Gpio("P8_12", Gpio.IN)
        gpio.add_event_detect(Gpio.BOTH, lambda pin: None)
        thread = gpio._event_thread
        gpio.close()

        assert not thread.is_alive()
        assert not fake_gpio.find("P8_12").requested
        assert fake_gpio.requests[0].released

        # Closing again should be harmless
        gpio.close()
