from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv
from jira import JIRA

_DOTENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=_DOTENV_PATH, override=True)


class ConfigError(RuntimeError):
    """Raised when required configuration values are missing."""


@dataclass(frozen=True)
class JiraSettings:
    """Configuration needed to talk to Jira."""

    url: str
    token: str
    project_key: str


_REQUIRED_ENV_VARS = {
    "JIRA_URL": "The base URL of your Jira instance (e.g. https://your-domain.atlassian.net)",
    "JIRA_TOKEN": "A Jira personal access token with API access",
    "JIRA_PROJECT": "The project key you want to query (e.g. APT)",
}


def _get_env_value(name: str) -> str:
    value = os.getenv(name)
    if not value:
        hint = _REQUIRED_ENV_VARS.get(name)
        details = f" ({hint})" if hint else ""
        raise ConfigError(f"Missing required environment variable: {name}{details}")
    return value


def get_jira_settings() -> JiraSettings:
    """Read Jira settings from the environment."""

    return JiraSettings(
        url=_get_env_value("JIRA_URL"),
        token=_get_env_value("JIRA_TOKEN"),
        project_key=_get_env_value("JIRA_PROJECT"),
    )


def make_jira_client(settings: Optional[JiraSettings] = None) -> JIRA:
    """Construct an authenticated Jira client using the provided settings."""

    if settings is None:
        settings = get_jira_settings()
    return JIRA(server=settings.url, token_auth=settings.token)
