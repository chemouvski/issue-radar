from datetime import UTC, datetime, timedelta

from issue_radar.models import Issue, MergedPR, Repo

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def make_issue(
    repo: str = "acme/widget",
    number: int = 1,
    title: str = "Widget fails on empty input",
    url: str | None = None,
    body: str | None = None,
    created_at: datetime | None = None,
    author: str = "reporter",
    labels: tuple[str, ...] = (),
    assignees: int = 0,
    comment_count: int = 0,
    comments: tuple[str, ...] = (),
    has_linked_pr: bool = False,
) -> Issue:
    issue_url = url if url is not None else f"https://github.com/{repo}/issues/{number}"
    issue_body = body if body is not None else "Detailed bug report. " * 25
    created = created_at if created_at is not None else NOW - timedelta(days=2)
    return Issue(
        repo=repo,
        number=number,
        title=title,
        url=issue_url,
        body=issue_body,
        created_at=created,
        author=author,
        labels=labels,
        assignees=assignees,
        comment_count=comment_count,
        comments=comments,
        has_linked_pr=has_linked_pr,
    )


def make_merged_pr(
    author: str = "ext1",
    author_association: str = "CONTRIBUTOR",
    author_type: str = "User",
    created_at: datetime | None = None,
    merged_at: datetime | None = None,
) -> MergedPR:
    merged = merged_at if merged_at is not None else NOW - timedelta(days=5)
    created = created_at if created_at is not None else merged - timedelta(days=2)
    return MergedPR(
        author=author,
        author_association=author_association,
        author_type=author_type,
        created_at=created,
        merged_at=merged,
    )


def make_repo(
    name: str = "acme/widget",
    stars: int = 500,
    archived: bool = False,
    issues: tuple[Issue, ...] | None = None,
    merged_prs: tuple[MergedPR, ...] | None = None,
    policy_files: dict[str, str] | None = None,
) -> Repo:
    prs = (
        merged_prs
        if merged_prs is not None
        else (
            make_merged_pr(author="ext1"),
            make_merged_pr(author="ext2"),
        )
    )
    return Repo(
        name=name,
        stars=stars,
        archived=archived,
        issues=issues if issues is not None else (make_issue(repo=name),),
        merged_prs=prs,
        policy_files=policy_files if policy_files is not None else {},
    )
