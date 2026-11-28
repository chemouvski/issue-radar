import html
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from issue_radar.models import Pick, Policy, RepoHealth

_GITHUB_URL_PREFIX = "https://github.com/"

_CSS = """\
:root {
  --bg: #f6f8fa;
  --surface: #ffffff;
  --surface-alt: #f0f3f6;
  --text: #1f2328;
  --muted: #656d76;
  --border: #d0d7de;
  --accent: #0969da;
  --new-bg: #dafbe1;
  --new-fg: #116329;
  --banned-bg: #ffebe9;
  --banned-fg: #cf222e;
  --human-bg: #fff1e5;
  --human-fg: #bc4c00;
  --disclose-bg: #fff8c5;
  --disclose-fg: #9a6700;
  --mentioned-bg: #ddf4ff;
  --mentioned-fg: #0969da;
  --none-bg: #eaeef2;
  --none-fg: #57606a;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0d1117;
    --surface: #161b22;
    --surface-alt: #21262d;
    --text: #e6edf3;
    --muted: #8b949e;
    --border: #30363d;
    --accent: #58a6ff;
    --new-bg: #132e1e;
    --new-fg: #56d364;
    --banned-bg: #3b1219;
    --banned-fg: #ff7b72;
    --human-bg: #381e0a;
    --human-fg: #ffa657;
    --disclose-bg: #332700;
    --disclose-fg: #e3b341;
    --mentioned-bg: #0c2d6b;
    --mentioned-fg: #79c0ff;
    --none-bg: #21262d;
    --none-fg: #8b949e;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
.wrap { max-width: 1080px; margin: 0 auto; padding: 1rem; }
header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.75rem;
  align-items: baseline;
  border-bottom: 1px solid var(--border);
  padding-bottom: 0.75rem;
  margin-bottom: 1rem;
}
h1, h2 { margin: 0 0 0.5rem; line-height: 1.25; }
.meta { color: var(--muted); font-size: 0.9rem; }
.controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 1rem;
}
.controls input, .controls select {
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--surface);
  color: var(--text);
  font-size: 0.95rem;
}
.controls input { flex: 1 1 220px; min-width: 0; }
.cards { display: grid; gap: 0.75rem; margin-bottom: 2rem; }
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.9rem 1rem;
}
.card-top {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  align-items: center;
  margin-bottom: 0.4rem;
}
.badge, .chip {
  display: inline-block;
  padding: 0.15rem 0.5rem;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 600;
}
.score { background: var(--surface-alt); border: 1px solid var(--border); }
.new { background: var(--new-bg); color: var(--new-fg); }
.repo { color: var(--muted); font-size: 0.88rem; font-weight: 600; }
.title { font-size: 1.05rem; font-weight: 600; margin: 0.2rem 0 0.4rem; word-break: break-word; }
.title a { color: var(--accent); text-decoration: none; }
.title a:hover { text-decoration: underline; }
.labels { display: flex; flex-wrap: wrap; gap: 0.35rem; margin-bottom: 0.45rem; }
.label {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 0.1rem 0.4rem;
  font-size: 0.75rem;
}
.reasons { color: var(--muted); font-size: 0.85rem; margin: 0.35rem 0 0; }
.policy-banned { background: var(--banned-bg); color: var(--banned-fg); }
.policy-human-required { background: var(--human-bg); color: var(--human-fg); }
.policy-disclose { background: var(--disclose-bg); color: var(--disclose-fg); }
.policy-mentioned { background: var(--mentioned-bg); color: var(--mentioned-fg); }
.policy-none-found { background: var(--none-bg); color: var(--none-fg); }
details { margin-top: 0.45rem; font-size: 0.85rem; color: var(--muted); }
details summary { cursor: pointer; }
pre {
  white-space: pre-wrap;
  word-break: break-word;
  background: var(--surface-alt);
  padding: 0.5rem;
  border-radius: 6px;
  color: var(--text);
}
.table-wrap { overflow-x: auto; }
table {
  width: 100%;
  border-collapse: collapse;
  background: var(--surface);
  border: 1px solid var(--border);
  font-size: 0.88rem;
}
th, td {
  text-align: left;
  padding: 0.5rem 0.65rem;
  border-bottom: 1px solid var(--border);
}
th { background: var(--surface-alt); }
@media (max-width: 480px) {
  .wrap { padding: 0.65rem; }
  .card { padding: 0.75rem; }
}
"""

