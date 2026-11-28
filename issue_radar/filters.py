import re
import statistics
from datetime import datetime, timedelta

from issue_radar.models import Filters, Issue, Pick, Policy, Repo, RepoHealth
from issue_radar.policy import classify

_INTERNAL_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})

CLAIM_RE = re.compile(
    r"(?:"
    r"\bi(?:\s+(?:am|will|can)|['\u2019]m|['\u2019]ll)\s+"
    r"(?:taking|working\s+on|open\s+a\s+pr|take)\b"
    r"|\bi(?:\s+would|['\u2019]d)\s+like\s+to\s+(?:take|work|fix|pick)\b"
    r"|\bi\s*(?:would|.d)\s+love\s+to\s+(?:take|work|fix|put\s+together)\b"
    r"|\bpicking\s+(?:this|it)\s+up\b"
    r"|\bcan\s+i\s+(?:take|work)\b"
    r"|\bassign\s+(?:this|it)\s+to\s+me\b"
    r"|^\s*/(?:take|assign|attempt|try)(?:\s|$)"
    r"|^\s*take\s*$"
    r")",
    re.IGNORECASE | re.MULTILINE,
)

AUTHOR_FIX_RE = re.compile(
    r"(?:"
    r"\bi(?:\s+(?:can|will|would\s+like\s+to|am\s+willing\s+to)|['\u2019]ll)\s+"
    r"(?:submit|open|send|provide|raise)\s+(?:a\s+)?(?:pr|pull\s+request|fix)\b"
    r"|\[x\]\s+i\s+volunteer\b"
    r")",
    re.IGNORECASE,
)


def is_claimed(issue: Issue) -> bool:
    return any(CLAIM_RE.search(comment) for comment in issue.comments)


def author_may_fix(issue: Issue) -> bool:
    return bool(AUTHOR_FIX_RE.search(issue.body))


def repo_health(repo: Repo, now: datetime, window_days: int = 30) -> RepoHealth:
    cutoff = now - timedelta(days=window_days)
    external = [
        pr
        for pr in repo.merged_prs
        if pr.merged_at >= cutoff
        and pr.author_association not in _INTERNAL_ASSOCIATIONS
        and pr.author_type == "User"
    ]
    external_authors = len({pr.author for pr in external})
    if not external:
        return RepoHealth(external_authors=0, median_merge_days=None)
    durations = [(pr.merged_at - pr.created_at).total_seconds() / 86400.0 for pr in external]
    return RepoHealth(
        external_authors=external_authors,
        median_merge_days=round(statistics.median(durations), 1),
    )


def rejection_reason(issue: Issue, filters: Filters, now: datetime) -> str | None:
    if issue.assignees > 0:
        return "assigned"
    if issue.has_linked_pr:
        return "linked pull request"
    if is_claimed(issue):
        return "claimed"
    if issue.comment_count > filters.max_comments:
        return "too many comments"
    if (now - issue.created_at) > timedelta(days=filters.max_age_days):
        return "too old"
    if len(issue.body.strip()) < filters.min_body_chars:
        return "description too short"
    return None


def score(
    issue: Issue,
    policy: Policy,
    health: RepoHealth,
    now: datetime,
) -> tuple[int, tuple[str, ...]]:
    total = 50
    reasons: list[str] = []
    lower_labels = [label.lower() for label in issue.labels]

    if any("good first" in label for label in lower_labels):
        total += 20
        reasons.append("good first issue")
    if any("help wanted" in label for label in lower_labels):
        total += 15
        reasons.append("help wanted")
    if any("bug" in label for label in lower_labels):
        total += 10
        reasons.append("bug label")

    age = now - issue.created_at
    if age <= timedelta(days=3):
        total += 10
        reasons.append("opened within 3d")
    elif age <= timedelta(days=14):
        total += 5
        reasons.append("opened within 14d")

    if issue.comment_count == 0:
        total += 10
        reasons.append("no comments")
    if health.median_merge_days is not None and health.median_merge_days <= 3:
        total += 10
        reasons.append("fast merges")
    if "```" in issue.body:
        total += 10
        reasons.append("has code block")

    lower_body = issue.body.lower()
    if "steps to reproduce" in lower_body or "expected" in lower_body:
        total += 5
        reasons.append("has repro details")

    if author_may_fix(issue):
        total -= 15
        reasons.append("author offered PR")
    if policy.level == "human-required":
        total -= 30
        reasons.append("human-required policy")

    clamped = max(0, min(100, total))
    return clamped, tuple(reasons)


def skip_reason(repo: Repo, filters: Filters, now: datetime) -> str | None:
    if repo.archived:
        return "archived"
    health = repo_health(repo, now)
    if health.external_authors < filters.min_external_authors:
        return "too few external contributors"
    if health.median_merge_days is None or health.median_merge_days > filters.max_median_merge_days:
        return "slow to merge"
    policy = classify(repo.policy_files)
    if policy.level == "banned":
        return "AI contributions banned"
    return None


def evaluate(repo: Repo, filters: Filters, now: datetime) -> list[Pick]:
    if skip_reason(repo, filters, now) is not None:
        return []
    health = repo_health(repo, now)
    policy = classify(repo.policy_files)
    picks: list[Pick] = []
    for issue in repo.issues:
        if rejection_reason(issue, filters, now) is not None:
            continue
        issue_score, reasons = score(issue, policy, health, now)
        picks.append(
            Pick(
                issue=issue,
                policy=policy,
                health=health,
                score=issue_score,
                reasons=reasons,
            )
        )
    picks.sort(key=lambda pick: (pick.score, pick.issue.created_at), reverse=True)
    return picks
