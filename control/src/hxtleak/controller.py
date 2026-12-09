"""Controller for the Hxtleak adapter.

The controller handles the main background task which receives raw data packets
through a serial port and handles them, and the parameter tree which displays
information from the data packet after it has been decoded.

James Foster, STFC Detector Systems Software Group
"""
import logging
import time
from concurrent import futures
from datetime import datetime
from enum import Enum
from threading import Lock

import serial
from odin_control.adapters.base_controller import BaseController
from odin_control.adapters.parameter_tree import ParameterTree, ParameterTreeError
from tornado.concurrent import run_on_executor

from hxtleak.emulator import EmulatedGpio, HxtleakEmulator
from hxtleak.event_logger import HxtleakEventLogger
from hxtleak.outlet_relay import OutletRelay
from hxtleak.packet_decoder import HxtleakPacketDecoder
from hxtleak.util import HxtleakError


class PacketReceiveState(Enum):
    """Enumeration of controller packet receive state."""

    UNKNOWN = "unknown"
    OK = "OK"
    TIMEOUT = "timed out"
    SERIAL_ERROR = "serial port error"
    INVALID_CHECKSUM = "checksum error"
    INVALID_SIZE = "invalid packet size"
    RECEIVE_ERROR = "receive error"

    def __str__(self):
        """Return string representation of state enumeration."""
        return str(self.value)


def _parse_bool(value):
    """Parse a boolean adapter option value.

    Adapter options from a configuration file are strings, so accept the usual string forms of
    boolean values as well as booleans themselves.

    :param value: option value to parse
    :return: boolean value of the option
    """
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ('true', 'yes', 'on', '1'):
        return True
    if text in ('false', 'no', 'off', '0'):
        return False
    raise ValueError(f"invalid boolean value '{value}'")