_SCRIPT = """\
(function () {
  var search = document.getElementById("filter-search");
  var policy = document.getElementById("filter-policy");
  var cards = document.querySelectorAll(".card");
  var count = document.getElementById("visible-count");
  function apply() {
    var q = search.value.trim().toLowerCase();
    var p = policy.value;
    var shown = 0;
    cards.forEach(function (card) {
      var text = card.getAttribute("data-search") || "";
      var cardPolicy = card.getAttribute("data-policy") || "";
      var ok = (!q || text.indexOf(q) !== -1) && (!p || cardPolicy === p);
      card.style.display = ok ? "" : "none";
      if (ok) { shown += 1; }
    });
    if (count) { count.textContent = String(shown); }
  }
  search.addEventListener("input", apply);
  policy.addEventListener("change", apply);
})();
"""


@dataclass(frozen=True)
class RepoSummary:
    name: str
    stars: int
    policy: Policy
    health: RepoHealth | None
    skipped: str | None
    picks: int


def _is_safe_github_url(url: str) -> bool:
    return url.startswith(_GITHUB_URL_PREFIX)


def _escape_md_cell(text: str) -> str:
    cleaned = " ".join(text.splitlines())
    return cleaned.replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")


_POLICY_LABELS = {
    "human-required": "needs a human",
    "disclose": "disclose AI use",
    "mentioned": "AI rules: read them",
    "none-found": "no AI rule detected",
    "banned": "AI banned",
}


def _policy_label(level: str) -> str:
    return _POLICY_LABELS.get(level, level)


def _escape_html(text: str) -> str:
    return html.escape(text, quote=True)


def render_json(
    picks: Sequence[Pick],
    summaries: Sequence[RepoSummary],
    generated_at: datetime,
) -> str:
    payload = {
        "generated_at": generated_at.isoformat(),
        "picks": [
            {
                "repo": pick.issue.repo,
                "number": pick.issue.number,
                "title": pick.issue.title,
                "url": pick.issue.url,
                "created_at": pick.issue.created_at.isoformat(),
                "labels": list(pick.issue.labels),
                "score": pick.score,
                "reasons": list(pick.reasons),
                "policy": {
                    "level": pick.policy.level,
                    "source": pick.policy.source,
                    "evidence": pick.policy.evidence,
                },
                "health": {
                    "external_authors": pick.health.external_authors,
                    "median_merge_days": pick.health.median_merge_days,
                },
            }
            for pick in picks
        ],
        "repositories": [
            {
                "name": summary.name,
                "stars": summary.stars,
                "policy": {
                    "level": summary.policy.level,
                    "source": summary.policy.source,
                    "evidence": summary.policy.evidence,
                },
                "health": (
                    {
                        "external_authors": summary.health.external_authors,
                        "median_merge_days": summary.health.median_merge_days,
                    }
                    if summary.health is not None
                    else None
                ),
                "skipped": summary.skipped,
                "picks": summary.picks,
            }
            for summary in summaries
        ],
    }
    return json.dumps(payload, indent=2) + "\n"


