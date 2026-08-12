"""Local, read-only HTML review artifact generation."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def write_review_html(review: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    asset = review["asset"]
    content = html.escape(str(asset["content"]))
    diff = html.escape(str(review.get("diff") or "No revision diff."))
    details = html.escape(json.dumps(review, ensure_ascii=False, indent=2))
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PAM review — {html.escape(str(asset['name']))}</title>
<style>
body{{font:16px/1.5 system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#18212f}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:1rem}}
section{{border:1px solid #ccd3dc;border-radius:8px;padding:1rem}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7fa;padding:1rem;border-radius:6px}}
.warning{{color:#8b2e16}}@media(max-width:760px){{.grid{{grid-template-columns:1fr}}}}
</style></head><body>
<h1>PAM Skill Review</h1><p class="warning">Read-only artifact. Promotion remains a CLI action.</p>
<div class="grid"><section><h2>Candidate</h2>
<p><b>{html.escape(str(asset['name']))}</b></p><pre>{content}</pre></section>
<section><h2>Diff</h2><pre>{diff}</pre></section></div>
<section><h2>Validation, replay, risk and evidence</h2><pre>{details}</pre></section>
</body></html>"""
    path.write_text(document, encoding="utf-8")
    return path
