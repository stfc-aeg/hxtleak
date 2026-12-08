"""
Utilities for the Hxtleak package.

Tim Nicholls, STFC Detector Systems Software Group
"""
from odin_control.adapters.base_controller import BaseError


class HxtleakError(BaseError):
    """Simple exception class to wrap lower-level exceptions.

    This derives from the odin-control controller BaseError, so that errors raised by the
    controller are returned to clients by the default adapter request handlers.
    """

    pass