class HxtleakController(BaseController):
    """Main class for the controller object."""

    # Thread executor used for background tasks
    executor = futures.ThreadPoolExecutor(max_workers=1)

    # Default values for controller options
    DEFAULT_PORT_NAME = '/dev/ttyACM0'
    DEFAULT_PACKET_RECV_TIMEOUT = 5.0

    def __init__(self, options):
        """Initialise the controller object.

        This constructor initialises the controller object from the adapter options, building a
        parameter tree and launching the packet receive task if the serial port can be opened.

        The following options are supported:
        - port_name: serial port the leak detector is connected to (default /dev/ttyACM0)
        - packet_recv_timeout: time in seconds without a packet before the receive status is set
          to timed out (default 5.0)
        - emulate: emulate the GPIO pins and leak detector board instead of using the hardware,
          for development and testing (default false). The emulated board state can be set
          through the emulator parameter tree, and port_name is ignored.

        :param options: dictionary of adapter options
        """
        try:
            self.port_name = str(options.get('port_name', self.DEFAULT_PORT_NAME))
            self.packet_recv_timeout = float(
                options.get('packet_recv_timeout', self.DEFAULT_PACKET_RECV_TIMEOUT)
            )
            self.emulate = _parse_bool(options.get('emulate', False))
        except ValueError as error:
            raise HxtleakError(f"Invalid hxtleak adapter option: {error}") from error

        self.receive_task_enable = True

        # Create a lock for checking and reporting system state across threads and previous
        # fault/warning conditions
        self.state_lock = Lock()
        self.last_fault_state = False
        self.last_warning_state = False
        self.last_fault_triggers = None
        self.last_warning_triggers = None

        # Create a logger for system events that can be retrieved by client requests
        self.logger = HxtleakEventLogger(logging.getLogger())
        self.logger.info("System starting up")
        if self.emulate:
            self.logger.warning("Running in emulation mode")

        # Initialise the values of the parameter tree and packet information
        self.status = PacketReceiveState.UNKNOWN
        self.time_received = datetime.now()

        self.warning_state = False

        self.packet_data = None
        self.good_packet_counter = 0
        self.bad_packet_counter = 0

        # Initialise the packet decoder class
        self.decoder = HxtleakPacketDecoder()

        # Initialise the GPIO pins, outlet relays and packet source
        self._init_hardware()

        # Store all information in a parameter tree, including the emulator parameters in
        # emulation mode
        tree = {
            'system' : {
                'status' : (lambda: str(self.status), None),
                'packet_info' : (lambda: self.packet_data, None),
                'time_received' : (self._get_time_received, None),
                'good_packets' : (lambda: self.good_packet_counter, None),
                'bad_packets' : (lambda: self.bad_packet_counter, None),
                'outlets' : {
                    'chiller': self.chiller_outlet.tree(),
                    'daq': self.daq_outlet.tree(),
                },
                'fault' : (lambda: bool(self.fault_state), None),
                'warning': (lambda: bool(self.warning_state), None),
            },
            'event_log': {
                'events': (self.logger.events, None),
            },
        }
        if self.emulator:
            tree['emulator'] = self.emulator.tree()
        self.param_tree = ParameterTree(tree)

        # Launch the packet receive task in the background
        if self.receive_task_enable:
            self.logger.info("Launching packet receive task")
            self.receive_packets()

    def _init_hardware(self):
        """Initialise the GPIO pins, outlet relays and packet source.

        This method initialises the GPIO pins and outlet relays used by the controller, and the
        source of leak detector packets. In emulation mode, emulated GPIO pins are used and packets
        are received from an emulated leak detector board, which drives the fault detect pin.
        Otherwise, the GPIO hardware and serial port are used.
        """
        # Use emulated GPIO pins in emulation mode. Only import the GPIO module otherwise, since
        # it requires the libgpiod bindings, which are only available on Linux.
        if self.emulate:
            gpio_cls = EmulatedGpio
        else:
            from hxtleak.gpio import Gpio
            gpio_cls = Gpio

        # Define the fault detect GPIO pin, add an event callback and initialise the fault state
        # value
        self.fault_detect = gpio_cls("P8_12", gpio_cls.IN)
        self.fault_detect.add_event_detect(gpio_cls.BOTH, self.fault_event_detected)
        self.fault_state = bool(self.fault_detect.read())

        # Define the RS485 driver RO and DI GPIO pins and set both low to enable RX, disable TX
        self.rs485_ro = gpio_cls("P9_23", gpio_cls.OUT)
        self.rs485_di = gpio_cls("P9_27", gpio_cls.OUT)
        self.rs485_ro.write(gpio_cls.LOW)
        self.rs485_di.write(gpio_cls.LOW)

        # Define the chiller and DAQ outlet relay controllers
        OutletRelay.set_logger(self.logger)
        self.chiller_outlet = OutletRelay(
            "Chiller", gpio_cls("P8_14", gpio_cls.OUT), enabled=not self.fault_state
        )
        self.daq_outlet = OutletRelay(
            "DAQ", gpio_cls("P8_16", gpio_cls.OUT), enabled=not self.fault_state
        )
        self.outlets = (self.chiller_outlet, self.daq_outlet)

        # In emulation mode, receive packets from an emulated leak detector board driving the
        # fault detect pin. Otherwise, initialise the serial port.
        self.emulator = None
        if self.emulate:
            self.emulator = HxtleakEmulator(self.fault_detect)
            self.serial_input = self.emulator
        else:
            try:
                self.serial_input = serial.Serial(
                    port=self.port_name, baudrate=57600, timeout=.5
                )
            except serial.serialutil.SerialException:
                self.logger.error('Failed to open serial port %s', self.port_name)
                self.status = "No serial port"
                self.receive_task_enable = False

    def get(self, path, with_metadata=False, kwargs=None):
        """Get values from the parameter tree.

        This method returns the parameter tree values at the specified path, for use by clients
        via the adapter. Parameter tree errors are raised as HxtleakError so that the adapter can
        handle all controller errors with a single error class.

        Query arguments from the request can be passed in kwargs, as a dict of lists of values.
        A timestamp argument on the event_log/events path returns only the events logged after
        that time, as used by the odin-react OdinEventLog component.

        :param path: path to retrieve from tree
        :param with_metadata: include parameter metadata in the response if True
        :param kwargs: dict of request query arguments, each a list of string values (optional)
        :return: dict of parameter tree values at the specified path
        """
        kwargs = kwargs or {}

        if path.strip('/') == 'event_log/events' and 'timestamp' in kwargs and not with_metadata:
            timestamp = kwargs['timestamp'][0]
            try:
                return {'value': self.logger.events(timestamp)}
            except ValueError as error:
                raise HxtleakError(f"Invalid event log timestamp: {timestamp}") from error

        try:
            return self.param_tree.get(path, with_metadata)
        except ParameterTreeError as error:
            raise HxtleakError(str(error)) from error

    def set(self, path, data):
        """Set values in the parameter tree.

        This method sets values in the parameter tree at the specified path. Parameter tree errors
        are raised as HxtleakError so that the adapter can handle all controller errors with a
        single error class.

        :param path: path to set in the tree
        :param data: data value(s) to set
        """
        try:
            self.param_tree.set(path, data)
        except ParameterTreeError as error:
            raise HxtleakError(str(error)) from error

    def _get_time_received(self):
        """Get the last packet receive time as a string."""
        if self.time_received:
            return self.time_received.strftime("%d/%m/%y %X")
        else:
            return "unknown"

    def cleanup(self):
        """Clean up the controller instance.

        This method stops the background task, allowing the adapter state to be cleaned up
        correctly. The GPIO pins used by the controller are also released.
        """
        self.receive_task_enable = False
        if self.emulator:
            self.emulator.close()

        for gpio in (self.fault_detect, self.rs485_ro, self.rs485_di):
            gpio.close()
        for outlet in self.outlets:
            outlet.close()

    def fault_event_detected(self, _):
        """Event callback for the fault detect GPIO pin.

        This method is called when transitions occur on the fault detect GPIO pin. The state of
        the pin is read into the appropriate parameter, and the outlet relay states and enables
        are set accordingly.
        """
        # Read the current state of the fault detect pin.
        self.fault_state = bool(self.fault_detect.read())
        logging.debug("Fault transition detected, state is now: %s", self.fault_state)

        # Check and log the state of the system
        self.report_system_state()

        # If the fault state is set, disable user operation of the outlet relays and turn off.
        # Otherwise, re-enable the relays but leave them off.
        if self.fault_state:
            for outlet in self.outlets:
                outlet.set_state(False)
                outlet.set_enabled(False)
        else:
            for outlet in self.outlets:
                outlet.set_enabled(True)

    def report_system_state(self):
        """Report system state to event log.

        This method reports the state of the system to the event log. Transitions in the fault
        and warning states are reported, along with changes in the conditions forming those states.
        The last fault and warning states are stored so that changes can be detected.
        """
        # Acquire the state lock, since this method may be called by the background packet
        # receive thread or by the fault detection callback.
        with self.state_lock:

            # Evaluate the conditions which can trigger the fault state
            fault_triggers = {
                "Leak detected" : self.decoder.leak_detected,
                "Leak continuity" : not self.decoder.leak_continuity,
                "Probe 1 temp" : self.decoder.status_probe_1_temperature_fault(),
                "Probe 2 temp" : self.decoder.status_probe_2_temperature_fault(),
            }

            # Report changes in the fault state and conditions, then store them
            self._report_condition(
                "Fault", self.fault_state, self.last_fault_state,
                fault_triggers, self.last_fault_triggers
            )
            self.last_fault_state = self.fault_state
            self.last_fault_triggers = fault_triggers

            # Evaluate the conditions which can trigger the warning state
            warning_triggers = {
                "Board temp" : self.decoder.status_board_temperature_warning(),
                "Board humidity" : self.decoder.status_board_humidity_warning(),
            }

            # Report changes in the warning state and conditions, then store them
            self._report_condition(
                "Warning", self.warning_state, self.last_warning_state,
                warning_triggers, self.last_warning_triggers
            )
            self.last_warning_state = self.warning_state
            self.last_warning_triggers = warning_triggers

    def _report_condition(self, name, state, last_state, triggers, last_triggers):
        """Report changes in a system condition (e.g. fault or warning) to the event log.

        A change in the state of the condition is reported. If the triggers of the condition have
        changed while the condition is asserted, the currently active triggers are reported. No
        trigger change is reported if there are no previous triggers to compare against.

        :param name: name of the condition, used in log messages
        :param state: current state of the condition
        :param last_state: previous state of the condition
        :param triggers: dict of current trigger names and values
        :param last_triggers: dict of previous trigger names and values, or None if not yet set
        """
        # If the state has changed, report the new state
        if state != last_state:
            if state:
                self.logger.warning("%s state detected", name)
            else:
                self.logger.info("%s state cleared", name)

        # If the triggers have changed and the state is asserted, report which conditions have
        # triggered it
        if last_triggers is not None and triggers != last_triggers and state:
            active = [key for (key, val) in triggers.items() if val]
            self.logger.warning("%s conditions: %s", name, ', '.join(active))

    # Time in seconds to wait after an error in the packet receive task before retrying
    RECEIVE_ERROR_RETRY_DELAY = 0.5

    @run_on_executor
    def receive_packets(self):
        """Run the main packet receiver task.

        This method repeatedly reads and handles data from the serial input until the task is
        disabled. An exception raised while receiving data is reported in the event log and sets
        the receive error status, and the task then continues after a short delay, so that a
        transient error does not stop packet reception.
        """
        # Initialise the decoder maximum size and serial input buffer
        maxsize = self.decoder.size * 2
        input_buf = bytearray()
        last_error = None

        # Loop while this task is enabled
        while self.receive_task_enable:
            try:
                input_buf = self._receive_step(input_buf, maxsize)
                last_error = None
            except Exception as error:
                # Report each new error once, with a traceback in the server log, then retry
                if str(error) != last_error:
                    logging.exception("Error in packet receive task")
                    self.logger.error("Packet receive error: %s", error)
                    last_error = str(error)
                self.status = PacketReceiveState.RECEIVE_ERROR
                input_buf = bytearray()
                time.sleep(self.RECEIVE_ERROR_RETRY_DELAY)

    def _receive_step(self, input_buf, maxsize):
        """Read and handle data from the serial input.

        This method reads any available data from the serial input into the input buffer and uses
        the packet decoder class to parse a complete packet. The values in the parameter tree are
        updated with the appropriate information, and the receive timeout is checked.

        :param input_buf: bytearray of data received since the last complete packet
        :param maxsize: maximum number of bytes to read from the serial input
        :return: updated input buffer
        """
        # Append any available data to the input buffer
        input_buf.extend(self.serial_input.read(maxsize))

        # If the input buffer terminates in an end of packet marker, process accordingly
        if self.decoder.packet_complete(input_buf):

            # Record time that packet was received
            self.time_received = datetime.now()

            # Unpack a packet from the input buffer if enough data received
            if len(input_buf) >= self.decoder.size:

                self.decoder.unpack(input_buf[-(self.decoder.size):])

                # Verify that the transmitted packet checksum is correct
                if self.decoder.verify_checksum(input_buf[-(self.decoder.size):]):
                    if self.status != PacketReceiveState.OK:
                        self.logger.info("Packet received OK")
                    self.status = PacketReceiveState.OK
                    self.packet_data = self.decoder.as_dict()
                    self.warning_state = self.packet_data["warning"]
                    self.good_packet_counter += 1
                else:
                    self.logger.warning(
                        "Received packet with bad checksum 0x%X", self.decoder.checksum
                    )
                    self.status = PacketReceiveState.INVALID_CHECKSUM
                    self.bad_packet_counter += 1

            # Otherwise handle an invalid sized packet
            else:
                self.status = PacketReceiveState.INVALID_SIZE
                self.logger.warning(
                    "Received incorrectly size packet with length %d : %s",
                    len(input_buf), ' '.join([hex(val) for val in input_buf])
                )
                self.bad_packet_counter += 1

            # Reset the data bytearray
            input_buf = bytearray()

        # Check if the packet receive timeout has been received and set status if so
        else:

            recv_delta = (datetime.now() - self.time_received).total_seconds()
            if recv_delta > self.packet_recv_timeout:
                if self.status != PacketReceiveState.TIMEOUT:
                    self.logger.warning("Packet receive timed out")
                self.status = PacketReceiveState.TIMEOUT

        # Check and log the state of the system
        self.report_system_state()

        return input_buf
