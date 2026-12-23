from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

PLATFORMS = ("greenhouse", "lever", "ashby", "smartrecruiters", "workday")


class ConfigError(Exception):
    pass


@dataclass
class TitleVariants:
    """Accept unlisted titles that pair a topic with a role, such as 'Associate - Data & AI'."""
    topics: List[str]
    roles: List[str]
    min_skill_matches: int = 4  # the ad must also name this many skills from your resume


@dataclass
class Preferences:
    titles_include: List[str]
    titles_exclude: List[str] = field(default_factory=list)
    titles_priority: List[str] = field(default_factory=list)
    title_variants: Optional[TitleVariants] = None
    exclude_senior_titles: bool = False
    locations: List[str] = field(default_factory=list)  # "worldwide" accepts every location
    home_locations: List[str] = field(default_factory=list)  # where you need no visa
    include_remote: bool = True
    max_age_days: float = 14
    preferred_years: int = 1
    max_years_required: int = 2
    stretch_max_years: int = 0  # 0 turns off the "exceptional fit" exception
    stretch_min_match: float = 0.8
    exclude_unpaid: bool = False
    missing_qualifications: List[str] = field(default_factory=list)


@dataclass
class Profile:
    name: str
    resume: Path
    preferences: Preferences


@dataclass
class Company:
    name: str
    platform: str
    id: str


@dataclass
class Config:
    profiles: List[Profile]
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


def _build_profile(name: str, settings: Any, defaults: Dict[str, Any], folder: Path) -> Profile:
    from .dealbreakers import QUALIFICATIONS

    if not isinstance(settings, dict):
        raise ConfigError(f"'{name}' should be a group of settings")
    merged = {**defaults, **settings}
    resume = merged.pop("resume", None)
    if not resume:
        raise ConfigError(f"'resume' is missing from '{name}'")
    if not merged.get("titles_include"):
        raise ConfigError(f"'titles_include' is missing from '{name}'")
    if merged.get("title_variants"):
        merged["title_variants"] = _build(TitleVariants, merged["title_variants"], f"{name}: title_variants")
    preferences = _build(Preferences, merged, name)
    unknown = set(preferences.missing_qualifications) - set(QUALIFICATIONS)
    if unknown:
        raise ConfigError(
            f"'{name}': unknown missing_qualifications: {', '.join(sorted(map(str, unknown)))}. "
            f"Choose from: {', '.join(QUALIFICATIONS)}"
        )
    return Profile(name, (folder / Path(str(resume)).expanduser()).resolve(), preferences)


def load(path: Path) -> Config:
    if not path.exists():
        raise ConfigError(f"{path} not found. Copy config.example.yaml to {path.name} and edit it.")
    try:
        raw: Dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML: {error}") from error
    if not raw.get("profiles"):  # the original format: one resume and one set of preferences
        for name in ("resume", "preferences"):
            if not raw.get(name):
                raise ConfigError(f"'profiles' (or '{name}') is missing from {path.name}")
        if not isinstance(raw["preferences"], dict):
            raise ConfigError("'preferences' should be a group of settings")
        raw["profiles"] = {"preferences": {"resume": raw["resume"], **raw["preferences"]}}
    if not raw.get("companies"):
        raise ConfigError(f"'companies' is missing from {path.name}")
    if not isinstance(raw["profiles"], dict):
        raise ConfigError("'profiles' should be a group of named profiles")
    defaults = raw.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ConfigError("'defaults' should be a group of settings")
    config = Config(
        profiles=[_build_profile(str(n), s, defaults, path.parent) for n, s in raw["profiles"].items()],
        companies=[_build(Company, item, "companies") for item in raw["companies"]],
    )
    for company in config.companies:
        if company.platform not in PLATFORMS:
            raise ConfigError(f"{company.name}: platform must be one of {', '.join(PLATFORMS)}")
    return config
