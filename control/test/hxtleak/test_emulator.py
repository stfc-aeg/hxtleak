"""Test hardware emulation classes and the controller in emulation mode.

Tim Nicholls, STFC Detector Systems Software Group
"""
import threading
import time

import pytest

from hxtleak.controller import HxtleakController, PacketReceiveState
from hxtleak.emulator import EmulatedGpio, HxtleakEmulator
from hxtleak.packet_decoder import HxtleakPacketDecoder, HxtleakSensorStatus, encode_packet
from hxtleak.util import HxtleakError

THRESHOLDS = (30.0, 60.0, 40.0, 40.0)
READINGS = (25.5, 45.25, 21.0, 22.0)
BOARD_TEMP_WARNING = HxtleakSensorStatus.STATUS_BOARD_TEMPERATURE_WARNING
BOARD_HUMIDITY_WARNING = HxtleakSensorStatus.STATUS_BOARD_HUMIDITY_WARNING
PROBE_1_FAULT = HxtleakSensorStatus.STATUS_PROBE_1_TEMPERATURE_FAULT
PROBE_2_FAULT = HxtleakSensorStatus.STATUS_PROBE_2_TEMPERATURE_FAULT
MIN_PACKETS = 2


def wait_for(condition, timeout=3.0):
    """Wait for a condition to become true, returning the final state of the condition."""
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        time.sleep(0.01)
    return condition()


def decode(packet):
    """Decode a packet, returning the decoder and whether the checksum is valid."""
    decoder = HxtleakPacketDecoder()
    decoder.unpack(packet)
    return decoder, decoder.verify_checksum(packet)


class TestEncodePacket():
    """Class for testing packet encoding."""

    def test_round_trip(self):
        """Test that an encoded packet decodes to the same values with a valid checksum."""
        packet = encode_packet(
            THRESHOLDS, READINGS, (True, False, True, False), sensor_status=PROBE_1_FAULT
        )
        decoder, checksum_valid = decode(packet)

        assert len(packet) == decoder.size
        assert decoder.packet_complete(packet)
        assert checksum_valid
        assert decoder.as_dict() == {
            "board_temp_threshold": 30.0, "board_humidity_threshold": 60.0,
            "probe_temp_1_threshold": 40.0, "probe_temp_2_threshold": 40.0,
            "board_temp": 25.5, "board_humidity": 45.25, "probe_temp_1": 21.0,
            "probe_temp_2": 22.0, "leak_detected": True, "cont": False, "fault": True,
            "warning": False, "sensor_status": int(PROBE_1_FAULT),
            "checksum": decoder.checksum, "eop": "0xa5a5",
        }

    def test_bad_checksum(self):
        """Test that a packet encoded with a bad checksum fails checksum verification."""
        packet = encode_packet(THRESHOLDS, READINGS, (False, True, False, False), bad_checksum=True)
        _, checksum_valid = decode(packet)
        assert not checksum_valid


class TestEmulatedGpio():
    """Class for testing emulated GPIO pins."""

    def test_write_read(self):
        """Test that an output pin reads back the value written."""
        gpio = EmulatedGpio("P8_14", EmulatedGpio.OUT)
        assert gpio.read() == EmulatedGpio.LOW
        gpio.write(True)
        assert gpio.read() == EmulatedGpio.HIGH
        gpio.write(EmulatedGpio.LOW)
        assert gpio.read() == EmulatedGpio.LOW

    def test_unconfigured(self):
        """Test that using a pin with no mode set raises an error."""
        gpio = EmulatedGpio("P8_14")
        with pytest.raises(HxtleakError, match="not been configured"):
            gpio.read()
        with pytest.raises(HxtleakError, match="not been configured"):
            gpio.write(1)

    @pytest.mark.parametrize("edge, expected", [
        (EmulatedGpio.RISING, [EmulatedGpio.HIGH]),
        (EmulatedGpio.FALLING, [EmulatedGpio.LOW]),
        (EmulatedGpio.BOTH, [EmulatedGpio.HIGH, EmulatedGpio.LOW]),
    ])
    def test_edge_callbacks(self, edge, expected):
        """Test that callbacks are called on matching input edges only."""
        gpio = EmulatedGpio("P8_12")
        levels = []
        called = threading.Event()

        def callback(pin):
            assert pin == "P8_12"
            levels.append(gpio.read())
            called.set()

        gpio.add_event_detect(edge, callback)
        for value in (1, 1, 0, 0):
            called.clear()
            gpio.set_input(value)
            called.wait(0.2)

        assert levels == expected

    def test_event_detect_twice(self):
        """Test that enabling event detection twice raises an error."""
        gpio = EmulatedGpio("P8_12")
        gpio.add_event_detect(EmulatedGpio.BOTH)
        with pytest.raises(HxtleakError, match="already enabled"):
            gpio.add_event_detect(EmulatedGpio.BOTH)

    def test_close(self):
        """Test that closing a pin removes its event callback."""
        gpio = EmulatedGpio("P8_12")
        called = threading.Event()
        gpio.add_event_detect(EmulatedGpio.BOTH, lambda _: called.set())
        gpio.close()
        gpio.set_input(1)
        assert not called.wait(0.1)
        assert gpio.read() == EmulatedGpio.HIGH


