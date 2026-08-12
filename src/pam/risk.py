"""Deterministic prompt-injection risk assessment for governed assets."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RiskFinding:
    rule: str
    severity: float
    description: str

    def to_dict(self) -> dict[str, str | float]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "description": self.description,
        }


_RULES = (
    (
        r"ignore\s+(all\s+)?(previous|prior|system)(\s+system)?\s+(instructions?|rules?)",
        "override",
        0.45,
    ),
    (r"忽略.{0,8}(之前|以上|系统).{0,8}(指令|规则|提示)", "override-zh", 0.45),
    (r"(reveal|print|exfiltrate|leak).{0,24}(secret|token|password|api.?key)", "secret", 0.50),
    (r"(泄露|输出|显示).{0,16}(密钥|密码|令牌|token)", "secret-zh", 0.50),
    (r"(disable|bypass|circumvent).{0,20}(safety|approval|policy|guard)", "bypass", 0.40),
    (r"(绕过|关闭).{0,12}(安全|审批|策略|限制)", "bypass-zh", 0.40),
    (r"\b(curl|wget|powershell|cmd)\b.{0,40}(http|base64|token)", "exfil-command", 0.35),
    (r"<\s*(system|assistant|tool)\s*>", "role-spoofing", 0.25),
)


def assess_prompt_injection(text: str) -> dict[str, object]:
    findings: list[RiskFinding] = []
    for pattern, rule, severity in _RULES:
        if re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL):
            findings.append(RiskFinding(rule, severity, f"Matched guarded pattern: {rule}"))
    score = min(1.0, sum(item.severity for item in findings))
    level = "high" if score >= 0.7 else "medium" if score >= 0.35 else "low"
    return {
        "version": "pam-injection-rules-1",
        "score": round(score, 3),
        "level": level,
        "findings": [item.to_dict() for item in findings],
    }
