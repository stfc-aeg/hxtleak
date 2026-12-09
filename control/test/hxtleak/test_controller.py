"""Test Controller class.

James Foster, Tim Nicholls, STFC Detector Systems Software Group
"""
import logging
import os
import pty
import struct
import time

import pytest

from hxtleak.controller import HxtleakController, PacketReceiveState
from hxtleak.packet_decoder import HxtleakPacketDecoder, HxtleakSensorStatus
from hxtleak.util import HxtleakError


def make_packet(fault=False, warning=False, sensor_status=0, bad_checksum=False):
    """Build a raw data packet in the format sent by the leak detector firmware.

    :param fault: fault flag value
    :param warning: warning flag value
    :param sensor_status: sensor status bits
    :param bad_checksum: corrupt the packet checksum if True
    :return packet as bytes
    """
    body = struct.pack(
        '<ffffffff????B',
        30.0, 60.0, 40.0, 40.0,     # board temp/humidity, probe 1/2 temp thresholds
        25.0, 45.0, 21.0, 22.0,     # board temp/humidity, probe 1/2 temp
        False, True, fault, warning,  # leak detected, continuity, fault, warning
        sensor_status
    )
    checksum = 0
    for byte in body:
        checksum ^= byte
    if bad_checksum:
        checksum ^= 0xFF
    return body + struct.pack('<BH', checksum, 0xA5A5)


def wait_for(condition, timeout=3.0):
    """Wait for a condition to become true, returning the final state of the condition."""
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        time.sleep(0.01)
    return condition()


class DummySerialPortFixture(object):
    """Container class used in the creation of a dummy serial port fixture."""

    def __init__(self):
        """Initialise the dummy serial port and controller."""
        self.master, self.slave = pty.openpty()
        self.port_name = os.ttyname(self.slave)
        self.controller = HxtleakController({'port_name': self.port_name})

    def ser_write(self, data):
        """Write data to the dummy serial port.

        :param data: data written to the port
        """
        os.write(self.master, data)

    def close(self):
        """Clean up the controller and dummy serial port."""
        self.controller.cleanup()
        os.close(self.master)
        os.close(self.slave)


@pytest.fixture()
def serial_fixture(fake_gpio):
    """Test fixture used in testing controller serial port behaviour."""
    serial_fixture = DummySerialPortFixture()
    yield serial_fixture
    serial_fixture.close()