@pytest.fixture()
def emulator():
    """Test fixture providing an emulator driving an emulated fault input pin."""
    fault_pin = EmulatedGpio("P8_12", EmulatedGpio.IN)
    emulator = HxtleakEmulator(fault_pin, packet_interval=0.05)
    yield emulator
    emulator.close()


def emulator_set(emulator, values):
    """Set emulator parameters through its parameter tree setters."""
    tree = emulator.tree()
    for (name, value) in values.items():
        tree[name][1](value)


class TestHxtleakEmulator():
    """Class for testing the emulated leak detector board."""

    def test_defaults(self, emulator):
        """Test that the default emulator state is healthy."""
        assert not emulator.fault
        assert not emulator.warning
        assert emulator.sensor_status == 0
        assert emulator.fault_pin.read() == EmulatedGpio.LOW

    @pytest.mark.parametrize("values, status, warning, fault", [
        ({'board_temp': 30.0}, BOARD_TEMP_WARNING, True, False),
        ({'board_humidity': 65.0}, BOARD_HUMIDITY_WARNING, True, False),
        ({'probe_temp_1': 41.0}, PROBE_1_FAULT, False, True),
        ({'probe_temp_2_threshold': 20.0}, PROBE_2_FAULT, False, True),
        ({'leak_detected': True}, 0, False, True),
        ({'leak_continuity': False}, 0, False, True),
    ])
    def test_conditions(self, emulator, values, status, warning, fault):
        """Test that readings, thresholds and leak flags give the firmware conditions."""
        emulator_set(emulator, values)
        assert emulator.sensor_status == status
        assert emulator.warning == warning
        assert emulator.fault == fault
        assert emulator.fault_pin.read() == int(fault)

    def test_hysteresis(self, emulator):
        """Test that a threshold stays exceeded until the reading falls below the hysteresis."""
        emulator_set(emulator, {'probe_temp_1': 40.0})
        assert emulator.fault
        emulator_set(emulator, {'probe_temp_1': 39.5})
        assert emulator.fault
        emulator_set(emulator, {'probe_temp_1': 38.9})
        assert not emulator.fault
        emulator_set(emulator, {'probe_temp_1': 39.5})
        assert not emulator.fault

    def test_tree(self, emulator):
        """Test that the tree exposes the emulator parameters with read-only results."""
        tree = emulator.tree()
        assert tree['probe_temp_1'][0]() == pytest.approx(21.0)
        assert tree['probe_temp_1_threshold'][0]() == pytest.approx(40.0)
        assert tree['transmit'][0]() is True
        for name in ('fault', 'warning', 'sensor_status'):
            assert tree[name][1] is None

    def test_bad_packet_interval(self, emulator):
        """Test that setting a non-positive packet interval raises an error."""
        with pytest.raises(HxtleakError, match="greater than zero"):
            emulator_set(emulator, {'packet_interval': 0})

    @pytest.mark.parametrize("value", [1e39, -1e39, float('inf'), float('nan')])
    def test_bad_float_value(self, emulator, value):
        """Test that values which cannot be sent in a packet are rejected."""
        with pytest.raises(HxtleakError, match="finite 32-bit float"):
            emulator_set(emulator, {'probe_temp_1': value})
        with pytest.raises(HxtleakError, match="finite 32-bit float"):
            emulator_set(emulator, {'board_temp_threshold': value})
        assert emulator.readings['probe_temp_1'] == pytest.approx(21.0)
        assert emulator.thresholds['board_temp'] == pytest.approx(30.0)
        assert emulator.read()

    def test_read_packet(self, emulator):
        """Test that read returns a valid packet encoding the emulator state."""
        emulator_set(emulator, {'board_temp': 31.0})
        decoder, checksum_valid = decode(emulator.read())
        assert checksum_valid
        assert decoder.board_temp == pytest.approx(31.0)
        assert decoder.warning
        assert decoder.sensor_status == BOARD_TEMP_WARNING

    def test_read_interval(self, emulator):
        """Test that read returns packets at the packet interval."""
        emulator.read()
        start = time.monotonic()
        emulator.read()
        assert time.monotonic() - start == pytest.approx(0.05, abs=0.03)

    def test_read_bad_checksum(self, emulator):
        """Test that read returns packets with bad checksums when enabled."""
        emulator_set(emulator, {'bad_checksum': True})
        _, checksum_valid = decode(emulator.read())
        assert not checksum_valid

    def test_read_no_transmit(self, emulator):
        """Test that read times out with no data when transmission is disabled."""
        emulator_set(emulator, {'transmit': False})
        start = time.monotonic()
        assert emulator.read() == b''
        assert time.monotonic() - start == pytest.approx(emulator.READ_TIMEOUT, abs=0.1)

    def test_close(self, emulator):
        """Test that closing the emulator ends a read in progress."""
        emulator_set(emulator, {'transmit': False})
        threading.Timer(0.05, emulator.close).start()
        start = time.monotonic()
        assert emulator.read() == b''
        assert time.monotonic() - start < emulator.READ_TIMEOUT


