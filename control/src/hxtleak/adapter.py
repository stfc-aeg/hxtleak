"""odin-control adapter for the HEXITEC leak detector system.

This module implements the hxtleak adapter using the odin-control adapter-controller pattern. The
adapter specifies the controller class, which the ApiAdapter base class instantiates with the
adapter options, and the error class raised by the controller. HTTP requests and lifecycle calls
are handled by the default ApiAdapter methods, which delegate to the controller, except for GET
requests, which are overridden to pass request query arguments to the controller.

James Foster, Tim Nicholls, STFC Detector Systems Software Group
"""
from odin_control.adapters.adapter import ApiAdapter
from odin_control.adapters.response import ApiAdapterResponse
from odin_control.adapters.util import require_controller, response_types, wants_metadata

from hxtleak import __version__
from hxtleak.controller import HxtleakController
from hxtleak.util import HxtleakError


class HxtleakAdapter(ApiAdapter):
    """Main adapter class for the Hxtleak adapter."""

    version = __version__
    controller_cls = HxtleakController
    error_cls = HxtleakError

    # TODO: remove this override once the odin-control ApiAdapter.get passes request query
    # arguments to the controller get method itself. odin-control 2.2.0 does not.
    @response_types("application/json", "application/vnd.odin-native", default="application/json")
    @require_controller
    def get(self, path, request):
        """Handle an HTTP GET request.

        This method overrides the default ApiAdapter GET request handler to pass the request
        query arguments to the controller get method, so that clients can, for example, request
        event log entries since a given timestamp.

        :param path: URI path of resource
        :param request: HTTP request object passed from handler
        :return: ApiAdapterResponse container of data, content-type and status_code
        """
        content_type = request.headers["Accept"]
        kwargs = {
            key: [value.decode() for value in values]
            for key, values in request.query_arguments.items()
        }

        try:
            response = self.controller.get(path, wants_metadata(request), kwargs=kwargs)
            status_code = 200
        except self.error_cls as error:
            response = {"error": str(error)}
            status_code = 400

        return ApiAdapterResponse(response, content_type=content_type, status_code=status_code)
