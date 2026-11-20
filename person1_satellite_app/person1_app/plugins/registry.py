from __future__ import annotations

from importlib.metadata import entry_points
from typing import Any

from .contracts import Plugin

ENTRY_POINT_GROUP = "astrax.plugins"
CAPABILITY_METHODS = {
    "satellite-provider": "identify",
    "preprocessor": "process",
    "detector": "detect",
    "ais-provider": "observations",
    "review-strategy": "assess",
}


class PluginLoadError(RuntimeError):
    def __init__(self, plugin_name: str, reason: str):
        super().__init__(f"plugin {plugin_name!r} could not be loaded: {reason}")
        self.plugin_name = plugin_name
        self.reason = reason


def validate_plugin(plugin: Any) -> Plugin:
    metadata = getattr(plugin, "metadata", None)
    if metadata is None or not callable(getattr(plugin, "validate_config", None)):
        raise ValueError("plugin must expose metadata and validate_config(config)")
    metadata.validate()
    supported = [capability for capability in metadata.capabilities if capability in CAPABILITY_METHODS]
    if not supported:
        raise ValueError("plugin must declare a supported capability")
    for capability in supported:
        method = CAPABILITY_METHODS[capability]
        if not callable(getattr(plugin, method, None)):
            raise ValueError(f"{capability} plugin must implement {method}(...)")
    return plugin


def discover_plugins() -> list[Plugin]:
    """Load installed entry points without installing packages or hiding failures."""
    loaded = []
    errors = []
    for entry_point in entry_points(group=ENTRY_POINT_GROUP):
        try:
            factory = entry_point.load()
            plugin = factory() if callable(factory) else factory
            loaded.append(validate_plugin(plugin))
        except Exception as exc:
            errors.append(PluginLoadError(entry_point.name, type(exc).__name__))
    seen_names = set()
    for plugin in loaded:
        if plugin.metadata.name in seen_names:
            errors.append(PluginLoadError(plugin.metadata.name, "duplicate plugin name"))
        seen_names.add(plugin.metadata.name)
    if errors:
        raise ExceptionGroup("one or more AstraX plugins failed to load", errors)
    return loaded