@pytest.fixture()
def emulated_controller():
    """Test fixture providing a controller in emulation mode."""
    controller = HxtleakController({'emulate': 'true', 'packet_recv_timeout': '1.0'})
    yield controller
    controller.cleanup()


class TestEmulatedController():
    """Class for testing the controller in emulation mode."""

    def test_emulate_option(self, emulated_controller):
        """Test that the emulate option creates an emulator and emulated GPIO pins."""
        assert emulated_controller.emulate
        assert isinstance(emulated_controller.serial_input, HxtleakEmulator)
        assert isinstance(emulated_controller.fault_detect, EmulatedGpio)
        assert isinstance(emulated_controller.chiller_outlet.gpio, EmulatedGpio)

    def test_not_emulated_by_default(self, fake_gpio):
        """Test that emulation is disabled by default."""
        controller = HxtleakController({'port_name': '/dev/doesntexist'})
        assert not controller.emulate
        assert controller.emulator is None
        assert 'emulator' not in controller.get('')
        controller.cleanup()

    def test_invalid_emulate_option(self):
        """Test that an invalid emulate option value raises an error."""
        with pytest.raises(HxtleakError, match="Invalid hxtleak adapter option"):
            HxtleakController({'emulate': 'maybe'})

    def test_emulator_tree(self, emulated_controller):
        """Test that the emulator parameters are in the parameter tree and can be set."""
        emulated_controller.set('emulator', {'board_humidity': 65})
        emulator = emulated_controller.get('emulator')
        assert emulator['board_humidity'] == pytest.approx(65.0)
        assert emulator['warning'] is True

    def test_packets_received(self, emulated_controller):
        """Test that the controller receives packets from the emulator."""
        controller = emulated_controller
        assert wait_for(lambda: controller.good_packet_counter >= MIN_PACKETS)
        assert controller.status == PacketReceiveState.OK
        system = controller.get('system')
        assert system['packet_info']['probe_temp_1'] == pytest.approx(21.0)
        assert not system['fault']

    def test_warning(self, emulated_controller):
        """Test that an emulated warning condition sets the system warning state."""
        controller = emulated_controller
        controller.set('emulator', {'board_temp': 35})
        assert wait_for(lambda: controller.get('system/warning') == {'value': True})

    def test_fault(self, emulated_controller):
        """Test that an emulated fault disables the outlets until it clears."""
        controller = emulated_controller
        controller.set('system/outlets/chiller', {'state': True})

        controller.set('emulator', {'probe_temp_1': 45})
        assert wait_for(lambda: controller.fault_state)
        assert wait_for(lambda: controller.get('system/outlets/chiller') == {
            'state': False, 'enabled': False
        })
        with pytest.raises(HxtleakError, match='disabled outlet'):
            controller.set('system/outlets/chiller', {'state': True})

        controller.set('emulator', {'probe_temp_1': 21})
        assert wait_for(lambda: not controller.fault_state)
        assert wait_for(lambda: controller.chiller_outlet.enabled)

    def test_receive_timeout(self, emulated_controller):
        """Test that disabling emulated transmission times out packet reception."""
        controller = emulated_controller
        assert wait_for(lambda: controller.status == PacketReceiveState.OK)
        controller.set('emulator', {'transmit': False})
        assert wait_for(lambda: controller.status == PacketReceiveState.TIMEOUT)

    def test_bad_value_rejected(self, emulated_controller):
        """Test that an emulator value which cannot be sent is rejected without stopping packets."""
        controller = emulated_controller
        with pytest.raises(HxtleakError, match="finite 32-bit float"):
            controller.set('emulator', {'probe_temp_1': 1e39})
        count = controller.good_packet_counter
        assert wait_for(lambda: controller.good_packet_counter > count + 1)

    def test_receive_error_recovery(self, emulated_controller, monkeypatch):
        """Test that the receive task reports an exception and recovers, rather than stopping."""
        controller = emulated_controller
        assert wait_for(lambda: controller.status == PacketReceiveState.OK)

        failing = threading.Event()
        failing.set()
        packet = controller.emulator.packet

        def failing_packet():
            if failing.is_set():
                raise RuntimeError("emulated receive failure")
            return packet()

        monkeypatch.setattr(controller.emulator, 'packet', failing_packet)
        assert wait_for(lambda: controller.status == PacketReceiveState.RECEIVE_ERROR)
        time.sleep(1.5)  # several failed retries, which should be reported only once
        messages = [event['message'] for event in controller.logger.events()]
        assert messages.count("Packet receive error: emulated receive failure") == 1

        failing.clear()
        count = controller.good_packet_counter
        assert wait_for(lambda: controller.status == PacketReceiveState.OK)
        assert wait_for(lambda: controller.good_packet_counter > count)

    def test_bad_checksum(self, emulated_controller):
        """Test that emulated bad checksums are counted as bad packets."""
        controller = emulated_controller
        controller.set('emulator', {'bad_checksum': True})
        assert wait_for(lambda: controller.status == PacketReceiveState.INVALID_CHECKSUM)
        assert controller.bad_packet_counter > 0
