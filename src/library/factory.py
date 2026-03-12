"""Factory for creating library adapters."""

from typing import Dict, Any, Optional, Type
from .base import BaseLibraryAdapter


class LibraryFactory:
    """Factory for creating library adapters.

    Allows registration of new library types and creates
    adapters based on configuration.
    """

    _adapters: Dict[str, Type[BaseLibraryAdapter]] = {}

    @classmethod
    def register(cls, library_type: str):
        """Decorator to register a library adapter class.

        Args:
            library_type: Type identifier for this adapter

        Example:
            @LibraryFactory.register("zibo")
            class ZiboLibraryAdapter(BaseLibraryAdapter):
                ...
        """
        def decorator(adapter_class: Type[BaseLibraryAdapter]):
            cls._adapters[library_type] = adapter_class
            return adapter_class
        return decorator

    @classmethod
    def create(cls, config: Dict[str, Any]) -> BaseLibraryAdapter:
        """Create a library adapter from configuration.

        Args:
            config: Library configuration containing 'type' key

        Returns:
            Configured library adapter

        Raises:
            ValueError: If library type is not registered
        """
        library_type = config.get("type", "opac")
        adapter_class = cls._adapters.get(library_type)

        if adapter_class is None:
            raise ValueError(f"Unknown library type: {library_type}")

        return adapter_class(config)

    @classmethod
    def get_available_types(cls) -> list:
        """Get list of registered library types."""
        return list(cls._adapters.keys())

    @classmethod
    def get_adapter_class(cls, library_type: str) -> Optional[Type[BaseLibraryAdapter]]:
        """Get adapter class by type."""
        return cls._adapters.get(library_type)