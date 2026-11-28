from datetime import timedelta

import pytest

from issue_radar.filters import (
    evaluate,
    is_claimed,
    rejection_reason,
    repo_health,
    score,
    skip_reason,
)
from issue_radar.models import Filters, Policy, RepoHealth
from tests.factories import NOW, make_issue, make_merged_pr, make_repo


@pytest.mark.parametrize(
    ("comment", "expected"),
    [
        ("I'm taking this one!", True),
        ("I\u2019ll open a PR tonight", True),
        ("Can I work on this?", True),
        ("Please assign this to me", True),
        ("/take", True),
        ("/assign", True),
        ("take", True),
        ("I can reproduce this on Python 3.12.", False),
        ("Thanks for taking the time to report this.", False),
    ],
)
def test_claim_phrases(comment: str, expected: bool) -> None:
    issue = make_issue(comments=(comment,), comment_count=1)
    assert is_claimed(issue) is expected


def test_rejection_reasons_in_order() -> None:
    filters = Filters()
    assert rejection_reason(make_issue(assignees=1, has_linked_pr=True), filters, NOW) == "assigned"
    assert (
        rejection_reason(
            make_issue(has_linked_pr=True, comments=("/take",), comment_count=1),
            filters,
            NOW,
        )
        == "linked pull request"
    )
    assert (
        rejection_reason(make_issue(comments=("I am working on it",), comment_count=5), filters, NOW)
        == "claimed"
    )
    assert rejection_reason(make_issue(comment_count=4), filters, NOW) == "too many comments"
    assert rejection_reason(make_issue(created_at=NOW - timedelta(days=91)), filters, NOW) == "too old"
    assert rejection_reason(make_issue(body="too short"), filters, NOW) == "description too short"
    assert rejection_reason(make_issue(), filters, NOW) is None


def test_repo_health_ignores_bots_members_and_old_merges() -> None:
    prs = (
        make_merged_pr(author="ext1", merged_at=NOW - timedelta(days=4)),
        make_merged_pr(author="ext2", merged_at=NOW - timedelta(days=10)),
        make_merged_pr(author="dependabot", author_type="Bot", merged_at=NOW - timedelta(days=2)),
        make_merged_pr(
            author="maintainer",
            author_association="MEMBER",
            merged_at=NOW - timedelta(days=1),
        ),
        make_merged_pr(author="old_ext", merged_at=NOW - timedelta(days=45)),
    )
    health = repo_health(make_repo(merged_prs=prs), NOW)
    assert health.external_authors == 2
    assert health.median_merge_days == 2.0

    empty_health = repo_health(make_repo(merged_prs=()), NOW)
    assert empty_health == RepoHealth(external_authors=0, median_merge_days=None)


def test_score_adjustments_and_ordering() -> None:
    health = RepoHealth(external_authors=3, median_merge_days=2.0)
    disclose = Policy("disclose", "Disclose AI", "CONTRIBUTING.md")
    human_req = Policy("human-required", "I certify that I am human", "PR.md")

    rich_issue = make_issue(
        number=1,
        labels=("good first issue", "bug"),
        created_at=NOW - timedelta(days=1),
        comment_count=0,
        body="Steps to reproduce:\n```py\nfail()\n```\n" + "x" * 300,
    )
    rich_score, reasons = score(rich_issue, disclose, health, NOW)
    assert rich_score == 100
    assert "good first issue" in reasons
    assert "human-required policy" not in reasons

    penalised_issue = make_issue(
        number=2,
        created_at=NOW - timedelta(days=20),
        comment_count=2,
        body="I can submit a PR for this soon. " + "x" * 300,
    )
    low_score, low_reasons = score(penalised_issue, human_req, health, NOW)
    assert low_score == 15
    assert "author offered PR" in low_reasons
    assert "human-required policy" in low_reasons

    repo = make_repo(
        issues=(penalised_issue, rich_issue),
        policy_files={"CONTRIBUTING.md": "Please disclose any AI tool used."},
    )
    picks = evaluate(repo, Filters(), NOW)
    assert [pick.issue.number for pick in picks] == [1, 2]


def test_evaluate_skips_archived_slow_low_external_and_banned() -> None:
    filters = Filters()
    archived = make_repo(archived=True)
    assert skip_reason(archived, filters, NOW) == "archived"
    assert evaluate(archived, filters, NOW) == []

    few_ext = make_repo(merged_prs=(make_merged_pr(author="only_one"),))
    assert skip_reason(few_ext, filters, NOW) == "too few external contributors"
    assert evaluate(few_ext, filters, NOW) == []

    slow = make_repo(
        merged_prs=(
            make_merged_pr(
                author="a",
                created_at=NOW - timedelta(days=25),
                merged_at=NOW - timedelta(days=2),
            ),
            make_merged_pr(
                author="b",
                created_at=NOW - timedelta(days=25),
                merged_at=NOW - timedelta(days=2),
            ),
        )
    )
    assert skip_reason(slow, filters, NOW) == "slow to merge"
    assert evaluate(slow, filters, NOW) == []

    banned = make_repo(policy_files={"AI_POLICY.md": "No AI / No LLM contributions."})
    assert skip_reason(banned, filters, NOW) == "AI contributions banned"
    assert evaluate(banned, filters, NOW) == []