class TestHxtleakController():
    """Class to test the controller behaviour."""

    def test_packet_size(self):
        """Test that the test packet matches the decoder packet size."""
        assert len(make_packet()) == HxtleakPacketDecoder().size

    def test_serial_read(self, serial_fixture):
        """Test that a packet written to serial can be read and decoded."""
        serial_fixture.ser_write(make_packet(warning=True))
        controller = serial_fixture.controller
        assert wait_for(lambda: controller.status == PacketReceiveState.OK)
        assert controller.decoder.board_temp == pytest.approx(25.0)
        assert controller.decoder.leak_continuity
        assert controller.packet_data["warning"]
        assert controller.warning_state

    def test_serial_packet_small(self, serial_fixture):
        """Test that a packet which is too small is not decoded."""
        serial_fixture.ser_write(make_packet()[-5:])
        controller = serial_fixture.controller
        assert wait_for(lambda: controller.status == PacketReceiveState.INVALID_SIZE)
        assert controller.decoder.board_temp is None
        assert controller.bad_packet_counter == 1

    def test_no_serial_port(self, fake_gpio):
        """Test that creating a controller with a non-existent port sets the status message."""
        controller = HxtleakController({'port_name': '/dev/doesntexist'})
        assert controller.status == "No serial port"
        assert not controller.receive_task_enable
        controller.cleanup()

    def test_default_options(self, fake_gpio):
        """Test that the controller uses default option values when none are specified."""
        controller = HxtleakController({})
        assert controller.port_name == HxtleakController.DEFAULT_PORT_NAME
        assert controller.packet_recv_timeout == HxtleakController.DEFAULT_PACKET_RECV_TIMEOUT
        controller.cleanup()

    def test_string_options(self, fake_gpio):
        """Test that string option values, as parsed from a config file, are converted."""
        controller = HxtleakController(
            {'port_name': '/dev/doesntexist', 'packet_recv_timeout': '2.5'}
        )
        assert controller.port_name == '/dev/doesntexist'
        assert controller.packet_recv_timeout == pytest.approx(2.5)
        controller.cleanup()

    def test_invalid_option(self, fake_gpio):
        """Test that an invalid option value raises an error."""
        with pytest.raises(HxtleakError, match="Invalid hxtleak adapter option"):
            HxtleakController({'packet_recv_timeout': 'soon'})

    def test_param_tree_get(self, serial_fixture):
        """Test that the parameter tree values can be obtained using the get function."""
        tree = serial_fixture.controller.get('')
        assert set(tree.keys()) == {'system', 'event_log'}
        assert tree['system']['status'] == 'unknown'

    def test_param_tree_get_subtree(self, serial_fixture):
        """Test that a subtree is returned unwrapped by the get function."""
        outlet = serial_fixture.controller.get('system/outlets/chiller')
        assert outlet == {'state': False, 'enabled': True}

    def test_param_tree_get_single_value(self, serial_fixture):
        """Test that an individual param tree value is returned as a value dict."""
        assert serial_fixture.controller.get('system/status') == {'value': 'unknown'}

    def test_param_tree_get_with_metadata(self, serial_fixture):
        """Test that parameter metadata is returned when requested."""
        status = serial_fixture.controller.get('system/status', with_metadata=True)
        assert status['value'] == 'unknown'
        assert status['writeable'] is False

    def test_get_events_since(self, serial_fixture, caplog):
        """Test that a timestamp kwarg on the event log path returns only later events."""
        caplog.set_level(logging.INFO)
        controller = serial_fixture.controller
        controller.logger.info("Before")
        since = controller.logger.events()[-1]['timestamp']
        controller.logger.info("After")

        events = controller.get('event_log/events', kwargs={'timestamp': [since]})['value']
        assert [event['message'] for event in events] == ["After"]

    def test_get_events_without_timestamp(self, serial_fixture, caplog):
        """Test that the event log path without a timestamp kwarg returns all events."""
        caplog.set_level(logging.INFO)
        controller = serial_fixture.controller
        controller.logger.info("Event")
        events = controller.get('event_log/events', kwargs={'other': ['x']})['value']
        assert events == controller.logger.events()
        assert events[-1]['message'] == "Event"

    def test_get_events_bad_timestamp(self, serial_fixture):
        """Test that an invalid timestamp kwarg raises an HxtleakError."""
        with pytest.raises(HxtleakError, match='Invalid event log timestamp'):
            serial_fixture.controller.get('event_log/events', kwargs={'timestamp': ['soon']})

    def test_param_tree_missing_value(self, serial_fixture):
        """Test that a missing param tree value raises an HxtleakError using get function."""
        with pytest.raises(HxtleakError, match='Invalid path: missing'):
            serial_fixture.controller.get('missing')

    def test_param_tree_set_read_only(self, serial_fixture):
        """Test that setting a read-only parameter raises an HxtleakError."""
        with pytest.raises(HxtleakError):
            serial_fixture.controller.set('system/outlets/chiller', {'enabled': False})

    def test_set_outlet_state(self, serial_fixture, fake_gpio):
        """Test that setting an outlet state drives the outlet GPIO pin."""
        serial_fixture.controller.set('system/outlets/chiller', {'state': True})
        assert serial_fixture.controller.get('system/outlets/chiller') == {
            'state': True, 'enabled': True
        }
        assert fake_gpio.find('P8_14').value.value == 1
        assert fake_gpio.find('P8_16').value.value == 0

    def test_set_disabled_outlet(self, serial_fixture, fake_gpio):
        """Test that setting the state of a disabled outlet raises an HxtleakError."""
        serial_fixture.controller.chiller_outlet.set_enabled(False)
        with pytest.raises(HxtleakError, match='disabled outlet'):
            serial_fixture.controller.set('system/outlets/chiller', {'state': True})
        assert fake_gpio.find('P8_14').value.value == 0

    def test_checksum_bad(self, serial_fixture):
        """Test that an invalid checksum sets the status and bad packet counter."""
        serial_fixture.ser_write(make_packet(bad_checksum=True))
        controller = serial_fixture.controller
        assert wait_for(lambda: controller.status == PacketReceiveState.INVALID_CHECKSUM)
        assert controller.bad_packet_counter == 1
        assert controller.good_packet_counter == 0

    def test_good_packet_counter(self, serial_fixture):
        """Test that the good packet counter increments when a valid packet is received."""
        serial_fixture.ser_write(make_packet())
        controller = serial_fixture.controller
        assert wait_for(lambda: controller.good_packet_counter == 1)
        assert controller.bad_packet_counter == 0

    def test_warning_event_log(self, serial_fixture, caplog):
        """Test that warning state and condition changes are reported to the event log."""
        caplog.set_level(logging.INFO)
        controller = serial_fixture.controller
        board_temp = HxtleakSensorStatus.STATUS_BOARD_TEMPERATURE_WARNING
        board_humidity = HxtleakSensorStatus.STATUS_BOARD_HUMIDITY_WARNING

        def messages():
            return [event['message'] for event in controller.logger.events()]

        serial_fixture.ser_write(make_packet(warning=True, sensor_status=board_temp))
        assert wait_for(lambda: "Warning state detected" in messages())

        serial_fixture.ser_write(
            make_packet(warning=True, sensor_status=board_temp | board_humidity)
        )
        assert wait_for(
            lambda: "Warning conditions: Board temp, Board humidity" in messages()
        )

        serial_fixture.ser_write(make_packet())
        assert wait_for(lambda: "Warning state cleared" in messages())
        assert not any(message.startswith("Fault") for message in messages())

    def test_fault_event_log(self, serial_fixture, fake_gpio, caplog):
        """Test that fault state changes are reported to the event log."""
        caplog.set_level(logging.INFO)
        controller = serial_fixture.controller

        def messages():
            return [event['message'] for event in controller.logger.events()]

        fake_gpio.trigger_edge('P8_12', 1)
        assert wait_for(lambda: "Fault state detected" in messages())
        fake_gpio.trigger_edge('P8_12', 0)
        assert wait_for(lambda: "Fault state cleared" in messages())

    def test_fault_event(self, serial_fixture, fake_gpio):
        """Test that a fault detect GPIO transition disables and turns off the outlets."""
        controller = serial_fixture.controller
        controller.set('system/outlets/daq', {'state': True})
        assert fake_gpio.find('P8_16').value.value == 1

        fake_gpio.trigger_edge('P8_12', 1)
        assert wait_for(lambda: controller.fault_state)
        assert wait_for(lambda: not controller.daq_outlet.enabled)
        assert fake_gpio.find('P8_16').value.value == 0
        assert controller.get('system/outlets/daq') == {'state': False, 'enabled': False}

        fake_gpio.trigger_edge('P8_12', 0)
        assert wait_for(lambda: controller.daq_outlet.enabled)
        assert not controller.fault_state

    def test_cleanup(self, serial_fixture, fake_gpio):
        """Test the controller cleanup function stops the receive task and releases GPIOs."""
        serial_fixture.controller.cleanup()
        assert not serial_fixture.controller.receive_task_enable
        for pin in ('P8_12', 'P8_14', 'P8_16', 'P9_23', 'P9_27'):
            assert not fake_gpio.find(pin).requested
