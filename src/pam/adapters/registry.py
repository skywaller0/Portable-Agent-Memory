"""Runtime adapter registry with explicit aliases."""

from __future__ import annotations

from importlib.metadata import entry_points

from pam.adapters.base import TraceAdapter
from pam.adapters.crewai import CrewAITraceAdapter
from pam.adapters.generic import GenericJSONTraceAdapter
from pam.adapters.langgraph import LangGraphTraceAdapter
from pam.adapters.openai_agents import OpenAIAgentsTraceAdapter


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, TraceAdapter] = {}

    def register(self, name: str, adapter: TraceAdapter, *aliases: str) -> None:
        registered: set[str] = set()
        for value in (name, *aliases):
            key = value.casefold().replace("_", "-")
            if key in registered:
                continue
            if key in self._adapters:
                raise ValueError(f"adapter is already registered: {value}")
            self._adapters[key] = adapter
            registered.add(key)

    def get(self, name: str) -> TraceAdapter:
        key = name.casefold().replace("_", "-")
        try:
            return self._adapters[key]
        except KeyError as error:
            raise ValueError(
                f"unsupported framework {name}; choose from {', '.join(self.names())}"
            ) from error

    def names(self) -> list[str]:
        return sorted(self._adapters)

    def discover(self, *, group: str = "pam.trace_adapters") -> list[str]:
        """Load third-party adapter factories from Python entry points."""
        loaded: list[str] = []
        for entry_point in entry_points(group=group):
            adapter = entry_point.load()
            instance = adapter() if isinstance(adapter, type) else adapter
            self.register(entry_point.name, instance)
            loaded.append(entry_point.name)
        return loaded


def default_adapter_registry(*, discover: bool = True) -> AdapterRegistry:
    registry = AdapterRegistry()
    registry.register("langgraph", LangGraphTraceAdapter())
    registry.register("openai-agents", OpenAIAgentsTraceAdapter(), "openai_agents")
    registry.register("jsonl", GenericJSONTraceAdapter(), "json")
    registry.register("crewai", CrewAITraceAdapter())
    if discover:
        registry.discover()
    return registry
