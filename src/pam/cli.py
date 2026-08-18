"""Command-line interface for local administration and governed operations."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Any

from pam.adapters import default_adapter_registry
from pam.agentpack import AgentPack
from pam.compiler import AssetCompiler
from pam.config import PAMConfig
from pam.errors import PAMError
from pam.models import (
    Asset,
    AssetKind,
    AssetStatus,
    Evidence,
    Feedback,
    MemoryKind,
    Scope,
    Sensitivity,
)
from pam.replay import replay_suite_template
from pam.review import write_review_html
from pam.service import PAMService
from pam.store_protocol import DataGovernanceStore, MaintenanceStore, Store


def scope_from_args(args: argparse.Namespace) -> Scope:
    return Scope(
        organization_id=getattr(args, "organization_id", None),
        user_id=getattr(args, "user_id", None),
        project_id=getattr(args, "project_id", None),
        agent_id=getattr(args, "agent_id", None),
        session_id=getattr(args, "session_id", None),
    )


def add_scope_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--organization-id")
    parser.add_argument("--user-id")
    parser.add_argument("--project-id")
    parser.add_argument("--agent-id")
    parser.add_argument("--session-id")


def print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def key_values(items: list[str]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"expected KEY=JSON: {item}")
        key, raw = item.split("=", 1)
        if not key.strip():
            raise ValueError("metadata key must not be empty")
        try:
            values[key.strip()] = json.loads(raw)
        except json.JSONDecodeError:
            values[key.strip()] = raw
    return values


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pam", description="Portable Agent Memory administration CLI"
    )
    parser.add_argument("--home", type=Path, help="Override PAM_HOME for this command")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Create local directories and initialize SQLite")
    config_parser = sub.add_parser("config", help="Validate or print configuration")
    config_sub = config_parser.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("validate", help="Validate config.json without writing")
    config_sub.add_parser("template", help="Print a secure configuration template")
    config_sub.add_parser("show", help="Print the active configuration")
    config_get = config_sub.add_parser("get", help="Read one configuration value")
    config_get.add_argument("key")
    config_set = config_sub.add_parser("set", help="Set one JSON configuration value")
    config_set.add_argument("key")
    config_set.add_argument("value", help="JSON value, or a plain string")
    doctor = sub.add_parser("doctor", help="Check or repair the local PAM installation")
    doctor.add_argument("--repair", action="store_true", help="Rebuild the FTS index safely")
    sub.add_parser("migrate", help="Backup and migrate the local SQLite schema")
    backup = sub.add_parser("backup", help="Create, list, or verify local SQLite backups")
    backup.add_argument("action", nargs="?", choices=["create", "list", "verify"], default="create")
    backup.add_argument("path", nargs="?", type=Path)
    backup.add_argument("--label", default="manual")
    restore = sub.add_parser("restore", help="Restore a verified local SQLite backup")
    restore.add_argument("path", type=Path)
    restore.add_argument("--yes", action="store_true", help="Confirm database replacement")
    restore.add_argument("--actor", default="human-cli")

    remember = sub.add_parser("remember", help="Store an active memory")
    remember.add_argument("content")
    remember.add_argument("--name")
    remember.add_argument("--kind", choices=[kind.value for kind in MemoryKind], default="semantic")
    remember.add_argument("--confidence", type=float, default=0.8)
    remember.add_argument(
        "--sensitivity", choices=[item.value for item in Sensitivity], default="normal"
    )
    remember.add_argument("--source-ref", default="")
    remember.add_argument("--conflict-key")
    add_scope_arguments(remember)

    recall = sub.add_parser("recall", help="Search portable assets")
    recall.add_argument("query")
    recall.add_argument("--kind", action="append", choices=[kind.value for kind in AssetKind])
    recall.add_argument("--limit", type=int, default=10)
    recall.add_argument("--include-candidates", action="store_true")
    recall.add_argument("--include-history", action="store_true")
    recall.add_argument("--as-of", help="ISO-8601 time used for validity filtering")
    recall.add_argument("--explain", action="store_true")
    recall.add_argument(
        "--metadata", action="append", default=[], metavar="KEY=JSON"
    )
    add_scope_arguments(recall)

    revise = sub.add_parser("revise", help="Supersede an active memory and preserve history")
    revise.add_argument("asset_id")
    revise.add_argument("new_content")
    revise.add_argument("--confidence", type=float)
    revise.add_argument("--reason", default="")
    revise.add_argument("--source-ref", default="cli-revision")

    history = sub.add_parser("history", help="Show a memory revision chain")
    history.add_argument("asset_id")

    resolve = sub.add_parser("resolve-conflict", help="Approve a conflict as a revision")
    resolve.add_argument("candidate_id")
    resolve.add_argument("active_id")
    resolve.add_argument("--reason", default="")
    resolve.add_argument("--actor", default="human-cli")

    evidence = sub.add_parser("evidence", help="Show evidence attached to an asset")
    evidence.add_argument("asset_id")
    evidence.add_argument("evidence_id")

    skill_revise = sub.add_parser("skill-revise", help="Create a skill revision candidate")
    skill_revise.add_argument("asset_id")
    skill_revise.add_argument("instructions")
    skill_revise.add_argument("--reason", default="")

    skill_diff = sub.add_parser("skill-diff", help="Show a skill candidate unified diff")
    skill_diff.add_argument("asset_id")

    skill_history = sub.add_parser("skill-history", help="Show a skill revision chain")
    skill_history.add_argument("asset_id")

    skill_rollback = sub.add_parser("skill-rollback", help="Create a rollback candidate")
    skill_rollback.add_argument("active_id")
    skill_rollback.add_argument("historical_id")
    skill_rollback.add_argument("--reason", default="rollback")

    skill_validate = sub.add_parser(
        "skill-validate", help="Run an allowlisted validator for a Skill candidate"
    )
    skill_validate.add_argument("asset_id")
    skill_validate.add_argument("--validator", required=True)
    skill_validate.add_argument("--actor", default="human-cli")

    skill_replay = sub.add_parser("skill-replay", help="Execute or record Skill replay results")
    skill_replay.add_argument("asset_id")
    skill_replay.add_argument("--passed", type=int)
    skill_replay.add_argument("--total", type=int)
    skill_replay.add_argument("--suite")
    skill_replay.add_argument("--file", type=Path, help="Execute a Replay Suite JSON file")
    skill_replay.add_argument("--notes", default="")
    skill_replay.add_argument("--actor", default="human-cli")

    replay_template_parser = sub.add_parser(
        "replay-template", help="Write a Replay Suite JSON template"
    )
    replay_template_parser.add_argument("path", type=Path)

    review = sub.add_parser("review", help="Review one Skill candidate")
    review.add_argument("asset_id")
    review.add_argument("--html", type=Path, help="Write a read-only local HTML review")

    role = sub.add_parser("role", help="Create a role candidate")
    role.add_argument("name")
    role.add_argument("instructions")
    role.add_argument("--description", default="")
    add_scope_arguments(role)

    skill = sub.add_parser("skill", help="Create a skill candidate")
    skill.add_argument("name")
    skill.add_argument("instructions")
    skill.add_argument("--description", default="")
    add_scope_arguments(skill)

    listing = sub.add_parser("list", help="List assets")
    listing.add_argument("--kind", action="append", choices=[kind.value for kind in AssetKind])
    listing.add_argument("--status", action="append", choices=[s.value for s in AssetStatus])
    listing.add_argument("--limit", type=int, default=100)
    add_scope_arguments(listing)

    show = sub.add_parser("show", help="Show one asset")
    show.add_argument("asset_id")

    feedback = sub.add_parser("feedback", help="Record a task outcome and optional trace")
    feedback.add_argument("run_id")
    feedback.add_argument("task_key")
    feedback.add_argument("outcome", choices=["success", "failure", "partial"])
    feedback.add_argument("--score", type=float)
    feedback.add_argument("--notes", default="")
    feedback.add_argument(
        "--step", action="append", default=[], help="Repeat to record ordered trace summaries"
    )
    add_scope_arguments(feedback)

    ingest = sub.add_parser(
        "ingest-trace", help="Normalize a supported agent framework JSON trace"
    )
    ingest.add_argument("framework", choices=default_adapter_registry().names())
    ingest.add_argument("file", type=Path, help="JSON trace file, or - to read standard input")
    ingest.add_argument("run_id")
    ingest.add_argument("task_key")
    ingest.add_argument("--outcome", choices=["success", "failure", "partial"], default="success")
    ingest.add_argument("--score", type=float)
    ingest.add_argument("--notes", default="")
    add_scope_arguments(ingest)

    sub.add_parser("distill", help="Generate reviewable candidates from successful feedback")

    for command, help_text in (
        ("promote", "Approve and activate a role or skill candidate"),
        ("reject", "Reject an asset candidate"),
        ("archive", "Archive an active asset"),
    ):
        transition = sub.add_parser(command, help=help_text)
        transition.add_argument("asset_id")
        transition.add_argument("--actor", default="human-cli")
        if command == "promote":
            transition.add_argument("--validation-override", action="store_true")
            transition.add_argument("--reason", default="")

    forget = sub.add_parser("forget", help="Permanently delete one asset")
    forget.add_argument("asset_id")
    forget.add_argument("--yes", action="store_true", help="Confirm permanent deletion")

    export = sub.add_parser("export", help="Export an integrity-checked AgentPack")
    export.add_argument("path", type=Path)
    export.add_argument("--include-candidates", action="store_true")
    export.add_argument(
        "--no-history", action="store_true", help="Do not include linked memory history"
    )
    export.add_argument("--signing-key", type=Path)
    export.add_argument("--publisher", default="")

    import_parser = sub.add_parser("import", help="Import an AgentPack")
    import_parser.add_argument("path", type=Path)
    import_parser.add_argument(
        "--on-conflict", choices=["reject", "overwrite"], default="reject"
    )
    import_parser.add_argument("--dry-run", action="store_true")

    pack_migrate = sub.add_parser("pack-migrate", help="Migrate an AgentPack to format 1.1")
    pack_migrate.add_argument("source", type=Path)
    pack_migrate.add_argument("destination", type=Path)
    pack_migrate.add_argument("--signing-key", type=Path)
    pack_migrate.add_argument("--publisher", default="")

    keygen = sub.add_parser("keygen", help="Generate local Ed25519 publisher keys")
    keygen.add_argument("--private", required=True, type=Path)
    keygen.add_argument("--public", required=True, type=Path)

    conflicts = sub.add_parser("conflicts", help="List unresolved memory conflicts")
    conflicts.add_argument("--limit", type=int, default=100)
    add_scope_arguments(conflicts)

    audit = sub.add_parser("audit", help="Show audit log entries")
    audit.add_argument("--action")
    audit.add_argument("--limit", type=int, default=100)

    sub.add_parser("stats", help="Show local database statistics")
    embedding_rebuild = sub.add_parser(
        "embedding-rebuild", help="Rebuild the persistent local embedding cache"
    )
    embedding_rebuild.add_argument("--include-history", action="store_true")
    add_scope_arguments(embedding_rebuild)

    gc = sub.add_parser("gc", help="Preview or delete orphan Evidence")
    gc.add_argument("--yes", action="store_true", help="Delete listed orphan Evidence")

    scope_delete = sub.add_parser(
        "scope-delete", help="Preview or delete every asset in one exact Scope"
    )
    add_scope_arguments(scope_delete)
    scope_delete.add_argument("--yes", action="store_true", help="Confirm deletion")
    scope_delete.add_argument("--actor", default="human-cli")

    retention = sub.add_parser("retention", help="Preview or apply configured retention")
    retention.add_argument("--yes", action="store_true", help="Apply configured cleanup")
    retention.add_argument("--actor", default="human-cli")

    batch = sub.add_parser("batch-remember", help="Import Memory records from JSONL")
    batch.add_argument("file", type=Path)
    batch.add_argument("--continue-on-error", action="store_true")

    compile_parser = sub.add_parser("compile", help="Compile active assets for a target")
    compile_parser.add_argument("target", choices=sorted(AssetCompiler.TARGETS))
    compile_parser.add_argument("output", type=Path)
    compile_parser.add_argument(
        "--kind", action="append", choices=[kind.value for kind in AssetKind]
    )
    add_scope_arguments(compile_parser)

    connect = sub.add_parser("connect", help="Print MCP client configuration")
    connect.add_argument("client", choices=["codex", "claude-code", "cursor", "generic"])
    return parser


def run(args: argparse.Namespace) -> int:
    config = PAMConfig.load(args.home)
    if args.command == "config":
        if args.config_command == "validate":
            config.validate()
            print_json({"valid": True, "path": str(config.home / "config.json")})
        elif args.config_command == "template":
            print_json(config.secure_template())
        elif args.config_command == "show":
            print_json(_config_dict(config))
        elif args.config_command == "get":
            print_json({args.key: _config_value(config, args.key)})
        else:
            value = _parse_config_value(args.value)
            updated = _set_config_value(config, args.key, value)
            updated.save()
            print_json({"updated": args.key, "value": _config_value(updated, args.key)})
        return 0
    service = PAMService(config)
    if args.command == "migrate":
        config.initialize()
        print_json(_maintenance_store(service.store).migrate())
        return 0
    if args.command == "backup":
        service.initialize()
        store = _maintenance_store(service.store)
        if args.action == "create":
            path = store.backup(label=args.label)
            print_json(store.verify_backup(path))
        elif args.action == "list":
            print_json(store.list_backups())
        else:
            if args.path is None:
                raise ValueError("backup verify requires PATH")
            print_json(store.verify_backup(args.path))
        return 0
    if args.command == "restore":
        config.initialize()
        if not args.yes:
            print("Refusing database restore without --yes", file=sys.stderr)
            return 2
        print_json(
            _maintenance_store(service.store).restore_backup(
                args.path, actor=args.actor
            )
        )
        return 0
    service.initialize()

    if args.command == "init":
        print(f"PAM initialized at {config.home}")
        return 0
    if args.command == "doctor":
        store = _maintenance_store(service.store)
        repair = None
        if args.repair:
            repair = {"fts_count": store.rebuild_fts()}
        result = {
            "status": "ok",
            "home": str(config.home),
            "database": str(config.database_path),
            "database_exists": config.database_path.exists(),
            "mcp_installed": _mcp_installed(),
            "mcp_note": (
                "ready"
                if _mcp_installed()
                else "Install optional dependency: pip install 'portable-agent-memory[mcp]'"
            ),
            "integrity": store.integrity_report(),
            "repair": repair,
        }
        print_json(result)
        return 0
    if args.command == "remember":
        evidence = Evidence(
            source_type="cli", source_ref=args.source_ref, excerpt=args.content, actor="human-cli"
        )
        asset = service.remember(
            args.content,
            name=args.name,
            memory_kind=MemoryKind(args.kind),
            scope=scope_from_args(args),
            confidence=args.confidence,
            sensitivity=Sensitivity(args.sensitivity),
            evidence=evidence,
            conflict_key=args.conflict_key,
            actor="human-cli",
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "recall":
        kinds = [AssetKind(item) for item in args.kind] if args.kind else None
        results = service.recall(
            args.query,
            kinds=kinds,
            scope=scope_from_args(args),
            limit=args.limit,
            include_candidates=args.include_candidates,
            as_of=args.as_of,
            include_history=args.include_history,
            metadata=key_values(args.metadata),
            explain=args.explain,
        )
        print_json([result.to_dict() for result in results])
        return 0
    if args.command == "revise":
        evidence = Evidence(
            source_type="cli",
            source_ref=args.source_ref,
            excerpt=args.new_content,
            actor="human-cli",
            metadata={"revision_reason": args.reason},
        )
        asset = service.revise_memory(
            args.asset_id,
            args.new_content,
            evidence=evidence,
            confidence=args.confidence,
            reason=args.reason,
            actor="human-cli",
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "history":
        print_json([asset.to_dict() for asset in service.memory_history(args.asset_id)])
        return 0
    if args.command == "resolve-conflict":
        asset = service.resolve_memory_conflict(
            args.candidate_id,
            args.active_id,
            reason=args.reason,
            actor=args.actor,
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "evidence":
        asset = service.store.get_asset(args.asset_id)
        if args.evidence_id not in asset.evidence_ids:
            raise ValueError("evidence is not attached to the selected asset")
        print_json(service.store.get_evidence(args.evidence_id).to_dict())
        return 0
    if args.command == "skill-revise":
        asset = service.revise_skill(
            args.asset_id, args.instructions, reason=args.reason, actor="human-cli"
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "skill-diff":
        print_json(service.skill_diff(args.asset_id))
        return 0
    if args.command == "skill-history":
        print_json([asset.to_dict() for asset in service.skill_history(args.asset_id)])
        return 0
    if args.command == "skill-rollback":
        asset = service.rollback_skill(
            args.active_id,
            args.historical_id,
            reason=args.reason,
            actor="human-cli",
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "skill-validate":
        print_json(
            service.validate_skill(
                args.asset_id, args.validator, actor=args.actor
            ).to_dict()
        )
        return 0
    if args.command == "skill-replay":
        if args.file is not None:
            if args.passed is not None or args.total is not None:
                raise ValueError("--file cannot be combined with --passed or --total")
            asset = service.execute_skill_replay(
                args.asset_id, args.file, actor=args.actor
            )
        else:
            if args.passed is None or args.total is None or not args.suite:
                raise ValueError(
                    "skill-replay requires --file, or --passed/--total/--suite"
                )
            asset = service.record_skill_replay(
                args.asset_id,
                passed=args.passed,
                total=args.total,
                suite=args.suite,
                notes=args.notes,
                actor=args.actor,
            )
        print_json(asset.to_dict())
        return 0
    if args.command == "replay-template":
        path = args.path.resolve()
        try:
            path.relative_to(config.project_path.resolve())
        except ValueError as error:
            raise ValueError("replay template path must stay inside project_path") from error
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                replay_suite_template(str(Path(sys.executable).resolve())),
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print_json({"created": str(path)})
        return 0
    if args.command == "review":
        result = service.review_skill(args.asset_id)
        if args.html:
            path = write_review_html(result, args.html)
            print_json({"review": result, "html": str(path)})
        else:
            print_json(result)
        return 0
    if args.command == "role":
        asset = service.create_role(
            args.name,
            args.instructions,
            description=args.description,
            scope=scope_from_args(args),
            actor="human-cli",
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "skill":
        asset = service.create_skill(
            args.name,
            args.instructions,
            description=args.description,
            scope=scope_from_args(args),
            actor="human-cli",
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "list":
        kinds = [AssetKind(item) for item in args.kind] if args.kind else None
        statuses = [AssetStatus(item) for item in args.status] if args.status else None
        assets = service.store.list_assets(
            kinds=kinds, statuses=statuses, scope=scope_from_args(args), limit=args.limit
        )
        print_json([asset.to_dict() for asset in assets])
        return 0
    if args.command == "show":
        print_json(service.store.get_asset(args.asset_id).to_dict())
        return 0
    if args.command == "feedback":
        item = service.feedback(
            Feedback(
                run_id=args.run_id,
                task_key=args.task_key,
                outcome=args.outcome,
                score=args.score,
                notes=args.notes,
                scope=scope_from_args(args),
                trace=tuple({"summary": step} for step in args.step),
            )
        )
        print_json(item.to_dict())
        return 0
    if args.command == "ingest-trace":
        trace_text = (
            sys.stdin.read()
            if str(args.file) == "-"
            else args.file.read_text(encoding="utf-8")
        )
        item = default_adapter_registry().get(args.framework).to_feedback(
            trace_text,
            scope=scope_from_args(args),
            run_id=args.run_id,
            task_key=args.task_key,
            outcome=args.outcome,
            score=args.score,
            notes=args.notes,
        )
        print_json(service.feedback(item).to_dict())
        return 0
    if args.command == "distill":
        print_json([asset.to_dict() for asset in service.distill_candidates()])
        return 0
    if args.command in {"promote", "reject", "archive"}:
        status = {
            "promote": AssetStatus.ACTIVE,
            "reject": AssetStatus.REJECTED,
            "archive": AssetStatus.ARCHIVED,
        }[args.command]
        asset = service.transition(
            args.asset_id,
            status,
            approved=args.command == "promote",
            actor=args.actor,
            validation_override=getattr(args, "validation_override", False),
            override_reason=getattr(args, "reason", ""),
        )
        print_json(asset.to_dict())
        return 0
    if args.command == "forget":
        if not args.yes:
            print("Refusing permanent deletion without --yes", file=sys.stderr)
            return 2
        service.forget(args.asset_id, actor="human-cli")
        print_json({"deleted": args.asset_id})
        return 0
    if args.command == "export":
        path = _agentpack(config, service).export(
            args.path,
            include_candidates=args.include_candidates,
            include_history=not args.no_history,
            signing_key=args.signing_key,
            publisher=args.publisher,
        )
        print_json({"exported": str(path)})
        return 0
    if args.command == "import":
        if args.dry_run:
            print_json(_agentpack(config, service).preview(args.path))
            return 0
        imported = _agentpack(config, service).import_pack(
            args.path, on_conflict=args.on_conflict
        )
        print_json({"imported": len(imported), "asset_ids": [asset.id for asset in imported]})
        return 0
    if args.command == "pack-migrate":
        path = _agentpack(config, service).migrate_pack(
            args.source,
            args.destination,
            signing_key=args.signing_key,
            publisher=args.publisher,
        )
        print_json({"migrated": str(path), "format": "1.1"})
        return 0
    if args.command == "keygen":
        from pam.signing import generate_keypair

        private, public = generate_keypair(args.private, args.public)
        print_json({"private_key": str(private), "public_key": str(public)})
        return 0
    if args.command == "conflicts":
        assets = service.conflicts(scope=scope_from_args(args), limit=args.limit)
        print_json([asset.to_dict() for asset in assets])
        return 0
    if args.command == "audit":
        print_json(service.store.list_audit(action=args.action, limit=args.limit))
        return 0
    if args.command == "stats":
        print_json(service.store.stats())
        return 0
    if args.command == "embedding-rebuild":
        print_json(
            service.rebuild_embeddings(
                scope=scope_from_args(args), include_history=args.include_history
            )
        )
        return 0
    if args.command == "gc":
        orphaned = service.store.orphan_evidence()
        deleted = service.store.delete_orphan_evidence(actor="human-cli") if args.yes else []
        print_json({"orphan_evidence": orphaned, "deleted": deleted, "dry_run": not args.yes})
        return 0
    if args.command == "scope-delete":
        result = _governance_store(service.store).scope_delete(
            scope_from_args(args), apply=args.yes, actor=args.actor
        )
        result["dry_run"] = not args.yes
        print_json(result)
        return 0
    if args.command == "retention":
        result = service.retention(apply=args.yes, actor=args.actor)
        result["dry_run"] = not args.yes
        print_json(result)
        return 0
    if args.command == "batch-remember":
        created: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        for number, line in enumerate(args.file.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError("JSONL record must be an object")
                asset = service.remember(
                    str(item["content"]),
                    name=item.get("name"),
                    memory_kind=MemoryKind(item.get("memory_kind", "semantic")),
                    scope=Scope.from_dict(item.get("scope")),
                    confidence=float(item.get("confidence", 0.8)),
                    sensitivity=Sensitivity(item.get("sensitivity", "normal")),
                    conflict_key=item.get("conflict_key"),
                    metadata=item.get("metadata"),
                    actor="batch-cli",
                )
                created.append(asset.to_dict())
            except (KeyError, TypeError, ValueError) as error:
                errors.append({"line": number, "error": str(error)})
                if not args.continue_on_error:
                    raise ValueError(f"batch import failed at line {number}: {error}") from error
        print_json({"created": created, "errors": errors})
        return 0
    if args.command == "compile":
        kinds = [AssetKind(item) for item in args.kind] if args.kind else None
        assets = _list_all_assets(
            service.store,
            kinds=kinds,
            statuses=[AssetStatus.ACTIVE],
            scope=scope_from_args(args),
        )
        written = AssetCompiler().compile(assets, args.target).write_to(args.output)
        print_json({"target": args.target, "written": [str(path) for path in written]})
        return 0
    if args.command == "connect":
        print_json(_mcp_config(config, args.client))
        return 0
    raise RuntimeError(f"unhandled command: {args.command}")


def _mcp_installed() -> bool:
    for module_name in ("mcp.server.fastmcp", "mcp.server.mcpserver"):
        try:
            if importlib.util.find_spec(module_name) is not None:
                return True
        except (ImportError, ModuleNotFoundError, AttributeError):
            continue
    return False


def _config_dict(config: PAMConfig) -> dict[str, Any]:
    value = asdict(config)
    return {
        key: str(item) if isinstance(item, Path) else item
        for key, item in value.items()
    }


def _config_value(config: PAMConfig, key: str) -> Any:
    known = {item.name for item in fields(PAMConfig)}
    if key not in known:
        raise ValueError(f"unknown config key: {key}")
    value = getattr(config, key)
    return str(value) if isinstance(value, Path) else value


def _parse_config_value(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _set_config_value(config: PAMConfig, key: str, value: Any) -> PAMConfig:
    known = {item.name for item in fields(PAMConfig)}
    if key not in known or key == "home":
        raise ValueError(f"unknown or read-only config key: {key}")
    current = getattr(config, key)
    if isinstance(current, Path):
        if not isinstance(value, str):
            raise ValueError(f"{key} requires a string path")
        candidate = Path(value).expanduser()
        value = (
            (config.home / candidate).resolve()
            if not candidate.is_absolute()
            else candidate.resolve()
        )
    updated = replace(config, **{key: value})
    updated.validate()
    return updated


def _agentpack(config: PAMConfig, service: PAMService) -> AgentPack:
    trusted_key = None
    if config.agentpack_trusted_public_key:
        candidate = Path(config.agentpack_trusted_public_key).expanduser()
        trusted_key = candidate if candidate.is_absolute() else config.home / candidate
    return AgentPack(
        service.store,
        max_files=config.agentpack_max_files,
        max_file_size=config.agentpack_max_file_size,
        max_total_size=config.agentpack_max_total_size,
        max_compression_ratio=config.agentpack_max_compression_ratio,
        temporary_path=config.home / ".tmp",
        trusted_public_key=trusted_key,
        require_signature=config.agentpack_require_signature,
    )


def _maintenance_store(store: Store) -> MaintenanceStore:
    if not isinstance(store, MaintenanceStore):
        raise NotImplementedError("the configured Store does not support maintenance")
    return store


def _list_all_assets(
    store: Store,
    *,
    kinds: list[AssetKind] | None = None,
    statuses: list[AssetStatus] | None = None,
    scope: Scope | None = None,
) -> list[Asset]:
    assets: list[Asset] = []
    offset = 0
    page_size = 1000
    while True:
        page = store.list_assets(
            kinds=kinds,
            statuses=statuses,
            scope=scope,
            limit=page_size,
            offset=offset,
        )
        assets.extend(page)
        if len(page) < page_size:
            return assets
        offset += len(page)


def _governance_store(store: Store) -> DataGovernanceStore:
    if not isinstance(store, DataGovernanceStore):
        raise NotImplementedError("the configured Store does not support data governance")
    return store


def _mcp_config(config: PAMConfig, client: str) -> dict[str, Any]:
    local_executable = Path(sys.executable).with_name("pam-mcp.exe")
    command = str(local_executable) if local_executable.exists() else "pam-mcp"
    server = {
        "command": command,
        "args": [],
        "env": {"PAM_HOME": str(config.home)},
    }
    if client == "claude-code":
        return {
            "client": "claude-code",
            "command": "claude",
            "arguments": [
                "mcp", "add", "--transport", "stdio", "--env",
                f"PAM_HOME={config.home}", "pam", "--", command,
            ],
            "mcpServers": {"pam": server},
        }
    if client == "codex":
        return {
            "client": "codex",
            "toml": {
                "mcp_servers.pam": {
                    "command": command,
                    "args": [],
                    "env": {"PAM_HOME": str(config.home)},
                }
            },
            "mcpServers": {"pam": server},
        }
    return {"client": client, "mcpServers": {"pam": server}}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        return run(parser.parse_args(argv))
    except (PAMError, ValueError, OSError, NotImplementedError) as error:
        print(f"pam: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
