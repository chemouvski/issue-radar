import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from issue_radar.models import Issue, MergedPR, Repo

API_URL = "https://api.github.com/graphql"

POLICY_PATHS = (
    "AI_POLICY.md",
    ".github/AI_POLICY.md",
    "AGENTS.md",
    "CONTRIBUTING.md",
    ".github/CONTRIBUTING.md",
    "docs/CONTRIBUTING.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
)

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_OPEN_PR_STATES = frozenset({"OPEN", "MERGED"})


class GitHubError(RuntimeError):
    pass


def get_token(env: Mapping[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    for key in ("GITHUB_TOKEN", "GH_TOKEN"):
        token = source.get(key, "").strip()
        if token:
            return token
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GitHubError(
            "No GitHub token found. Set GITHUB_TOKEN or GH_TOKEN, or install and run 'gh auth login'."
        ) from exc
    token = proc.stdout.strip()
    if proc.returncode == 0 and token:
        return token
    raise GitHubError(
        "No GitHub token found. Set GITHUB_TOKEN or GH_TOKEN, or authenticate with 'gh auth login'."
    )


def build_query() -> str:
    policy_fields = "\n    ".join(
        f'f{idx}: object(expression: "HEAD:{path}") {{ ... on Blob {{ text }} }}'
        for idx, path in enumerate(POLICY_PATHS)
    )
    return (
        "query($owner: String!, $name: String!) {\n"
        "  repository(owner: $owner, name: $name) {\n"
        "    nameWithOwner\n"
        "    stargazerCount\n"
        "    isArchived\n"
        "    pullRequests(first: 50, states: MERGED, orderBy: {field: UPDATED_AT, direction: DESC}) {\n"
        "      nodes {\n"
        "        createdAt\n"
        "        mergedAt\n"
        "        authorAssociation\n"
        "        author {\n"
        "          login\n"
        "          __typename\n"
        "        }\n"
        "      }\n"
        "    }\n"
        "    issues(first: 60, states: OPEN, orderBy: {field: CREATED_AT, direction: DESC}) {\n"
        "      nodes {\n"
        "        number\n"
        "        title\n"
        "        url\n"
        "        body\n"
        "        createdAt\n"
        "        author { login }\n"
        "        labels(first: 10) { nodes { name } }\n"
        "        assignees { totalCount }\n"
        "        comments(last: 10) { totalCount nodes { body } }\n"
        "        timelineItems(first: 30, itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT]) {\n"
        "          nodes {\n"
        "            __typename\n"
        "            ... on CrossReferencedEvent {\n"
        "              source { __typename ... on PullRequest { state } }\n"
        "            }\n"
        "            ... on ConnectedEvent {\n"
        "              subject { __typename ... on PullRequest { state } }\n"
        "            }\n"
        "          }\n"
        "        }\n"
        "      }\n"
        "    }\n"
        f"    {policy_fields}\n"
        "  }\n"
        "}\n"
    )


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


def _has_linked_pr(timeline_nodes: list[dict[str, Any]]) -> bool:
    for node in timeline_nodes:
        if not isinstance(node, dict):
            continue
        target = node.get("source") or node.get("subject")
        if (
            isinstance(target, dict)
            and target.get("__typename") == "PullRequest"
            and target.get("state") in _OPEN_PR_STATES
        ):
            return True
    return False


def parse_repo(data: dict[str, Any]) -> Repo:
    repo_name = str(data["nameWithOwner"])
    stars = int(data.get("stargazerCount") or 0)
    archived = bool(data.get("isArchived"))

    merged_prs: list[MergedPR] = []
    pr_nodes = (data.get("pullRequests") or {}).get("nodes") or []
    for pr in pr_nodes:
        if not isinstance(pr, dict) or not pr.get("mergedAt"):
            continue
        author_obj = pr.get("author") or {}
        merged_prs.append(
            MergedPR(
                author=str(author_obj.get("login") or "ghost"),
                author_association=str(pr.get("authorAssociation") or "NONE"),
                author_type=str(author_obj.get("__typename") or "Bot"),
                created_at=_parse_dt(str(pr["createdAt"])),
                merged_at=_parse_dt(str(pr["mergedAt"])),
            )
        )

    issues: list[Issue] = []
    issue_nodes = (data.get("issues") or {}).get("nodes") or []
    for item in issue_nodes:
        if not isinstance(item, dict):
            continue
        author_obj = item.get("author") or {}
        label_nodes = (item.get("labels") or {}).get("nodes") or []
        comments_obj = item.get("comments") or {}
        comment_nodes = comments_obj.get("nodes") or []
        timeline_nodes = (item.get("timelineItems") or {}).get("nodes") or []
        issues.append(
            Issue(
                repo=repo_name,
                number=int(item["number"]),
                title=str(item.get("title") or ""),
                url=str(item.get("url") or ""),
                body=str(item.get("body") or ""),
                created_at=_parse_dt(str(item["createdAt"])),
                author=str(author_obj.get("login") or "ghost"),
                labels=tuple(str(lbl["name"]) for lbl in label_nodes if isinstance(lbl, dict)),
                assignees=int((item.get("assignees") or {}).get("totalCount") or 0),
                comment_count=int(comments_obj.get("totalCount") or 0),
                comments=tuple(str(c.get("body") or "") for c in comment_nodes if isinstance(c, dict)),
                has_linked_pr=_has_linked_pr(timeline_nodes),
            )
        )

    policy_files: dict[str, str] = {}
    for idx, path in enumerate(POLICY_PATHS):
        blob = data.get(f"f{idx}")
        if isinstance(blob, dict) and isinstance(blob.get("text"), str):
            policy_files[path] = blob["text"]

    return Repo(
        name=repo_name,
        stars=stars,
        archived=archived,
        issues=tuple(issues),
        merged_prs=tuple(merged_prs),
        policy_files=policy_files,
    )


def fetch_repo(
    full_name: str,
    token: str,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> Repo:
    if not REPO_RE.match(full_name):
        raise ValueError(f"Invalid repository name: {full_name!r}")
    owner, name = full_name.split("/", 1)
    body = json.dumps({"query": build_query(), "variables": {"owner": owner, "name": name}}).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "issue-radar",
        },
        method="POST",
    )
    try:
        with opener(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise GitHubError(f"GitHub HTTP {exc.code} for {full_name}") from exc
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise GitHubError(f"GitHub network error for {full_name}: {exc}") from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GitHubError(f"Invalid JSON response from GitHub for {full_name}") from exc

    if not isinstance(payload, dict):
        raise GitHubError(f"Unexpected GitHub response type for {full_name}")

    repo_data = (payload.get("data") or {}).get("repository")
    if repo_data is None:
        errors = payload.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            msg = str(errors[0].get("message") or "repository is null")
        else:
            msg = "repository is null"
        raise GitHubError(f"GitHub GraphQL error for {full_name}: {msg}")

    return parse_repo(repo_data)
