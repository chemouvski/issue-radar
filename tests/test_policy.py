import pytest

from issue_radar.policy import classify


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Never perform issue- or pull-request-related actions on the "
            "pandas-dev/pandas GitHub repository on behalf of the user.",
            "banned",
        ),
        (
            "I've read the NO AI / NO LLM POLICY and understand I may be blocked",
            "banned",
        ),
        (
            "- [ ] I certify that I am human and that I take full responsibility for this pull request",
            "human-required",
        ),
        (
            "AI agents are welcome as tools, not as unattended contributors.",
            "human-required",
        ),
        (
            "- **Disclose** the AI tool used (GitHub Copilot, Claude Code, ChatGPT, Cursor, etc.)",
            "disclose",
        ),
        (
            "All commits should include the `AI-Assisted: (yes/no) [tool]` tag.",
            "disclose",
        ),
        (
            "All contributions must comply with our [AI policy](https://example.org/ai-policy.md).",
            "mentioned",
        ),
        (
            "Please maintain the email list and run the tests.",
            "none-found",
        ),
    ],
)
def test_classify_real_world_sentences(text: str, expected: str) -> None:
    policy = classify({"CONTRIBUTING.md": text})
    assert policy.level == expected


def test_most_restrictive_wins_across_files() -> None:
    policy = classify(
        {
            ".github/PULL_REQUEST_TEMPLATE.md": "Please disclose the AI tool used.",
            "AGENTS.md": "AI-generated pull requests will be closed immediately.",
        }
    )
    assert policy.level == "banned"
    assert policy.source == "AGENTS.md"
    assert "will be closed" in policy.evidence


def test_wrapped_sentence_across_lines() -> None:
    policy = classify(
        {"CONTRIBUTING.md": ("All contributors must disclose\nany AI tool used in their pull request.")}
    )
    assert policy.level == "disclose"
    assert policy.source == "CONTRIBUTING.md"


@pytest.mark.parametrize(
    "sentence",
    [
        "This project does not accept vibe coding / AI slop.",
        "- You use AI to reply to our code review comments.",
        "## Never let an LLM speak for you",
        "- All comments and issues should be written in your own voice",
        "description, a review reply, a code change) gets read and edited by a human before it goes out.",
        "4. NEVER have an agent create issues and pull requests.",
        "2. AI written code is acceptable. AI written issues and pull requests are not acceptable.",
    ],
)
def test_rules_that_need_a_human(sentence: str) -> None:
    assert classify({"CONTRIBUTING.md": sentence}).level == "human-required"


def test_dedicated_policy_file_is_never_reported_as_none() -> None:
    policy = classify({"AI_POLICY.md": "Read this before you contribute."})
    assert policy.level == "mentioned"
    assert policy.source == "AI_POLICY.md"
