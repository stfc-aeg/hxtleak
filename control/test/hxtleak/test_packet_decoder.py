"""Test packet decoder class.

James Foster, Tim Nicholls, STFC Detector Systems Software Group
"""
import struct

import pytest

from hxtleak.packet_decoder import (
    EOP_WORD,
    HxtleakPacketDecoder,
    HxtleakSensorStatus,
    encode_packet,
)

# Field values packed into the test packets. Values are exactly representable as float32 so that
# decoded values can be compared for equality.
THRESHOLDS = (30.0, 60.0, 40.0, 42.5)
READINGS = (25.5, 45.25, 21.0, 22.75)
FLAGS = (False, True, False, True)
SENSOR_STATUS = (
    HxtleakSensorStatus.STATUS_BOARD_HUMIDITY_WARNING |
    HxtleakSensorStatus.STATUS_PROBE_2_TEMPERATURE_FAULT
)


def make_packet(**kwargs):
    """Build a test packet with the default field values, overridden by any keyword arguments."""
    args = {
        "thresholds": THRESHOLDS,
        "readings": READINGS,
        "flags": FLAGS,
        "sensor_status": SENSOR_STATUS,
    }
    return encode_packet(**{**args, **kwargs})


@pytest.fixture()
def decoder():
    """Test fixture providing a new packet decoder."""
    return HxtleakPacketDecoder()


@pytest.fixture()
def good_packet():
    """Test fixture providing a valid packet."""
    return make_packet()


class TestPacketDecoder():
    """Class to test the packet decoder behaviour."""

    def test_initial_state(self, decoder):
        """Test that the decoder fields are unset before a packet is unpacked."""
        assert decoder.board_temp is None
        assert decoder.sensor_status is None
        assert decoder.checksum_valid is None
        for bit in HxtleakSensorStatus:
            assert not getattr(decoder, bit.name.lower())()

    def test_size(self, decoder, good_packet):
        """Test that the decoder size matches the encoded packet size."""
        assert decoder.size == len(good_packet)

    def test_unpack(self, decoder, good_packet):
        """Test that a packet is unpacked correctly into all fields."""
        decoder.unpack(good_packet)

        assert (
            decoder.board_temp_threshold, decoder.board_humidity_threshold,
            decoder.probe_temp_1_threshold, decoder.probe_temp_2_threshold
        ) == THRESHOLDS
        assert (
            decoder.board_temp, decoder.board_humidity, decoder.probe_temp_1, decoder.probe_temp_2
        ) == READINGS
        assert (
            decoder.leak_detected, decoder.leak_continuity, decoder.fault, decoder.warning
        ) == FLAGS
        assert decoder.sensor_status == SENSOR_STATUS
        assert decoder.checksum == good_packet[-3]
        assert decoder.eop == EOP_WORD

    @pytest.mark.parametrize("buffer", [
        pytest.param(make_packet() + b'\x00', id="too_large"),
        pytest.param(make_packet()[1:], id="too_small"),
    ])
    def test_unpack_bad_size(self, decoder, buffer):
        """Test that unpacking a buffer of the wrong size raises an error."""
        with pytest.raises(struct.error):
            decoder.unpack(buffer)

    def test_packet_complete(self, decoder, good_packet):
        """Test that a packet ending in the EOP marker is complete."""
        assert decoder.packet_complete(good_packet)
        assert decoder.packet_complete(bytearray(good_packet))

    @pytest.mark.parametrize("buffer", [
        pytest.param(make_packet()[:-2] + b'\x00\x00', id="bad_eop"),
        pytest.param(make_packet()[:-1], id="partial_eop"),
        pytest.param(b'', id="empty"),
        pytest.param(bytes(HxtleakPacketDecoder.EOP_BYTES), id="eop_only"),
    ])
    def test_packet_not_complete(self, decoder, buffer):
        """Test that a buffer without a valid EOP marker and data is not a complete packet."""
        assert not decoder.packet_complete(buffer)

    def test_verify_checksum(self, decoder, good_packet):
        """Test that the checksum of a valid packet is verified."""
        decoder.unpack(good_packet)
        assert decoder.verify_checksum(good_packet)
        assert decoder.checksum_valid

    def test_verify_checksum_bad(self, decoder):
        """Test that a packet with a bad checksum fails verification."""
        bad_packet = make_packet(bad_checksum=True)
        decoder.unpack(bad_packet)
        assert not decoder.verify_checksum(bad_packet)
        assert decoder.checksum_valid is False

    def test_unpack_resets_checksum_valid(self, decoder, good_packet):
        """Test that unpacking a packet resets the checksum valid state."""
        decoder.unpack(good_packet)
        decoder.verify_checksum(good_packet)
        decoder.unpack(good_packet)
        assert decoder.checksum_valid is None

    def test_sensor_status_bits(self, decoder, good_packet):
        """Test that the sensor status bit methods reflect the unpacked sensor status."""
        decoder.unpack(good_packet)
        for bit in HxtleakSensorStatus:
            assert getattr(decoder, bit.name.lower())() == (bit in SENSOR_STATUS)

    def test_as_dict(self, decoder, good_packet):
        """Test that an unpacked packet is returned as a dictionary."""
        decoder.unpack(good_packet)
        assert decoder.as_dict() == {
            "board_temp_threshold": THRESHOLDS[0],
            "board_humidity_threshold": THRESHOLDS[1],
            "probe_temp_1_threshold": THRESHOLDS[2],
            "probe_temp_2_threshold": THRESHOLDS[3],
            "board_temp": READINGS[0],
            "board_humidity": READINGS[1],
            "probe_temp_1": READINGS[2],
            "probe_temp_2": READINGS[3],
            "leak_detected": FLAGS[0],
            "cont": FLAGS[1],
            "fault": FLAGS[2],
            "warning": FLAGS[3],
            "sensor_status": int(SENSOR_STATUS),
            "checksum": good_packet[-3],
            "eop": "0xa5a5",
        }

    def test_string_format(self, decoder, good_packet):
        """Test that an unpacked packet is formatted as a string."""
        decoder.unpack(good_packet)
        decoder_string = str(decoder)

        for expected in [
            "board_temp_threshold=30.00", "board_humidity_threshold=60.00",
            "probe_temp_1_threshold=40.00", "probe_temp_2_threshold=42.50",
            "board_temp=25.50", "board_humidity=45.25",
            "probe_temp_1=21.00", "probe_temp_2=22.75",
            "leak_detected=False", "leak_continuity=True", "fault=False", "warning=True",
            f"sensor_status={int(SENSOR_STATUS)}", f"checksum={good_packet[-3]}", "eop=0xa5a5",
        ]:
            assert expected in decoder_string
