import argparse
import os
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path

from issue_radar.filters import evaluate, repo_health, skip_reason
from issue_radar.github import GitHubError, fetch_repo, get_token
from issue_radar.models import Filters, Pick, Policy, Repo
from issue_radar.notify import load_seen, post_webhook, save_seen
from issue_radar.policy import classify
from issue_radar.report import RepoSummary, render_html, render_json, render_markdown

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_FILTER_FIELDS = frozenset(field.name for field in fields(Filters))


def load_config(path: Path) -> tuple[list[str], Filters]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"Cannot read config file {path}: {exc}") from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"Invalid TOML in {path}: {exc}") from exc

    repos = data.get("repos")
    if not isinstance(repos, list) or not repos or not all(isinstance(r, str) and r for r in repos):
        raise ValueError("Config must define a non-empty list of repository strings under 'repos'")

    raw_filters = data.get("filters", {})
    if not isinstance(raw_filters, dict):
        raise ValueError("Config 'filters' section must be a table")
    unknown = set(raw_filters) - _FILTER_FIELDS
    if unknown:
        raise ValueError(f"Unknown filter keys: {', '.join(sorted(unknown))}")

    filters = Filters(**raw_filters)
    return list(repos), filters


def run(
    repos: list[str],
    filters: Filters,
    fetch: Callable[[str], Repo],
    now: datetime,
) -> tuple[list[Pick], list[RepoSummary], list[str]]:
    all_picks: list[Pick] = []
    summaries: list[RepoSummary] = []
    errors: list[str] = []

    for repo_name in repos:
        try:
            repo = fetch(repo_name)
        except (GitHubError, ValueError) as exc:
            errors.append(f"{repo_name}: {exc}")
            summaries.append(
                RepoSummary(
                    name=repo_name,
                    stars=0,
                    policy=Policy("none-found", "", ""),
                    health=None,
                    skipped="fetch failed",
                    picks=0,
                )
            )
            continue

        health = repo_health(repo, now)
        policy = classify(repo.policy_files)
        skipped = skip_reason(repo, filters, now)
        repo_picks = evaluate(repo, filters, now) if skipped is None else []
        all_picks.extend(repo_picks)
        summaries.append(
            RepoSummary(
                name=repo.name,
                stars=repo.stars,
                policy=policy,
                health=health,
                skipped=skipped,
                picks=len(repo_picks),
            )
        )

    all_picks.sort(key=lambda pick: (pick.score, pick.issue.created_at), reverse=True)
    return all_picks, summaries, errors


def limit_picks(picks: list[Pick], top: int, per_repo: int) -> list[Pick]:
    taken: Counter[str] = Counter()
    selected: list[Pick] = []
    for pick in picks:
        if len(selected) >= top:
            break
        if taken[pick.issue.repo] < per_repo:
            taken[pick.issue.repo] += 1
            selected.append(pick)
    return selected


def _now() -> datetime:
    return datetime.now(UTC)


def _sanitize_console(text: str) -> str:
    return _CONTROL_RE.sub(" ", text).strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="issue-radar")
    parser.add_argument("--config", type=Path, default=Path("radar.toml"))
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--state", type=Path, default=None)
    parser.add_argument("--webhook", default=None)
    parser.add_argument("--top", type=int, default=40)
    parser.add_argument("--per-repo", type=int, default=6)
    args = parser.parse_args(argv)

    try:
        repos, filters = load_config(args.config)
        token = get_token()
    except (ValueError, GitHubError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    now = _now()
    all_picks, summaries, errors = run(
        repos,
        filters,
        lambda name: fetch_repo(name, token),
        now,
    )

    state_path = args.state if args.state is not None else args.out / "seen.json"
    seen = load_seen(state_path)
    visible_picks = limit_picks(all_picks, args.top, args.per_repo)
    new_picks = [pick for pick in visible_picks if pick.issue.url not in seen]
    new_urls = {pick.issue.url for pick in new_picks}

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.html").write_text(
        render_html(visible_picks, summaries, now, new_urls),
        encoding="utf-8",
        newline="\n",
    )
    (args.out / "report.md").write_text(
        render_markdown(visible_picks, summaries, now, new_urls),
        encoding="utf-8",
        newline="\n",
    )
    (args.out / "report.json").write_text(
        render_json(visible_picks, summaries, now),
        encoding="utf-8",
        newline="\n",
    )

    print(
        f"Checked {len(repos)} repos | picks: {len(visible_picks)} | "
        f"new: {len(new_picks)} | errors: {len(errors)}"
    )
    for pick in visible_picks[:5]:
        clean_title = _sanitize_console(pick.issue.title)
        print(f"{pick.score} {pick.issue.repo}#{pick.issue.number} {clean_title}")
    for err in errors:
        print(f"Warning: {_sanitize_console(err)}", file=sys.stderr)

    webhook_url = args.webhook or os.environ.get("ISSUE_RADAR_WEBHOOK")
    webhook_ok = True
    if webhook_url:
        try:
            webhook_ok = post_webhook(webhook_url, new_picks)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if not webhook_ok:
            print("Warning: webhook delivery failed; state not updated", file=sys.stderr)

    if len(errors) == len(repos):
        return 2

    if webhook_ok:
        save_seen(state_path, seen | {pick.issue.url for pick in visible_picks})

    return 0
