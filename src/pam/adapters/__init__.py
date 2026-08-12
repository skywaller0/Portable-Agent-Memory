"""Framework adapter contracts and reference adapters."""

from pam.adapters.base import TraceAdapter, normalize_messages, render_recall_context
from pam.adapters.crewai import CrewAIAdapter, CrewAITraceAdapter
from pam.adapters.generic import GenericJSONTraceAdapter
from pam.adapters.langgraph import LangGraphAdapter, LangGraphTraceAdapter
from pam.adapters.openai_agents import OpenAIAgentsAdapter, OpenAIAgentsTraceAdapter
from pam.adapters.registry import AdapterRegistry, default_adapter_registry

__all__ = [
    "AdapterRegistry",
    "CrewAIAdapter",
    "CrewAITraceAdapter",
    "GenericJSONTraceAdapter",
    "LangGraphAdapter",
    "LangGraphTraceAdapter",
    "OpenAIAgentsAdapter",
    "OpenAIAgentsTraceAdapter",
    "TraceAdapter",
    "default_adapter_registry",
    "normalize_messages",
    "render_recall_context",
]
