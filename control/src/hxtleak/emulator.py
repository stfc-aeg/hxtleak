"""Emulation of the Hxtleak hardware.

This module implements emulations of the hardware used by the Hxtleak adapter, allowing the adapter
to run on a system without GPIO hardware or a leak detector board connected, e.g. for development
and end-to-end testing of the web app:

- EmulatedGpio has the same interface as the Gpio class, but stores pin values in memory. Input
  pin levels can be set, triggering event callbacks as a real GPIO line would.
- HxtleakEmulator emulates the leak detector frontend board. It generates data packets from a set
  of sensor readings and thresholds, which can be modified through a parameter tree, and stands in
  for the serial port the packets are received on. The warning, fault and sensor status values in
  the packets follow the logic of the board firmware, and the fault state drives the controller
  fault detect input pin, as the board does.

Tim Nicholls, STFC Detector Systems Software Group
"""
import logging
import math
import struct
import threading
import time

from .packet_decoder import HxtleakSensorStatus, encode_packet
from .util import HxtleakError


class EmulatedGpio():
    """
    Emulated GPIO pin class.

    This class has the same interface as the Gpio class, but needs no GPIO hardware. Output values
    are stored in memory, and input levels can be set with set_input(), which calls any event
    callback registered for a matching edge transition.
    """

    # Expose GPIO constants for use, matching the Gpio class interface
    IN = "in"
    OUT = "out"
    HIGH = 1
    LOW = 0
    FALLING = "falling"
    RISING = "rising"
    BOTH = "both"

    def __init__(self, pin, mode=None):
        """
        Initialise the emulated GPIO pin instance.

        :param pin: GPIO pin descriptor, i.e. GPIO line name
        :param mode: GPIO I/O mode (one of IN or OUT), not set if None
        """
        self.pin = pin
        self.mode = None
        self.value = self.LOW

        self._edge = None
        self._callback = None
        self._lock = threading.Lock()

        if mode is not None:
            self.setup(mode)

    def setup(self, mode):
        """
        Set the mode of the GPIO pin.

        :param mode: GPIO I/O mode (one of IN or OUT)
        """
        self.mode = mode

    def read(self):
        """
        Read the state of the GPIO pin.

        :return the current state of the GPIO pin (1/HIGH, 0/LOW)
        """
        self._check_configured()
        return self.value

    def write(self, value):
        """
        Write the state of the GPIO pin.

        :param value: desired output state of the GPIO pin (1/HIGH, 0/LOW)
        """
        self._check_configured()
        self.value = self.HIGH if value else self.LOW

    def add_event_detect(self, edge, callback=None, bouncetime=0):
        """
        Add an event detect callback to the pin.

        This method configures the pin as an input with edge detection. The callback is called
        when set_input() causes the requested edge transition.

        :param edge: which edge to trigger the callback (RISING, FALLING or BOTH)
        :param callback: function to be called when edge transition is detected. The callback is
                         passed an argument which is the pin descriptor
        :param bouncetime: debounce detect holdoff time in milliseconds (ignored)
        """
        if self._edge is not None:
            raise HxtleakError(f"Event detection already enabled on GPIO line {self.pin}")

        self.mode = self.IN
        self._edge = edge
        self._callback = callback

    def set_input(self, value):
        """
        Set the input level of the GPIO pin.

        This method sets the level of the pin, as an external device driving it would. If the
        level changes in a way which matches the edge requested by add_event_detect(), the event
        callback is called on a separate thread, as for a real GPIO line.

        :param value: input level of the GPIO pin (1/HIGH, 0/LOW)
        """
        value = self.HIGH if value else self.LOW

        with self._lock:
            changed = value != self.value
            self.value = value
            edge = self._edge
            callback = self._callback

        if not changed or callback is None:
            return

        if edge in (self.BOTH, self.RISING if value else self.FALLING):
            threading.Thread(
                target=self._call_callback, args=(callback,),
                name=f"emulated-gpio-{self.pin}-event", daemon=True
            ).start()

    def _call_callback(self, callback):
        """Call an event callback, logging any exception it raises."""
        try:
            callback(self.pin)
        except Exception:
            logging.exception("Error in emulated GPIO %s event callback", self.pin)

    def _check_configured(self):
        """Raise an error if the GPIO pin has not been configured."""
        if self.mode is None:
            raise HxtleakError(f"GPIO line {self.pin} has not been configured")

    def close(self):
        """Close the GPIO pin, removing any event detection."""
        with self._lock:
            self._edge = None
            self._callback = None


