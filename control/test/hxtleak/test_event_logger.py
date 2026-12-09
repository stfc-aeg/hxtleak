"""Test event logger class.

Tim Nicholls, STFC Detector Systems Software Group
"""
import logging
from datetime import datetime

import pytest

from hxtleak.event_logger import HxtleakEventLogger


@pytest.fixture()
def event_logger():
    """Test fixture providing an event logger bound to a dedicated logger."""
    logger = logging.getLogger('hxtleak.test')
    logger.setLevel(logging.DEBUG)
    return HxtleakEventLogger(logger, maxlen=3)


class TestHxtleakEventLogger():
    """Class for testing event logger behaviour."""

    def test_events_format(self, event_logger):
        """Test that events are returned with ISO timestamps, level names and messages."""
        event_logger.warning("Value %d", 42)
        (event,) = event_logger.events()
        assert event['level'] == 'WARNING'
        assert event['message'] == 'Value 42'
        assert datetime.fromisoformat(event['timestamp'])

    def test_events_since(self, event_logger):
        """Test that only events after the specified timestamp are returned."""
        event_logger.info("First")
        since = event_logger.events()[-1]['timestamp']
        event_logger.info("Second")
        assert [event['message'] for event in event_logger.events(since)] == ["Second"]
        assert event_logger.events(event_logger.events()[-1]['timestamp']) == []

    def test_events_empty_timestamp(self, event_logger):
        """Test that an empty timestamp returns all events."""
        event_logger.info("First")
        event_logger.info("Second")
        assert [event['message'] for event in event_logger.events('')] == ["First", "Second"]

    def test_events_bad_timestamp(self, event_logger):
        """Test that an invalid timestamp raises a ValueError."""
        with pytest.raises(ValueError):
            event_logger.events('yesterday')

    def test_queue_depth(self, event_logger):
        """Test that the event queue is limited to the specified depth."""
        for index in range(5):
            event_logger.info("Event %d", index)
        assert [event['message'] for event in event_logger.events()] == [
            "Event 2", "Event 3", "Event 4"
        ]

    def test_level_filtering(self, event_logger):
        """Test that events below the logger level are not queued."""
        event_logger.logger.setLevel(logging.INFO)
        event_logger.debug("Hidden")
        event_logger.info("Shown")
        assert [event['message'] for event in event_logger.events()] == ["Shown"]
