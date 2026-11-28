# issue-radar

`issue-radar` watches a configured list of GitHub repositories and surfaces open issues that are likely to be workable: unassigned, without an open or merged pull request, not claimed in recent comments, sufficiently described, in repositories that merge external contributions, and annotated with the repository's AI contribution policy.

**Live dashboard:** https://chemouvski.github.io/issue-radar/

It is rebuilt twice a day by `.github/workflows/publish.yml` from the repositories in `watchlist.toml`, using the workflow's own `GITHUB_TOKEN`. To run your own, fork the repository, edit `watchlist.toml` and set Pages to deploy from GitHub Actions.

## Why

Maintainers enforce very different rules on AI-assisted contributions, ranging from outright bans to disclosure requirements. Meanwhile, open issues are often already claimed in comments or linked to an open pull request. Checking repositories manually wastes both contributor and maintainer time.

## Quick start

Requires Python 3.11 or newer. Runtime dependencies are standard library only.

```sh
pip install -e .
cp radar.example.toml radar.toml
gh auth login
issue-radar
```

You can also provide authentication via `GITHUB_TOKEN` or `GH_TOKEN` instead of the `gh` CLI.

Outputs are written to `out/` by default:

- `out/report.html` (self-contained single-file report with search and policy filter)
- `out/report.md`
- `out/report.json`
- `out/seen.json` (tracks previously seen issue URLs)

## CLI options

- `--config PATH` (default: `radar.toml`)
- `--out DIR` (default: `out`)
- `--state PATH` (default: `<out>/seen.json`)
- `--webhook URL` (optional, or set `ISSUE_RADAR_WEBHOOK`)
- `--top N` (default: `40`, limits the number of picks written to reports)
- `--per-repo N` (default: `6`, limits how many picks a single repository can take)

Exit codes: `0` on success, `1` on configuration, token, or invalid webhook URL error, `2` when every repository fetch failed.

## Filters

In `radar.toml`, under `[filters]`:

- `max_comments` (default `3`): reject issues with more than this many comments.
- `max_age_days` (default `90`): reject issues older than this many days.
- `min_body_chars` (default `300`): reject issues with stripped bodies shorter than this.
- `min_external_authors` (default `2`): skip repositories with fewer distinct external human authors merged in the last 30 days.
- `max_median_merge_days` (default `14.0`): skip repositories whose median merge time for those external PRs exceeds this threshold (or has no merged external PRs).

Repositories that are archived or classified as `banned` are also skipped.

## AI policy classification

`issue-radar` inspects common policy files in `HEAD` (`AI_POLICY.md`, `.github/AI_POLICY.md`, `AGENTS.md`, `CONTRIBUTING.md`, `.github/CONTRIBUTING.md`, `docs/CONTRIBUTING.md`, `.github/PULL_REQUEST_TEMPLATE.md`) and classifies the most restrictive match:

- `banned`: AI-generated contributions or automated actions are prohibited (repository is skipped).
- `human-required`: human certification or non-autonomous participation required (score penalty `-30`).
- `disclose`: AI usage must be disclosed (no score penalty).
- `mentioned`: an AI or LLM policy term appears in the inspected files.
- `none-found`: no matching policy text was found in the inspected paths.

Warning: classification is heuristic. `none-found` does NOT mean AI contributions are allowed; always read the repository's contributing guidelines and linked policies before working on an issue.

## Webhook / n8n usage

When `--webhook` or `ISSUE_RADAR_WEBHOOK` is set and there are new picks (not yet in `seen.json`), `issue-radar` sends an `HTTP POST` JSON payload:

```json
{
  "new_issues": [
    {
      "repo": "owner/name",
      "number": 123,
      "title": "Issue title",
      "url": "https://github.com/owner/name/issues/123",
      "score": 80,
      "policy": "disclose"
    }
  ]
}
```

If webhook delivery fails, `seen.json` is not updated so new issues will be retried on the next run.

## Scheduling

### cron (Linux / macOS)

```cron
0 9 * * * cd /path/to/issue-radar && /path/to/.venv/bin/issue-radar --config radar.toml --out out
```

### Windows Task Scheduler

```powershell
schtasks /Create /TN "IssueRadar" /TR "C:\path\to\.venv\Scripts\issue-radar.exe --config C:\path\to\radar.toml --out C:\path\to\out" /SC DAILY /ST 09:00
```

## Limitations

- Inspects only the 60 newest open issues per repository and only the last 10 comments per issue.
- Inspects only the 50 most recently updated merged pull requests for repository health metrics.
- Reads only the seven listed policy file paths at `HEAD`; policies hosted on external websites or other paths are not followed.
- Comment-claim and AI-policy detection are regex heuristics and can produce false positives or false negatives.
