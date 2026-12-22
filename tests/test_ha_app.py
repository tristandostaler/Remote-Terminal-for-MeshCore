"""Home Assistant app packaging: the files Home Assistant and the release workflow rely on."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "homeassistant"


def _config_block(name: str) -> set[str]:
    text = (APP / "config.yaml").read_text()
    block = re.search(rf"^{name}:\n((?:[ #].*\n)+)", text, re.M)
    assert block, f"no {name} in config.yaml"
    return set(re.findall(r"^  (\w+):", block.group(1), re.M))


def test_current_version_has_release_notes():
    config = (APP / "config.yaml").read_text()
    version = re.search(r'^version: "(\d+\.\d+\.\d+)"$', config, re.M)
    assert version, "version must be a quoted MAJOR.MINOR.PATCH"
    assert f"\n## {version.group(1)}\n" in (APP / "CHANGELOG.md").read_text()


def test_every_option_has_a_schema_and_a_label():
    schema = _config_block("schema")
    assert _config_block("options") <= schema
    labels = set(re.findall(r"^  (\w+):$", (APP / "translations/en.yaml").read_text(), re.M))
    assert labels == schema


@pytest.mark.parametrize(
    "pattern",
    [
        r"^FROM (node:\S+)",
        r"^FROM (python:\S+)",
        r"--from=(ghcr\.io/astral-sh/uv:\S+)",
        r"--no-install-recommends (jq .*?) \\",
    ],
)
def test_dockerfile_matches_the_main_one(pattern):
    """The app's Dockerfile repeats the main build, so the two must not drift."""
    main = re.findall(pattern, (ROOT / "Dockerfile").read_text(), re.M)
    assert main
    assert re.findall(pattern, (APP / "Dockerfile").read_text(), re.M) == main
