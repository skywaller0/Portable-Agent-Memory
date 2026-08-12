"""FastMCP registration for PAM's transport-independent handlers."""

from __future__ import annotations

from importlib import import_module
from typing import Any

from pam.config import PAMConfig
from pam.mcp_api import MCPHandlers
from pam.service import PAMService


def _handlers() -> MCPHandlers:
    service = PAMService(PAMConfig.load())
    service.initialize()
    return MCPHandlers(service)


def create_server() -> Any:
    server_class: Any | None = None
    import_error: Exception | None = None
    for module_name, class_name in (
        ("mcp.server.fastmcp", "FastMCP"),
        ("mcp.server.mcpserver", "MCPServer"),
    ):
        try:
            server_class = getattr(import_module(module_name), class_name)
            break
        except (ImportError, AttributeError) as error:
            import_error = error
    if server_class is None:
        raise RuntimeError(
            "A compatible MCP Python SDK is required. Install or update it with: "
            "pip install 'portable-agent-memory[mcp]'"
        ) from import_error

    handlers = _handlers()
    mcp = server_class(
        "Portable Agent Memory",
        instructions=(
            "Recall portable memories, roles, and skills before relevant tasks. "
            "Write durable memories only with a non-empty scope. Use revise_memory "
            "when a fact changes. Ingest supported agent framework traces after a "
            "run. Role/skill promotion, deletion, and export remain human CLI actions."
        ),
    )

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_recall(
        query: str,
        types: list[str] | None = None,
        scope: dict[str, Any] | None = None,
        limit: int = 10,
        as_of: str | None = None,
        include_history: bool = False,
        include_evidence: bool = False,
        metadata: dict[str, Any] | None = None,
        explain: bool = False,
    ) -> list[dict[str, Any]]:
        """Recall current or historical Memory, Role, and Skill assets."""
        return handlers.recall(
            query,
            types,
            scope,
            limit,
            as_of,
            include_history,
            include_evidence,
            metadata,
            explain,
        )

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_remember(
        content: str,
        memory_type: str = "semantic",
        scope: dict[str, Any] | None = None,
        confidence: float = 0.7,
        source_ref: str = "mcp",
        source_metadata: dict[str, Any] | None = None,
        conflict_key: str | None = None,
    ) -> dict[str, Any]:
        """Idempotently remember a scoped fact and merge duplicate evidence."""
        return handlers.remember(
            content,
            memory_type,
            scope,
            confidence,
            source_ref,
            source_metadata,
            conflict_key,
        )

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_revise_memory(
        asset_id: str,
        new_content: str,
        scope: dict[str, Any],
        reason: str = "",
        confidence: float | None = None,
        source_ref: str = "mcp-revision",
    ) -> dict[str, Any]:
        """Supersede an active memory while preserving its history."""
        return handlers.revise_memory(
            asset_id, new_content, scope, reason, confidence, source_ref
        )

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_memory_history(
        asset_id: str,
        scope: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Return a memory supersession chain from oldest to newest."""
        return handlers.memory_history(asset_id, scope)

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_get_asset(
        asset_id: str,
        scope: dict[str, Any],
    ) -> dict[str, Any]:
        """Read one asset only when its exact non-empty scope is supplied."""
        return handlers.get_asset(asset_id, scope)

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_get_evidence(
        asset_id: str,
        evidence_id: str,
        scope: dict[str, Any],
    ) -> dict[str, Any]:
        """Read evidence attached to an asset after an exact scope check."""
        return handlers.get_evidence(asset_id, evidence_id, scope)

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_get_role(
        query: str,
        scope: dict[str, Any] | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        """Retrieve active roles matching the current task."""
        return handlers.recall(query, ["role"], scope, limit)

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_get_skill(
        query: str,
        scope: dict[str, Any] | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        """Retrieve active, human-approved skills matching the current task."""
        return handlers.recall(query, ["skill"], scope, limit)

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_feedback(
        run_id: str,
        task_key: str,
        outcome: str,
        score: float | None = None,
        notes: str = "",
        trace: list[dict[str, Any]] | None = None,
        scope: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record a manually normalized task outcome and trace."""
        return handlers.feedback(run_id, task_key, outcome, score, notes, trace, scope)

    @mcp.tool()  # type: ignore[untyped-decorator]
    def pam_ingest_trace(
        framework: str,
        trace: dict[str, Any] | list[Any] | str,
        run_id: str,
        task_key: str,
        outcome: str = "success",
        score: float | None = None,
        notes: str = "",
        scope: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Normalize a LangGraph, OpenAI Agents, JSON, or JSONL trace."""
        return handlers.ingest_trace(
            framework, trace, run_id, task_key, outcome, score, notes, scope
        )

    prompt = getattr(mcp, "prompt", None)
    if callable(prompt):

        @prompt()  # type: ignore[untyped-decorator]
        def pam_context(
            task: str,
            project_id: str | None = None,
            user_id: str | None = None,
            agent_id: str | None = None,
            limit: int = 10,
        ) -> str:
            """Build governed portable context for a task."""
            scope = {
                key: value
                for key, value in {
                    "project_id": project_id,
                    "user_id": user_id,
                    "agent_id": agent_id,
                }.items()
                if value is not None
            }
            return handlers.prompt_context(task, scope, limit)

    return mcp


def main() -> None:
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
