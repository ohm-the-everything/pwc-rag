"""Compose must hand every tunable setting to the containers: one it does not list is
silently ignored when set in .env or the shell."""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

from aiact.setting_domains import SETTINGS

COMPOSE = Path(__file__).parents[1] / "docker-compose.yml"


@pytest.mark.parametrize("service", ["indexer", "api", "ui"])
def test_compose_passes_every_tunable_setting(service):
    env = yaml.safe_load(COMPOSE.read_text())["services"][service]["environment"]
    wanted = {key.upper() for key in SETTINGS} | {"TODAY", "LLM_NUM_CTX"}
    assert wanted <= set(env)
    # An empty default would reach the container as "" and fail validation, so a key has
    # either no value (left unset) or a non-empty default.
    for key in wanted:
        assert env[key] is None or re.fullmatch(rf"\$\{{{key}:-[^}}]+\}}", env[key]), key


def test_qdrant_server_matches_the_locked_client():
    """The client warns at startup when the two are more than one minor version apart."""
    root = Path(__file__).parents[1]
    image = yaml.safe_load((root / "docker-compose.yml").read_text())["services"]["qdrant"]["image"]
    packages = tomllib.loads((root / "uv.lock").read_text())["package"]
    client = next(p["version"] for p in packages if p["name"] == "qdrant-client")
    assert image.rpartition(":v")[2].split(".")[:2] == client.split(".")[:2]
