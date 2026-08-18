"""Compile canonical assets into target-agent consumable representations."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pam.models import Asset, AssetKind, AssetStatus


@dataclass(frozen=True, slots=True)
class Compilation:
    target: str
    files: dict[str, str]

    def write_to(self, output: str | Path, *, manage_manifest: bool = True) -> list[Path]:
        root = Path(output)
        root.mkdir(parents=True, exist_ok=True)
        manifest_path = root / ".pam-generated.json"
        if manage_manifest and manifest_path.is_file():
            try:
                previous = json.loads(manifest_path.read_text(encoding="utf-8"))
                current_files = set(self.files)
                for relative in previous.get("files", []):
                    if not isinstance(relative, str) or relative in current_files:
                        continue
                    stale = (root / relative).resolve()
                    try:
                        stale.relative_to(root.resolve())
                    except ValueError:
                        continue
                    if stale.is_file():
                        stale.unlink()
            except (OSError, TypeError, ValueError):
                pass
        written: list[Path] = []
        for relative, content in self.files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            written.append(path)
        if manage_manifest:
            manifest_path.write_text(
                json.dumps(
                    {"version": 1, "target": self.target, "files": sorted(self.files)},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        return written


class AssetCompiler:
    TARGETS = {"agent-skills", "prompt", "openai-agents", "langgraph"}

    def compile(self, assets: list[Asset], target: str) -> Compilation:
        if target not in self.TARGETS:
            raise ValueError(f"unsupported target: {target}")
        active = [asset for asset in assets if asset.status is AssetStatus.ACTIVE]
        if target == "agent-skills":
            return self._agent_skills(active)
        if target == "prompt":
            return Compilation(target, {"context.md": self._context(active)})
        if target == "openai-agents":
            return self._openai_agents(active)
        return self._langgraph(active)

    def _agent_skills(self, assets: list[Asset]) -> Compilation:
        files: dict[str, str] = {}
        slugs: dict[str, str] = {}
        for asset in assets:
            if asset.kind is not AssetKind.SKILL:
                continue
            slug = self._slug(asset.name)
            previous = slugs.get(slug)
            if previous is not None:
                raise ValueError(
                    f"Skill names collide after slugification: {previous!r} and {asset.name!r}"
                )
            slugs[slug] = asset.name
            description = asset.description.replace("\n", " ").strip() or f"Portable skill: {slug}"
            files[f"skills/{slug}/SKILL.md"] = (
                "---\n"
                f"name: {slug}\n"
                f"description: {json.dumps(description, ensure_ascii=False)}\n"
                "---\n\n"
                f"{asset.content.rstrip()}\n\n"
                "## Provenance\n\n"
                f"- PAM asset: `{asset.id}`\n"
                f"- Version: `{asset.version}`\n"
                f"- Confidence: `{asset.confidence:.2f}`\n"
            )
        return Compilation("agent-skills", files)

    def _openai_agents(self, assets: list[Asset]) -> Compilation:
        instructions = self._context(assets)
        data = {
            "instructions": instructions,
            "skills": [asset.to_dict() for asset in assets if asset.kind is AssetKind.SKILL],
            "source": "portable-agent-memory",
        }
        example = '''"""Generated PAM integration example for OpenAI Agents SDK."""
from agents import Agent, Runner
from pathlib import Path

instructions = Path(__file__).with_name("agent_context.md").read_text(encoding="utf-8")
agent = Agent(name="PAM-enabled assistant", instructions=instructions)
result = Runner.run_sync(agent, "Continue the task using the supplied portable assets.")
print(result.final_output)
'''
        return Compilation(
            "openai-agents",
            {
                "agent_context.md": instructions,
                "assets.json": json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                "example.py": example,
            },
        )

    def _langgraph(self, assets: list[Asset]) -> Compilation:
        instructions = self._context(assets)
        example = '''"""Generated PAM integration example for LangGraph."""
from pathlib import Path
from langgraph.prebuilt import create_react_agent

instructions = Path(__file__).with_name("agent_context.md").read_text(encoding="utf-8")
agent = create_react_agent("openai:gpt-5-mini", tools=[], prompt=instructions)
result = agent.invoke({"messages": [{"role": "user", "content": "Continue the task."}]})
print(result["messages"][-1].content)
'''
        return Compilation(
            "langgraph",
            {
                "agent_context.md": instructions,
                "assets.json": json.dumps(
                    [asset.to_dict() for asset in assets], ensure_ascii=False, indent=2
                )
                + "\n",
                "example.py": example,
            },
        )

    @staticmethod
    def _context(assets: list[Asset]) -> str:
        sections: list[str] = ["# Portable Agent Context"]
        headings = {
            AssetKind.ROLE: "Roles",
            AssetKind.MEMORY: "Relevant memories",
            AssetKind.SKILL: "Available skills",
        }
        for kind in (AssetKind.ROLE, AssetKind.MEMORY, AssetKind.SKILL):
            selected = [asset for asset in assets if asset.kind is kind]
            if not selected:
                continue
            sections.append(f"\n## {headings[kind]}")
            for asset in selected:
                sections.append(
                    f"\n### {asset.name}\n\n{asset.content.rstrip()}\n"
                    f"\n_Source: {asset.id} v{asset.version}; confidence {asset.confidence:.2f}_"
                )
        return "\n".join(sections).rstrip() + "\n"

    @staticmethod
    def _slug(name: str) -> str:
        value = re.sub(r"[^a-zA-Z0-9]+", "-", name.lower()).strip("-")
        return value or "pam-skill"
