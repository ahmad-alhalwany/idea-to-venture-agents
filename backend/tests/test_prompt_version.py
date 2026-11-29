"""Unit tests for prompt version fingerprint."""

from tests.evals.prompt_version import prompt_version_label, prompts_sha256


def test_prompts_sha_stable_length():
    h = prompts_sha256(12)
    assert len(h) == 12
    assert h == prompts_sha256(12)


def test_prompt_version_label_prefix():
    label = prompt_version_label()
    assert label.startswith("prompts-")
    assert len(label) > len("prompts-")
