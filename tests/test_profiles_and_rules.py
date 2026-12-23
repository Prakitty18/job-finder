"""Role profiles, title matching, experience limits and deal-breakers."""

import pytest

from jobfinder.config import ConfigError, load
from jobfinder.scoring import CASED_SKILLS, SKILLS, skills_in, skills_text


def test_skills_text_scores_like_the_resume():
    everything = set(SKILLS) | set(CASED_SKILLS)
    assert set(skills_in(skills_text(sorted(everything)))) == everything
    assert set(skills_in(skills_text(["Python", "R"]))) == {"Python", "R"}


def write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


COMPANIES = "companies: [{name: A, platform: lever, id: a}]\n"


def test_original_config_format_still_works(tmp_path):
    (profile,) = load(write(tmp_path, COMPANIES + "resume: r.pdf\npreferences: {titles_include: [x]}")).profiles
    assert profile.resume.name == "r.pdf" and profile.preferences.titles_include == ["x"]


@pytest.mark.parametrize("text, message", [
    ("profiles: {a: {titles_include: [x]}}", "resume"),
    ("profiles: {a: {resume: r.pdf}}", "titles_include"),
    ("profiles: {a: {resume: r.pdf, titles_include: [x], typo: 1}}", "typo"),
    ("profiles: {a: {resume: r.pdf, titles_include: [x], title_variants: {topics: [x]}}}", "roles"),
])
def test_profile_mistakes_are_explained(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load(write(tmp_path, COMPANIES + text))
