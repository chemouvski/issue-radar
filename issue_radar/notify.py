import contextlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from issue_radar.models import Pick


def load_seen(path: Path) -> set[str]:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(data, list):
        return set()
    return {item for item in data if isinstance(item, str)}


def save_seen(path: Path, urls: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(sorted(urls), indent=2) + "\n"
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            delete=False,
        ) as handle:
            tmp_path = handle.name
            handle.write(payload)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
        raise


def post_webhook(
    url: str,
    picks: Sequence[Pick],
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Webhook URL must use http or https: {url!r}")
    if not picks:
        return True

    payload = {
        "new_issues": [
            {
                "repo": pick.issue.repo,
                "number": pick.issue.number,
                "title": pick.issue.title,
                "url": pick.issue.url,
                "score": pick.score,
                "policy": pick.policy.level,
            }
            for pick in picks
        ]
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "issue-radar",
        },
        method="POST",
    )
    try:
        with opener(req, timeout=15) as resp:
            status = getattr(resp, "status", 200)
            return 200 <= status < 300
    except (urllib.error.URLError, OSError, TimeoutError):
        return False
