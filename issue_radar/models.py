from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Issue:
    repo: str
    number: int
    title: str
    url: str
    body: str
    created_at: datetime
    author: str
    labels: tuple[str, ...]
    assignees: int
    comment_count: int
    comments: tuple[str, ...]
    has_linked_pr: bool


@dataclass(frozen=True)
class MergedPR:
    author: str
    author_association: str
    author_type: str
    created_at: datetime
    merged_at: datetime


@dataclass(frozen=True)
class Repo:
    name: str
    stars: int
    archived: bool
    issues: tuple[Issue, ...]
    merged_prs: tuple[MergedPR, ...]
    policy_files: dict[str, str]


@dataclass(frozen=True)
class Filters:
    max_comments: int = 3
    max_age_days: int = 90
    min_body_chars: int = 300
    min_external_authors: int = 2
    max_median_merge_days: float = 14.0


@dataclass(frozen=True)
class Policy:
    level: str
    evidence: str
    source: str


@dataclass(frozen=True)
class RepoHealth:
    external_authors: int
    median_merge_days: float | None


@dataclass(frozen=True)
class Pick:
    issue: Issue
    policy: Policy
    health: RepoHealth
    score: int
    reasons: tuple[str, ...]
