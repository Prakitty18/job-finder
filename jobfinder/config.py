from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

import yaml

PLATFORMS = ("greenhouse", "lever", "ashby", "smartrecruiters")
ENGINES = ("auto", "claude", "basic")


class ConfigError(Exception):
    pass


@dataclass
class Preferences:
    titles_include: List[str]
    titles_exclude: List[str] = field(default_factory=list)
    titles_priority: List[str] = field(default_factory=list)
    locations: List[str] = field(default_factory=list)
    include_remote: bool = True
    max_age_days: float = 14
    max_years_required: int = 2
    notes: str = ""


@dataclass
class Scoring:
    engine: str = "auto"
    model: str = "claude-opus-5-6"
    max_jobs_per_run: int = 40


@dataclass
class Company:
    name: str
    platform: str
    id: str


@dataclass
class Config:
    resume: Path
    preferences: Preferences
    scoring: Scoring
    companies: List[Company]


def _build(cls: Any, data: Any, where: str) -> Any:
    if not isinstance(data, dict):
        raise ConfigError(f"'{where}' should be a group of settings")
    unknown = set(data) - set(cls.__dataclass_fields__)
    if unknown:
        raise ConfigError(f"unknown setting in '{where}': {', '.join(sorted(map(str, unknown)))}")
    try:
        return cls(**data)
    except TypeError as error:
        raise ConfigError(f"'{where}' is incomplete: {error}") from error


def load(path: Path) -> Config:
    if not path.exists():
        raise ConfigError(f"{path} not found. Copy config.example.yaml to {path.name} and edit it.")
    try:
        raw: Dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML: {error}") from error
    for name in ("resume", "preferences", "companies"):
        if not raw.get(name):
            raise ConfigError(f"'{name}' is missing from {path.name}")
    config = Config(
        resume=(path.parent / Path(str(raw["resume"])).expanduser()).resolve(),
        preferences=_build(Preferences, raw["preferences"], "preferences"),
        scoring=_build(Scoring, raw.get("scoring") or {}, "scoring"),
        companies=[_build(Company, item, "companies") for item in raw["companies"]],
    )
    if config.scoring.engine not in ENGINES:
        raise ConfigError(f"scoring engine must be one of: {', '.join(ENGINES)}")
    for company in config.companies:
        if company.platform not in PLATFORMS:
            raise ConfigError(f"{company.name}: platform must be one of {', '.join(PLATFORMS)}")
    return config