def render_markdown(
    picks: Sequence[Pick],
    summaries: Sequence[RepoSummary],
    generated_at: datetime,
    new_urls: set[str],
) -> str:
    lines = [
        "# issue-radar report",
        "",
        f"Generated: {generated_at.isoformat()} | Repos: {len(summaries)} | Picks: {len(picks)}",
        "",
        "## Picks",
        "",
        "| Score | New | Repo | Issue | AI policy | Why |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for pick in picks:
        issue = pick.issue
        new_flag = "NEW" if issue.url in new_urls else ""
        safe_title = _escape_md_cell(issue.title)
        if _is_safe_github_url(issue.url):
            safe_url = issue.url.replace(")", "%29")
            issue_cell = f"[#{issue.number} {safe_title}]({safe_url})"
        else:
            issue_cell = f"#{issue.number} {safe_title}"
        why = _escape_md_cell(", ".join(pick.reasons)) if pick.reasons else "-"
        repo_cell = _escape_md_cell(issue.repo)
        policy_cell = _escape_md_cell(_policy_label(pick.policy.level))
        lines.append(f"| {pick.score} | {new_flag} | {repo_cell} | {issue_cell} | {policy_cell} | {why} |")

    lines.extend(
        [
            "",
            "## Watched Repositories",
            "",
            "| Repository | Stars | AI policy | External authors (30d) | Median merge (d) | Picks | Status |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for summary in summaries:
        ext = str(summary.health.external_authors) if summary.health is not None else "-"
        med = (
            f"{summary.health.median_merge_days:.1f}"
            if summary.health is not None and summary.health.median_merge_days is not None
            else "-"
        )
        status = _escape_md_cell(summary.skipped) if summary.skipped else "ok"
        lines.append(
            f"| {_escape_md_cell(summary.name)} | {summary.stars} | "
            f"{_escape_md_cell(_policy_label(summary.policy.level))} | "
            f"{ext} | {med} | {summary.picks} | {status} |"
        )
    lines.append("")
    return "\n".join(lines)


def _render_card(pick: Pick, is_new: bool) -> str:
    issue = pick.issue
    escaped_title = _escape_html(issue.title)
    escaped_repo = _escape_html(issue.repo)
    policy_level = _escape_html(pick.policy.level)
    if _is_safe_github_url(issue.url):
        title_html = f'<a href="{_escape_html(issue.url)}">#{issue.number} {escaped_title}</a>'
    else:
        title_html = f"<span>#{issue.number} {escaped_title}</span>"

    new_badge = '<span class="badge new">NEW</span>' if is_new else ""
    labels_html = "".join(f'<span class="label">{_escape_html(label)}</span>' for label in issue.labels)
    reasons_text = _escape_html(", ".join(pick.reasons)) if pick.reasons else "baseline"
    search_blob = _escape_html(f"{issue.repo} #{issue.number} {issue.title} {' '.join(issue.labels)}".lower())

    details_html = ""
    if pick.policy.evidence or pick.policy.source:
        src = _escape_html(pick.policy.source or "unknown")
        ev = _escape_html(pick.policy.evidence or "")
        details_html = f"<details><summary>Policy evidence ({src})</summary><pre>{ev}</pre></details>"

    return (
        f'<article class="card" data-search="{search_blob}" data-policy="{policy_level}">'
        '<div class="card-top">'
        f'<span class="badge score">Score {pick.score}</span>'
        f"{new_badge}"
        f'<span class="chip policy-{policy_level}">{_escape_html(_policy_label(pick.policy.level))}</span>'
        f'<span class="repo">{escaped_repo}</span>'
        "</div>"
        f'<div class="title">{title_html}</div>'
        f'<div class="labels">{labels_html}</div>'
        f'<p class="reasons">Why: {reasons_text}</p>'
        f"{details_html}"
        "</article>"
    )


def render_html(
    picks: Sequence[Pick],
    summaries: Sequence[RepoSummary],
    generated_at: datetime,
    new_urls: set[str],
) -> str:
    new_count = sum(1 for pick in picks if pick.issue.url in new_urls)
    cards_html = "\n".join(_render_card(pick, pick.issue.url in new_urls) for pick in picks)
    if not cards_html:
        cards_html = '<p class="meta">No workable issues matched the configured filters.</p>'

    repo_rows: list[str] = []
    for summary in summaries:
        ext = str(summary.health.external_authors) if summary.health is not None else "-"
        med = (
            f"{summary.health.median_merge_days:.1f}"
            if summary.health is not None and summary.health.median_merge_days is not None
            else "-"
        )
        status = _escape_html(summary.skipped) if summary.skipped else "ok"
        policy_lvl = _escape_html(summary.policy.level)
        repo_rows.append(
            "<tr>"
            f"<td>{_escape_html(summary.name)}</td>"
            f"<td>{summary.stars}</td>"
            f'<td><span class="chip policy-{policy_lvl}">'
            f"{_escape_html(_policy_label(summary.policy.level))}</span></td>"
            f"<td>{ext}</td>"
            f"<td>{med}</td>"
            f"<td>{summary.picks}</td>"
            f"<td>{status}</td>"
            "</tr>"
        )

    generated_str = _escape_html(generated_at.isoformat())
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>issue-radar report</title>\n"
        f"<style>\n{_CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        '<div class="wrap">\n'
        "<header>\n"
        "<h1>issue-radar</h1>\n"
        f'<div class="meta">Repos: {len(summaries)} | Picks: '
        f'<span id="visible-count">{len(picks)}</span> | New: {new_count} | '
        f"Generated: {generated_str}</div>\n"
        "</header>\n"
        '<div class="controls">\n'
        '<input id="filter-search" type="search" placeholder="Filter by repo, title, or label">\n'
        '<select id="filter-policy" aria-label="Filter by AI policy">\n'
        '<option value="">All AI policies</option>\n'
        '<option value="human-required">needs a human</option>\n'
        '<option value="disclose">disclose AI use</option>\n'
        '<option value="mentioned">AI rules: read them</option>\n'
        '<option value="none-found">no AI rule detected</option>\n'
        "</select>\n"
        "</div>\n"
        f'<section class="cards">\n{cards_html}\n</section>\n'
        "<h2>Watched Repositories</h2>\n"
        '<div class="table-wrap">\n'
        "<table>\n"
        "<thead><tr>"
        "<th>Repository</th><th>Stars</th><th>AI policy</th>"
        "<th>External authors (30d)</th><th>Median merge (d)</th><th>Picks</th><th>Status</th>"
        "</tr></thead>\n"
        f"<tbody>\n{''.join(repo_rows)}\n</tbody>\n"
        "</table>\n"
        "</div>\n"
        "</div>\n"
        f"<script>\n{_SCRIPT}</script>\n"
        "</body>\n"
        "</html>\n"
    )