class HxtleakEmulator():
    """
    Emulated leak detector frontend board.

    This class generates data packets in the format sent by the leak detector firmware, from
    sensor readings and thresholds which can be modified through a parameter tree. It implements
    the read() method of a serial port, so that it can stand in for the serial port in the
    controller packet receive task.
    """

    # Sensor names, in the order they appear in the packet
    SENSORS = ('board_temp', 'board_humidity', 'probe_temp_1', 'probe_temp_2')

    # Default thresholds and readings, which give a healthy system
    DEFAULT_THRESHOLDS = (30.0, 60.0, 40.0, 40.0)
    DEFAULT_READINGS = (25.0, 45.0, 21.0, 22.0)

    # Threshold hysteresis, as used by the board firmware
    HYSTERESIS = 1.0

    # Default interval between packets in seconds, as sent by the board firmware
    DEFAULT_PACKET_INTERVAL = 0.5

    # Maximum time read() waits for a packet, matching the controller serial port timeout
    READ_TIMEOUT = 0.5

    # Sensor status bits set when each sensor exceeds its threshold
    THRESHOLD_STATUS = {
        'board_temp': HxtleakSensorStatus.STATUS_BOARD_TEMPERATURE_WARNING,
        'board_humidity': HxtleakSensorStatus.STATUS_BOARD_HUMIDITY_WARNING,
        'probe_temp_1': HxtleakSensorStatus.STATUS_PROBE_1_TEMPERATURE_FAULT,
        'probe_temp_2': HxtleakSensorStatus.STATUS_PROBE_2_TEMPERATURE_FAULT,
    }

    def __init__(self, fault_pin=None, packet_interval=DEFAULT_PACKET_INTERVAL):
        """
        Initialise the emulator.

        :param fault_pin: EmulatedGpio input pin driven by the fault state, as the board drives the
                          controller fault detect input (optional)
        :param packet_interval: interval between packets in seconds
        """
        self.fault_pin = fault_pin

        self._lock = threading.Lock()
        self._closed = threading.Event()

        self.thresholds = dict(zip(self.SENSORS, self.DEFAULT_THRESHOLDS))
        self.readings = dict(zip(self.SENSORS, self.DEFAULT_READINGS))
        self.leak_detected = False
        self.leak_continuity = True
        self.transmit = True
        self.bad_checksum = False
        self.packet_interval = float(packet_interval)

        self._exceeded = dict.fromkeys(self.SENSORS, False)
        self.sensor_status = 0
        self.warning = False
        self.fault = False

        self._next_packet = time.monotonic()

        with self._lock:
            self._update()

    def _update(self):
        """Update the emulated board state.

        This method compares the sensor readings with their thresholds and evaluates the sensor
        status, warning and fault values, following the board firmware logic. A sensor exceeds its
        threshold when its reading is at or above it, and remains exceeded until the reading falls
        below the threshold less the hysteresis. The fault pin, if any, is driven by the fault
        value. Must be called with the lock held.
        """
        for sensor in self.SENSORS:
            threshold = self.thresholds[sensor]
            if self._exceeded[sensor]:
                threshold -= self.HYSTERESIS
            self._exceeded[sensor] = self.readings[sensor] >= threshold

        self.sensor_status = 0
        for sensor, status_bit in self.THRESHOLD_STATUS.items():
            if self._exceeded[sensor]:
                self.sensor_status |= status_bit

        self.warning = self._exceeded['board_temp'] or self._exceeded['board_humidity']
        self.fault = (
            self.leak_detected or not self.leak_continuity
            or self._exceeded['probe_temp_1'] or self._exceeded['probe_temp_2']
        )

        if self.fault_pin is not None:
            self.fault_pin.set_input(self.fault)

    def _set(self, param, value):
        """Set an emulator parameter and update the board state.

        :param param: parameter name, as in the emulator parameter tree
        :param value: value to set
        """
        if param in self.readings or param.endswith('_threshold'):
            value = self._check_float(param, value)

        with self._lock:
            if param in self.readings:
                self.readings[param] = value
            elif param.endswith('_threshold'):
                self.thresholds[param.removesuffix('_threshold')] = value
            elif param == 'packet_interval':
                if value <= 0:
                    raise HxtleakError("Emulator packet interval must be greater than zero")
                self.packet_interval = float(value)
            else:
                setattr(self, param, bool(value))
            self._update()

        logging.info("Emulator %s set to %s", param, value)

    @staticmethod
    def _check_float(param, value):
        """Check that a reading or threshold value can be sent in a packet.

        Readings and thresholds are sent as 32-bit floats, so must be finite and within range.
        Rejecting other values here stops them from causing errors when packets are encoded.

        :param param: parameter name, for the error message
        :param value: value to check
        :return: value as a float
        """
        value = float(value)
        try:
            struct.pack('<f', value)
        except OverflowError:
            value = math.inf
        if not math.isfinite(value):
            raise HxtleakError(f"Emulator {param} must be a finite 32-bit float value")
        return value

    def packet(self):
        """Return a data packet encoding the current board state.

        :return packet as bytes
        """
        with self._lock:
            return encode_packet(
                [self.thresholds[sensor] for sensor in self.SENSORS],
                [self.readings[sensor] for sensor in self.SENSORS],
                (self.leak_detected, self.leak_continuity, self.fault, self.warning),
                sensor_status=self.sensor_status, bad_checksum=self.bad_checksum
            )

    def read(self, size=None):
        """Read a data packet, as from the serial port.

        This method waits until the next packet is due, up to the read timeout, and returns it. If
        packet transmission is disabled, or no packet is due before the timeout, an empty bytes
        object is returned, as for a serial port read timeout.

        :param size: maximum number of bytes to read (ignored, a single packet is returned)
        :return packet as bytes, or empty bytes if no packet was sent
        """
        deadline = time.monotonic() + self.READ_TIMEOUT

        while not self._closed.is_set():
            now = time.monotonic()
            with self._lock:
                transmit = self.transmit
                next_packet = self._next_packet
                if transmit and now >= next_packet:
                    self._next_packet = now + self.packet_interval
            if transmit and now >= next_packet:
                return self.packet()

            if now >= deadline:
                break
            wake = min(next_packet, deadline) if transmit else deadline
            self._closed.wait(wake - now)

        return b''

    def close(self):
        """Close the emulator, causing any read in progress to return."""
        self._closed.set()

    def tree(self):
        """
        Return a dict-like tree of emulator parameters.

        This method returns a tree of emulator parameters and their accessors, intended to be
        incorporated into a ParameterTree instance by the controller. Sensor readings, thresholds,
        leak flags, packet transmission, checksum corruption and the packet interval can be set.
        The resulting fault, warning and sensor status values are read-only.

        :return dict-like tree of emulator parameter accessors
        """
        tree = {}
        for sensor in self.SENSORS:
            tree[sensor] = (lambda sensor=sensor: self.readings[sensor], None)
        for sensor in self.SENSORS:
            tree[f"{sensor}_threshold"] = (lambda sensor=sensor: self.thresholds[sensor], None)
        for name in ('leak_detected', 'leak_continuity', 'transmit', 'bad_checksum',
                     'packet_interval'):
            tree[name] = (lambda name=name: getattr(self, name), None)

        # Make all of the above parameters writeable through the common setter
        for param, (getter, _) in tree.items():
            tree[param] = (getter, lambda value, param=param: self._set(param, value))

        tree['fault'] = (lambda: self.fault, None)
        tree['warning'] = (lambda: self.warning, None)
        tree['sensor_status'] = (lambda: int(self.sensor_status), None)

        return tree
