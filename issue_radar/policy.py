import re
from collections.abc import Mapping

from issue_radar.models import Policy

LEVELS = ("banned", "human-required", "disclose", "mentioned", "none-found")

_LEVEL_PATTERNS: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "banned",
        (
            re.compile(r"\bno ai\s*/?\s*(?:no\s+)?llm\b", re.IGNORECASE),
            re.compile(
                r"\bnever perform (?:issue|pull)[^.]*actions[^.]*on behalf\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:ai|llm)[- ]generated (?:contributions|pull requests|code|prs)\b"
                r"[^.]*(?:not (?:be )?accepted|will be closed|are rejected|prohibited|banned|forbidden)",
                re.IGNORECASE,
            ),
            re.compile(
                r"(?:we\s+)?(?:do not|don['\u2019]t|will not) accept[^.]*\b(?:ai|llm)\b",
                re.IGNORECASE,
            ),
        ),
    ),
    (
        "human-required",
        (
            re.compile(r"\bcertify that i am (?:a )?human\b", re.IGNORECASE),
            re.compile(r"\bautonomous (?:workflows|agents)\b[^.]*\b(?:not|close)\b", re.IGNORECASE),
            re.compile(r"\bnot as unattended contributors\b", re.IGNORECASE),
            re.compile(r"\bmust not use ai to speak\b", re.IGNORECASE),
            re.compile(r"\b(?:do not|don['\u2019]t) let ai speak\b", re.IGNORECASE),
            re.compile(r"\bnot to speak for you\b", re.IGNORECASE),
            re.compile(r"\bnever let an? (?:llm|ai) (?:speak|think) for you\b", re.IGNORECASE),
            re.compile(r"\bwritten in your own (?:voice|words)\b", re.IGNORECASE),
            re.compile(r"\b(?:read|reviewed) and edited by a human\b", re.IGNORECASE),
            re.compile(r"\b(?:does not|do not|don.t) accept\b[^.]*\b(?:vibe cod|ai slop)", re.IGNORECASE),
            re.compile(r"\buse ai to reply to\b", re.IGNORECASE),
            re.compile(r"\bnever have an? agents? (?:create|open|submit)\b", re.IGNORECASE),
            re.compile(
                r"\bai[- ]written (?:issues|pull requests|prs)\b[^.]*\bnot (?:acceptable|accepted|allowed)\b",
                re.IGNORECASE,
            ),
        ),
    ),
    (
        "disclose",
        (
            re.compile(
                r"\bdisclos(?:e|ure)\b[^.]*\b(?:ai|llm|automated tool|agent|model)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b(?:ai|llm)\b[^.]*\bdisclos", re.IGNORECASE),
            re.compile(r"\bai-assisted:", re.IGNORECASE),
            re.compile(
                r"\bai[- ]assisted (?:contributions|pull requests|prs)\b[^.]*\b(?:mention|disclose)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bused ai\b[^.]*\b(?:disclose|describe)\b", re.IGNORECASE),
            re.compile(r"\bdisclose the (?:ai )?tool\b", re.IGNORECASE),
        ),
    ),
    (
        "mentioned",
        (
            re.compile(
                r"\b(?:ai|llm)\b[\s\-/:]+(?:policy|assisted|generated|contributions?|agents?)\b"
                r"|\b(?:policy|assisted|generated|contributions?|agents?)\b[\s\-/:]+(?:ai|llm)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bai slop\b|\bvibe cod(?:e|ed|ing)\b", re.IGNORECASE),
        ),
    ),
)

_LEVEL_RANK = {level: idx for idx, level in enumerate(LEVELS)}


def _match_level(text: str) -> str | None:
    for level, patterns in _LEVEL_PATTERNS:
        if any(pat.search(text) for pat in patterns):
            return level
    return None


def classify(files: Mapping[str, str]) -> Policy:
    best: Policy | None = None
    best_rank = _LEVEL_RANK["none-found"]

    for path, content in files.items():
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            candidates = [line]
            if idx + 1 < len(lines):
                candidates.append(f"{line} {lines[idx + 1]}")
            for candidate in candidates:
                level = _match_level(candidate)
                if level is None:
                    continue
                rank = _LEVEL_RANK[level]
                if rank < best_rank:
                    best_rank = rank
                    best = Policy(level=level, evidence=candidate[:200], source=path)
                    if best_rank == 0:
                        return best
                break

    if best is not None:
        return best
    for path in files:
        if path.rsplit("/", 1)[-1] == "AI_POLICY.md":
            return Policy("mentioned", "The repository has a dedicated AI policy file", path)
    return Policy("none-found", "", "")
