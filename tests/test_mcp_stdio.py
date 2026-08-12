from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path


def compatible_mcp_installed() -> bool:
    for module_name in ("mcp.server.fastmcp", "mcp.server.mcpserver"):
        try:
            if importlib.util.find_spec(module_name) is not None:
                return True
        except (ImportError, ModuleNotFoundError, AttributeError):
            continue
    return False


@unittest.skipUnless(compatible_mcp_installed(), "compatible MCP SDK is not installed")
class MCPStdioTests(unittest.TestCase):
    def test_stdio_handshake_lists_tools_and_calls_recall(self) -> None:
        import anyio
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        async def exercise_server(home: Path) -> None:
            project = Path(__file__).resolve().parents[1]
            environment = {
                "PAM_HOME": str(home),
                "PYTHONPATH": str(project / "src"),
            }
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "pam.mcp_server"],
                env=environment,
                cwd=project,
            )
            async with stdio_client(parameters) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = {tool.name for tool in tools.tools}
                    self.assertEqual(
                        names,
                        {
                            "pam_recall",
                            "pam_remember",
                            "pam_revise_memory",
                            "pam_memory_history",
                            "pam_get_asset",
                            "pam_get_evidence",
                            "pam_get_role",
                            "pam_get_skill",
                            "pam_feedback",
                            "pam_ingest_trace",
                        },
                    )
                    result = await session.call_tool("pam_recall", {"query": "nothing"})
                    is_error = getattr(result, "is_error", getattr(result, "isError", False))
                    self.assertFalse(is_error)
                    prompts = await session.list_prompts()
                    self.assertIn("pam_context", {item.name for item in prompts.prompts})

        with tempfile.TemporaryDirectory() as directory:
            old_home = os.environ.get("PAM_HOME")
            try:
                anyio.run(exercise_server, Path(directory) / ".pam")
            finally:
                if old_home is None:
                    os.environ.pop("PAM_HOME", None)
                else:
                    os.environ["PAM_HOME"] = old_home


if __name__ == "__main__":
    unittest.main()
