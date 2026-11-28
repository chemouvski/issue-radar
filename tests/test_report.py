import json

from issue_radar.models import Pick, Policy, RepoHealth
from issue_radar.report import RepoSummary, render_html, render_json, render_markdown
from tests.factories import NOW, make_issue


def _sample_pick(title: str, url: str) -> Pick:
    return Pick(
        issue=make_issue(number=7, title=title, url=url, labels=("bug",)),
        policy=Policy("disclose", "Disclose AI tool", "CONTRIBUTING.md"),
        health=RepoHealth(external_authors=4, median_merge_days=2.5),
        score=75,
        reasons=("bug label", "fast merges"),
    )


def test_html_and_markdown_escape_malicious_title_and_non_github_url() -> None:
    malicious_title = "<script>alert(1)</script> | x [y]"
    safe_pick = _sample_pick(malicious_title, "https://github.com/acme/widget/issues/7")
    evil_pick = _sample_pick("Bad link", "javascript:alert(1)")
    summaries = [
        RepoSummary(
            name="acme/widget",
            stars=100,
            policy=safe_pick.policy,
            health=safe_pick.health,
            skipped=None,
            picks=2,
        )
    ]

    html_out = render_html([safe_pick, evil_pick], summaries, NOW, {safe_pick.issue.url})
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt; | x [y]" in html_out
    assert 'href="https://github.com/acme/widget/issues/7"' in html_out
    assert "javascript:alert(1)" not in html_out

    md_out = render_markdown([safe_pick, evil_pick], summaries, NOW, {safe_pick.issue.url})
    assert "<script>alert(1)</script> \\| x \\[y\\]" in md_out
    assert "javascript:alert(1)" not in md_out
    assert "[#7 <script>alert(1)</script> \\| x \\[y\\]](https://github.com/acme/widget/issues/7)" in md_out


def test_render_json_shape() -> None:
    pick = _sample_pick("Simple bug", "https://github.com/acme/widget/issues/7")
    summaries = [
        RepoSummary(
            name="acme/widget",
            stars=100,
            policy=pick.policy,
            health=pick.health,
            skipped=None,
            picks=1,
        )
    ]
    data = json.loads(render_json([pick], summaries, NOW))
    assert data["generated_at"] == NOW.isoformat()
    assert len(data["picks"]) == 1
    assert data["picks"][0]["score"] == 75
    assert data["repositories"][0]["name"] == "acme/widget"
