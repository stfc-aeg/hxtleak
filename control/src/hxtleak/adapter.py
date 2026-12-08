"""odin-control adapter for the HEXITEC leak detector system.

This module implements the hxtleak adapter using the odin-control adapter-controller pattern. The
adapter specifies the controller class, which the ApiAdapter base class instantiates with the
adapter options, and the error class raised by the controller. HTTP requests and lifecycle calls
are handled by the default ApiAdapter methods, which delegate to the controller.

James Foster, Tim Nicholls, STFC Detector Systems Software Group
"""
from odin_control.adapters.adapter import ApiAdapter

from hxtleak import __version__
from hxtleak.controller import HxtleakController
from hxtleak.util import HxtleakError


class HxtleakAdapter(ApiAdapter):
    """Main adapter class for the Hxtleak adapter."""

    version = __version__
    controller_cls = HxtleakController
    error_cls = HxtleakError
