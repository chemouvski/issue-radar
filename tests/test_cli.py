import json
from pathlib import Path

import pytest

from issue_radar import cli
from issue_radar.github import GitHubError
from issue_radar.models import Filters, Pick, Policy, Repo, RepoHealth
from tests.factories import NOW, make_issue, make_repo


def test_load_config_example_and_errors(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parent.parent / "radar.example.toml"
    repos, filters = cli.load_config(example)
    assert len(repos) == 14
    assert repos[0] == "srl-labs/containerlab"
    assert filters == Filters()

    bad_empty = tmp_path / "empty.toml"
    bad_empty.write_text("repos = []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty"):
        cli.load_config(bad_empty)

    bad_filter = tmp_path / "bad_filter.toml"
    bad_filter.write_text('repos = ["a/b"]\n[filters]\nnope = 1\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown filter keys"):
        cli.load_config(bad_filter)


def test_run_continues_when_one_repo_fails() -> None:
    good_repo = make_repo(name="acme/good")

    def fake_fetch(name: str) -> Repo:
        if name == "acme/bad":
            raise GitHubError("not found")
        return good_repo

    picks, summaries, errors = cli.run(["acme/bad", "acme/good"], Filters(), fake_fetch, NOW)
    assert len(picks) == 1
    assert len(errors) == 1
    assert summaries[0].skipped == "fetch failed"
    assert summaries[1].picks == 1


def test_main_end_to_end_and_webhook_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = tmp_path / "radar.toml"
    cfg.write_text('repos = ["acme/widget"]\n', encoding="utf-8")
    out_dir = tmp_path / "out"
    state_file = out_dir / "seen.json"

    repo = make_repo(
        name="acme/widget",
        issues=(make_issue(number=5, title="Crash\non\tstartup"),),
    )

    monkeypatch.setattr(cli, "get_token", lambda: "fake-token")
    monkeypatch.setattr(cli, "fetch_repo", lambda _name, _tok: repo)
    monkeypatch.setattr(cli, "_now", lambda: NOW)

    code = cli.main(["--config", str(cfg), "--out", str(out_dir)])
    assert code == 0
    assert (out_dir / "report.html").is_file()
    assert (out_dir / "report.md").is_file()
    assert (out_dir / "report.json").is_file()
    assert state_file.is_file()
    out1 = capsys.readouterr().out
    assert "new: 1" in out1
    assert "acme/widget#5 Crash on startup" in out1

    code2 = cli.main(["--config", str(cfg), "--out", str(out_dir)])
    assert code2 == 0
    out2 = capsys.readouterr().out
    assert "new: 0" in out2

    fresh_state = tmp_path / "fresh_seen.json"
    monkeypatch.setattr(cli, "post_webhook", lambda _url, _picks: False)
    code3 = cli.main(
        [
            "--config",
            str(cfg),
            "--out",
            str(out_dir),
            "--state",
            str(fresh_state),
            "--webhook",
            "https://example.com/hook",
        ]
    )
    assert code3 == 0
    assert not fresh_state.exists()


def test_main_all_repos_failed_returns_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = tmp_path / "radar.toml"
    cfg.write_text('repos = ["acme/widget"]\n', encoding="utf-8")
    out_dir = tmp_path / "out"

    def fail_fetch(_name: str, _tok: str) -> Repo:
        raise GitHubError("rate limit")

    monkeypatch.setattr(cli, "get_token", lambda: "fake-token")
    monkeypatch.setattr(cli, "fetch_repo", fail_fetch)
    monkeypatch.setattr(cli, "_now", lambda: NOW)

    code = cli.main(["--config", str(cfg), "--out", str(out_dir)])
    assert code == 2
    assert json.loads((out_dir / "report.json").read_text(encoding="utf-8"))["picks"] == []


def test_limit_picks_caps_each_repo_and_the_total() -> None:
    health = RepoHealth(external_authors=3, median_merge_days=1.0)
    policy = Policy("none-found", "", "")
    picks = [
        Pick(make_issue(repo=repo, number=number), policy, health, 50, ())
        for repo, number in [("a/a", 1), ("a/a", 2), ("a/a", 3), ("b/b", 4), ("c/c", 5)]
    ]
    selected = cli.limit_picks(picks, top=3, per_repo=2)
    assert [pick.issue.number for pick in selected] == [1, 2, 4]
