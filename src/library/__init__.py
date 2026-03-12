"""Library adapter base classes and utilities."""

from .base import BaseLibraryAdapter, BookInfo, HoldingInfo
from .factory import LibraryFactory
from .zibo import OPACLibraryAdapter  # Import to trigger registration

__all__ = ["BaseLibraryAdapter", "BookInfo", "HoldingInfo", "LibraryFactory", "OPACLibraryAdapter"]