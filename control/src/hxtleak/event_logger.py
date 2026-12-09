"""Event logger for the Hxtleak adapter.

This module implements a simple event logger for the Hxtleak adapter. It implements the standard
logging module method (e.g. debug(), info(), warning()), with log messages being emitted to the
specified logger but also captured in a local queue of fixed depth, which can then be exposed
by an adapter parameter tree for clients to retrieve. Events after a specified timestamp can be
retrieved, minimising traffic and load to the client.

Tim Nicholls, STFC Detector Systems Software Group
"""
import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from functools import partial


@dataclass
class LogEvent:
    """Log event dataclass."""

    timestamp: datetime
    level: int
    message: str


class HxtleakEventLogger():
    """Hxtleak event logger class."""

    # ISO 8601 timestamp format, which can be parsed by both datetime.fromisoformat() and
    # the JavaScript Date constructor used by the odin-react OdinEventLog component
    TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"

    def __init__(self, logger=None, maxlen=250):
        """Intialise the event logger.

        This method initialises the event logger, binding to the specified logger instance and
        setting up an event storage queue of the specified depth.

        :param logger: system logger instance to bind to. If None, bind to the root logger
        :param maxlen: maximum length of the event storage queue (default = 250)
        """
        # If no logger specified, bind to the root logger instance
        if not logger:
            logger = logging.getLogger()
        self.logger = logger

        # Set up the event queue
        self._deque = deque(maxlen=maxlen)

        # Generate logging convenience methods (e.g. debug(), info(), ...) which mirror the
        # standard logger
        for level in (
            logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR, logging.CRITICAL
        ):
            setattr(self, logging.getLevelName(level).lower(), partial(self.log, level))

    def log(self, level, msg, *args, **kwargs):
        """Log a message to the event log.

        This method logs an event to the event log. If the underlying logger is enabled for the
        specifed logging, a log event is created and queued and the event passed on to the
        underlying logger.

        :param level: log level for event (e.g. DEBUG, INFO, ...)
        :param msg: event message log log
        :param *args: positiional logging arguments
        :param **kwargs: additional keyword arguments to pass to the logger
        """
        # If logging enabled for the specified level, create and queue a log event and pass to
        # the underlying logger.
        if self.logger.isEnabledFor(level):

            # Log the message to the underlying logger
            self.logger.log(level, msg, *args, **kwargs)

            # Construct a log event for the current message
            timestamp = datetime.now()
            msg = str(msg)
            if args:
                msg = msg % args
            self._deque.append(LogEvent(timestamp, level, msg))

    def events(self, timestamp=None):
        """Return logged events.

        This method returns logged events in a dict format amenable to serialisation for use by a
        client. If a timestamp is specified, only events logged after that time are returned,
        otherwise all events still in the queue are returned.

        :param timestamp: ISO-formatted timestamp string to return events after (optional)
        :return list of dict-formatted events
        """
        since = datetime.fromisoformat(timestamp) if timestamp else None

        return [
            {
                "timestamp": datetime.strftime(event.timestamp, self.TIMESTAMP_FORMAT),
                "level": logging.getLevelName(event.level),
                "message": event.message
            }
            for event in list(self._deque)
            if since is None or event.timestamp > since
        ]
