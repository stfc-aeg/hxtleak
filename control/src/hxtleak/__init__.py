"""HEXITEC leak detector odin-control adapter package."""
try:
    from ._version import __version__
except ImportError:  # pragma: no cover
    try:
        from importlib.metadata import PackageNotFoundError, version
        __version__ = version("hxtleak")
    except PackageNotFoundError:
        __version__ = "unknown"
