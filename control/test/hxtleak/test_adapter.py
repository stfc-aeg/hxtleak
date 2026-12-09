"""Test adapter class.

James Foster, Tim Nicholls, STFC Detector Systems Software Group
"""
import logging
from http import HTTPStatus
from unittest.mock import Mock

import pytest

from hxtleak import __version__
from hxtleak.adapter import HxtleakAdapter
from hxtleak.controller import HxtleakController


@pytest.fixture()
def dummy_hxtleak_adapter(fake_gpio):
    """Test fixture providing an hxtleak adapter with a non-existent serial port."""
    adapter = HxtleakAdapter(port_name='/dev/doesntexist', packet_recv_timeout='2.5')
    yield adapter
    adapter.cleanup()


@pytest.fixture()
def mock_request():
    """Test fixture providing a mock JSON request."""
    request = Mock()
    request.headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    request.query_arguments = {}
    return request


class TestHxtleakAdapter():
    """Class for testing hxtleak adapter behaviour."""

    def test_adapter_version(self, dummy_hxtleak_adapter):
        """Test that the adapter reports the package version."""
        assert dummy_hxtleak_adapter.version == __version__

    def test_adapter_controller(self, dummy_hxtleak_adapter):
        """Test that the adapter creates the controller with the adapter options."""
        controller = dummy_hxtleak_adapter.controller
        assert isinstance(controller, HxtleakController)
        assert controller.port_name == '/dev/doesntexist'
        assert controller.packet_recv_timeout == pytest.approx(2.5)

    def test_adapter_initialize(self, dummy_hxtleak_adapter):
        """Test that initializing the adapter passes other adapters to the controller."""
        other = Mock()
        dummy_hxtleak_adapter.initialize({'hxtleak': dummy_hxtleak_adapter, 'other': other})
        assert dummy_hxtleak_adapter.controller.adapters == {'other': other}

    def test_adapter_get(self, dummy_hxtleak_adapter, mock_request):
        """Test the adapter get method returns the appropriate response."""
        response = dummy_hxtleak_adapter.get('system/status', mock_request)
        assert response.data == {'value': 'No serial port'}
        assert response.status_code == HTTPStatus.OK

    def test_adapter_get_metadata(self, dummy_hxtleak_adapter, mock_request):
        """Test the adapter get method returns metadata when requested."""
        mock_request.headers['Accept'] = 'application/json;metadata=true'
        response = dummy_hxtleak_adapter.get('system/status', mock_request)
        assert response.data['value'] == 'No serial port'
        assert response.data['writeable'] is False
        assert response.status_code == HTTPStatus.OK

    def test_adapter_get_events_since(self, dummy_hxtleak_adapter, mock_request, caplog):
        """Test that a timestamp query argument returns only events logged after that time."""
        caplog.set_level(logging.INFO)
        logger = dummy_hxtleak_adapter.controller.logger
        logger.info("Before")
        since = logger.events()[-1]['timestamp']
        logger.info("After")

        mock_request.query_arguments = {'timestamp': [since.encode()]}
        response = dummy_hxtleak_adapter.get('event_log/events', mock_request)
        assert [event['message'] for event in response.data['value']] == ["After"]
        assert response.status_code == HTTPStatus.OK

    def test_adapter_get_events_empty_timestamp(self, dummy_hxtleak_adapter, mock_request, caplog):
        """Test that an empty timestamp query argument returns all logged events."""
        caplog.set_level(logging.INFO)
        logger = dummy_hxtleak_adapter.controller.logger
        logger.info("Event")

        mock_request.query_arguments = {'timestamp': [b'']}
        response = dummy_hxtleak_adapter.get('event_log/events', mock_request)
        assert response.data['value'] == logger.events()
        assert response.status_code == HTTPStatus.OK

    def test_adapter_get_events_bad_timestamp(self, dummy_hxtleak_adapter, mock_request):
        """Test that an invalid timestamp query argument returns an error."""
        mock_request.query_arguments = {'timestamp': [b'not a time']}
        response = dummy_hxtleak_adapter.get('event_log/events', mock_request)
        assert response.data == {'error': 'Invalid event log timestamp: not a time'}
        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_adapter_get_bad_param_tree(self, dummy_hxtleak_adapter, mock_request):
        """Test that attempting to get an inappropriate value returns an error."""
        response = dummy_hxtleak_adapter.get('bad_param_tree', mock_request)
        assert response.data == {'error': 'Invalid path: bad_param_tree'}
        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_adapter_put(self, dummy_hxtleak_adapter, mock_request):
        """Test the adapter put method sets a value and returns the updated subtree."""
        mock_request.body = '{"state": true}'
        response = dummy_hxtleak_adapter.put('system/outlets/chiller', mock_request)
        assert response.data == {'state': True, 'enabled': True}
        assert response.status_code == HTTPStatus.OK

    def test_adapter_put_leaf_value(self, dummy_hxtleak_adapter, mock_request):
        """Test that a value dict PUT to a leaf path sets it, as sent by odin-react switches."""
        mock_request.body = '{"value": true}'
        response = dummy_hxtleak_adapter.put('system/outlets/chiller/state', mock_request)
        assert response.data == {'value': True}
        assert response.status_code == HTTPStatus.OK
        assert dummy_hxtleak_adapter.controller.chiller_outlet.state is True

    def test_adapter_put_read_only(self, dummy_hxtleak_adapter, mock_request):
        """Test that putting to a read-only value returns an error."""
        mock_request.body = '{"enabled": false}'
        response = dummy_hxtleak_adapter.put('system/outlets/chiller', mock_request)
        assert 'error' in response.data
        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_adapter_put_disabled_outlet(self, dummy_hxtleak_adapter, mock_request):
        """Test that putting a state to a disabled outlet returns an error."""
        dummy_hxtleak_adapter.controller.chiller_outlet.set_enabled(False)
        mock_request.body = '{"state": true}'
        response = dummy_hxtleak_adapter.put('system/outlets/chiller', mock_request)
        assert response.data == {'error': 'Cannot change the state of a disabled outlet relay'}
        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_adapter_post_not_supported(self, dummy_hxtleak_adapter, mock_request):
        """Test that POST requests are rejected as not supported."""
        mock_request.body = '{}'
        response = dummy_hxtleak_adapter.post('system', mock_request)
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED

    def test_cleanup(self, dummy_hxtleak_adapter, fake_gpio):
        """Test that adapter cleanup cleans up the controller."""
        dummy_hxtleak_adapter.cleanup()
        assert not dummy_hxtleak_adapter.controller.receive_task_enable
        assert not fake_gpio.find('P8_12').requested
