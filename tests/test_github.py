import io
import json
import urllib.error

import pytest

from issue_radar.github import GitHubError, fetch_repo, get_token, parse_repo


class _FakeResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_get_token_precedence() -> None:
    assert get_token({"GITHUB_TOKEN": "tok1", "GH_TOKEN": "tok2"}) == "tok1"
    assert get_token({"GH_TOKEN": "tok2"}) == "tok2"


def test_parse_repo_handles_closed_pr_and_missing_author() -> None:
    raw_repo = {
        "nameWithOwner": "acme/widget",
        "stargazerCount": 42,
        "isArchived": False,
        "pullRequests": {
            "nodes": [
                {
                    "createdAt": "2026-05-20T10:00:00Z",
                    "mergedAt": "2026-05-22T10:00:00Z",
                    "authorAssociation": "CONTRIBUTOR",
                    "author": {"login": "alice", "__typename": "User"},
                }
            ]
        },
        "issues": {
            "nodes": [
                {
                    "number": 10,
                    "title": "Closed PR does not count",
                    "url": "https://github.com/acme/widget/issues/10",
                    "body": "Body text",
                    "createdAt": "2026-05-29T00:00:00Z",
                    "author": None,
                    "labels": {"nodes": [{"name": "bug"}]},
                    "assignees": {"totalCount": 0},
                    "comments": {"totalCount": 1, "nodes": [{"body": "Still repros"}]},
                    "timelineItems": {
                        "nodes": [
                            {
                                "__typename": "CrossReferencedEvent",
                                "source": {"__typename": "PullRequest", "state": "CLOSED"},
                            }
                        ]
                    },
                },
                {
                    "number": 11,
                    "title": "Open PR counts",
                    "url": "https://github.com/acme/widget/issues/11",
                    "body": "Body text",
                    "createdAt": "2026-05-30T00:00:00Z",
                    "author": {"login": "bob"},
                    "labels": {"nodes": []},
                    "assignees": {"totalCount": 0},
                    "comments": {"totalCount": 0, "nodes": []},
                    "timelineItems": {
                        "nodes": [
                            {
                                "__typename": "ConnectedEvent",
                                "subject": {"__typename": "PullRequest", "state": "OPEN"},
                            }
                        ]
                    },
                },
            ]
        },
        "f0": {"text": "No AI policy"},
        "f1": None,
    }

    repo = parse_repo(raw_repo)
    assert repo.name == "acme/widget"
    assert repo.stars == 42
    assert repo.policy_files == {"AI_POLICY.md": "No AI policy"}
    assert repo.issues[0].author == "ghost"
    assert repo.issues[0].has_linked_pr is False
    assert repo.issues[1].has_linked_pr is True


def test_fetch_repo_success_and_errors() -> None:
    payload = {
        "data": {
            "repository": {
                "nameWithOwner": "acme/widget",
                "stargazerCount": 1,
                "isArchived": False,
                "pullRequests": {"nodes": []},
                "issues": {"nodes": []},
            }
        }
    }
    repo = fetch_repo("acme/widget", "secret", opener=lambda _req, timeout=30: _FakeResponse(payload))
    assert repo.name == "acme/widget"

    null_payload = {
        "data": {"repository": None},
        "errors": [{"message": "Could not resolve to a Repository"}],
    }
    with pytest.raises(GitHubError, match="Could not resolve"):
        fetch_repo(
            "acme/missing",
            "secret",
            opener=lambda _req, timeout=30: _FakeResponse(null_payload),
        )

    with pytest.raises(ValueError, match="Invalid repository name"):
        fetch_repo("not-a-repo", "secret")

    def failing_opener(req: object, timeout: int = 30) -> object:
        raise urllib.error.HTTPError("https://api.github.com/graphql", 502, "Bad Gateway", {}, io.BytesIO())

    with pytest.raises(GitHubError, match="HTTP 502"):
        fetch_repo("acme/widget", "secret", opener=failing_opener)
