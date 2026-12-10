from __future__ import annotations

import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import Any

from architectures.base import BaseArchitecture


class ArchitectureRegistry:
    """Registry that discovers and provides pluggable model architectures."""

    def __init__(self) -> None:
        self._items: dict[str, BaseArchitecture] = {}
        self._discovered = False

    def register(self, arch: BaseArchitecture | type[BaseArchitecture]) -> BaseArchitecture:
        instance = arch() if inspect.isclass(arch) else arch
        if not isinstance(instance, BaseArchitecture):
            raise TypeError(f"Expected BaseArchitecture, got {type(arch)!r}")
        if not instance.key:
            raise ValueError(f"Architecture {type(instance).__name__} must define a non-empty key.")
        existing = self._items.get(instance.key)
        if existing is not None:
            if type(existing) is type(instance):
                return existing
            raise ValueError(
                f"Duplicate architecture key '{instance.key}': "
                f"{type(existing).__name__} vs {type(instance).__name__}"
            )
        self._items[instance.key] = instance
        return instance

    def discover(self, package_name: str = "architectures", package_path: Path | None = None) -> None:
        """Import every non-private module in the package and register its architectures."""
        if package_path is None:
            package_path = Path(__file__).resolve().parent
        for mod_info in sorted(pkgutil.iter_modules([str(package_path)]), key=lambda m: m.name):
            if mod_info.name.startswith("_") or mod_info.name in ("base", "registry"):
                continue
            module = importlib.import_module(f"{package_name}.{mod_info.name}")
            for _, obj in inspect.getmembers(module, inspect.isclass):
                if (
                    obj.__module__ == module.__name__
                    and issubclass(obj, BaseArchitecture)
                    and not inspect.isabstract(obj)
                    and getattr(obj, "key", "")
                ):
                    self.register(obj)
        self._discovered = True

    def ensure_discovered(self) -> None:
        if not self._discovered:
            self.discover()

    def has(self, key: str) -> bool:
        self.ensure_discovered()
        return key in self._items

    def get(self, key: str) -> BaseArchitecture:
        self.ensure_discovered()
        arch = self._items.get(key)
        if arch is None:
            raise ValueError(f"معماری مدل پشتیبانی نمی‌شود: {key}")
        return arch

    def keys(self) -> list[str]:
        return [item.key for item in self.ordered()]

    def ordered(self) -> list[BaseArchitecture]:
        self.ensure_discovered()
        return sorted(self._items.values(), key=lambda item: (item.order, item.label, item.key))

    def default_key(self) -> str:
        items = self.ordered()
        for item in items:
            if item.is_default:
                return item.key
        return items[0].key if items else "small_cnn"

    def fallback_key(self) -> str:
        self.ensure_discovered()
        if "small_cnn" in self._items:
            return "small_cnn"
        return self.default_key()

    def list_metadata(self) -> list[dict[str, Any]]:
        return [item.to_metadata() for item in self.ordered()]

    def as_dict(self) -> dict[str, dict[str, Any]]:
        return {item.key: item.to_metadata() for item in self.ordered()}


_DEFAULT_REGISTRY = ArchitectureRegistry()


def get_registry() -> ArchitectureRegistry:
    _DEFAULT_REGISTRY.ensure_discovered()
    return _DEFAULT_REGISTRY


def register_architecture(cls: type[BaseArchitecture]) -> type[BaseArchitecture]:
    """Decorator to register a BaseArchitecture plugin with the default registry."""
    _DEFAULT_REGISTRY.register(cls)
    return cls
