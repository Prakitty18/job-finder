"""Role profiles, title matching, experience limits and deal-breakers."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from jobfinder.config import ConfigError, Profile, load
from jobfinder.dealbreakers import find_dealbreaker
from jobfinder.filters import reject_reason, title_match
from jobfinder.matching import Matcher, judge_all, merge_same_ad
from jobfinder.models import Job, Match, Score
from jobfinder.scoring import CASED_SKILLS, SKILLS, Scorer, skills_in, skills_text

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parent.parent
SKILL_LINE = "Python, SQL, machine learning, statistics, Tableau, Airflow, Docker, AWS"


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    """The settings file that ships with the project, so its rules are what gets tested."""
    return {p.name: p.preferences for p in load(ROOT / "config.example.yaml").profiles}


def job(**changes):
    values = dict(company="Acme", platform="lever", board="acme", id="1", title="Data Scientist",
                  url="https://example.com/1", location="Berlin, Germany",
                  posted_at=NOW - timedelta(days=3), description=SKILL_LINE)
    values.update(changes)
    return Job(**values)


def matcher(name, prefs, resume=SKILL_LINE):
    return Matcher(Profile(name, Path("resume.txt"), prefs), Scorer(resume, prefs))


# The ten titles that keyword lists alone were missing.
@pytest.mark.parametrize("title", [
    "Decisioning Analyst", "Customer Intelligence Analyst", "Commercial Excellence Analyst",
    "AI Solutions Associate", "Business Intelligence Consultant", "Associate – Data & AI",
    "Consultant – Advanced Analytics", "Technology Transformation Analyst", "Product Strategy Associate",
    "Research Associate – AI", "Data Science Intern", "Graduate Programme - Data & Analytics",
])
def test_similar_titles_are_found(example, title):
    assert "variant" in {title_match(title, prefs) for prefs in example.values()}


@pytest.mark.parametrize("title, wanted", [
    ("Associate Product Manager", True), ("Technical Program Manager", True), ("Growth Manager I", True),
    ("Chief of Staff Associate", True), ("Founder's Office Associate", True), ("Risk Modelling Analyst", True),
    ("Senior Technical Product Manager", False), ("Sr. Business Analyst", False), ("Staff Data Scientist", False),
    ("Lead Data Engineer", False), ("Data Engineer Sênior", False), ("Director, Product Manager Tools", False), ("Data Entry Associate", False),
    ("Data Center Engineer", False), ("Accountant", False), ("Nurse", False),
])
def test_example_titles(example, title, wanted):
    reasons = [reject_reason(job(title=title), prefs, NOW) for prefs in example.values()]
    assert (None in reasons) is wanted, reasons


def test_worldwide_accepts_any_place(example):
    for place in ("Berlin, Germany", "Remote, US", "", "3 Locations"):
        assert reject_reason(job(location=place), example["data"], NOW) is None


@pytest.mark.parametrize("sentence, reason", [
    ("PhD in Computer Science required", "requires PhD"),
    ("- PhD in Physics or a related field", "requires PhD"),
    ("Master's or PhD in a quantitative field required", None),
    ("PhD preferred", None),
    ("You will work with PhDs and engineers", None),
    ("PhD or a recent publication in the field", None),
    ("Active enrollment in a Ph.D. or Master's program is required", None),
    ("Fluency in French, or fluency in German, or a background in AI", None),
    ("MBA from a top school is mandatory", "requires MBA"),
    ("MBA or B.Tech required", None),
    ("Must hold an active security clearance", "requires security clearance"),
    ("U.S. citizenship is required for this role", "requires US citizenship"),
    ("We hire regardless of race, religion or citizenship. All required checks apply.", None),
    ("We are unable to provide visa sponsorship for this position", "no visa sponsorship"),
    ("Must be authorized to work in the US without the need for sponsorship", "no visa sponsorship"),
    ("Visa sponsorship is available", None),
    ("We do sponsor visas!", None),
    ("Fluent in German and English", "requires foreign language"),
    ("English required, German is a plus", None),
    ("Fluent in English", None),
    ("This is an unpaid internship", "unpaid"),
    ("Up to 10 days of unpaid leave", None),
    ("Compensation is commission only", "commission only"),
    ("A refundable security deposit is needed before you join", "asks for money"),
    ("We never ask candidates to pay a registration fee", None),
    ("A training fee is required", "asks for money"),
])
def test_dealbreakers(example, sentence, reason):
    ad = job(description=f"Python and SQL.\n{sentence}")
    assert find_dealbreaker(ad, ad.description, example["data"]) == reason


@pytest.mark.parametrize("title, kept", [
    ("AI PhD Intern", False), ("Product Manager MBA Intern", False), ("AI Intern - BS/MS/PhD", True)])
def test_qualification_in_the_title(example, title, kept):
    assert (find_dealbreaker(job(title=title), SKILL_LINE, example["data"]) is None) is kept


def test_visa_rule_does_not_apply_at_home(example):
    ad = job(location="Pune, India", description="We do not offer visa sponsorship")
    assert find_dealbreaker(ad, ad.description, example["data"]) is None


def test_optional_section_is_not_a_requirement(example):
    ad = job(description=f"Requirements:\n{SKILL_LINE}\nNice to have:\nPhD in Statistics")
    assert isinstance(matcher("data", example["data"]).judge(ad, NOW), Score)


@pytest.mark.parametrize("years, skills, kept", [
    (3, SKILL_LINE, True), (4, SKILL_LINE, True),
    (6, SKILL_LINE, True),  # every skill matches: an exceptional fit
    (6, SKILL_LINE + ", Java, Kafka, Terraform, Scala", False),
    (6, "Python", False),  # one matching skill proves little
    (8, SKILL_LINE, False),
])
def test_experience_limit_and_exception(example, years, skills, kept):
    answer = matcher("data", example["data"]).judge(job(min_years=years, description=skills), NOW)
    assert isinstance(answer, Score) is kept
    if kept:
        assert answer.reason.startswith("Stretch") is (years > 4)


def test_similar_title_needs_matching_skills(example):
    judge = matcher("data", example["data"]).judge
    assert isinstance(judge(job(title="Decisioning Analyst"), NOW), Score)
    assert "few matching skills" in judge(job(title="Decisioning Analyst", description="Python"), NOW)


def test_job_that_fits_two_profiles_is_listed_once(example):
    matchers = [matcher(name, prefs) for name, prefs in example.items()]
    matches, _ = judge_all([job(title="Product Analyst"), job(id="2", title="Chef")], matchers, NOW)
    assert len(matches) == 1 and set(matches[0].profiles) == {"data", "business"}


def test_same_ad_in_many_cities_is_one_listing():
    ads = [job(id=str(n), location=place) for n, place in enumerate(["Berlin", "Pune, India", "Paris"])]
    (merged,) = merge_same_ad([Match(a, Score(50, "x"), True) for a in ads], ["India"])
    assert merged.job.location == "Pune, India" and len(merged.jobs) == 3
    assert "Berlin" in merged.places and "Paris" in merged.places


def test_skills_text_scores_like_the_resume():
    everything = set(SKILLS) | set(CASED_SKILLS)
    assert set(skills_in(skills_text(sorted(everything)))) == everything
    assert set(skills_in(skills_text(["Python", "R"]))) == {"Python", "R"}


def write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


COMPANIES = "companies: [{name: A, platform: lever, id: a}]\n"


def test_profiles_share_and_override_defaults(tmp_path):
    config = load(write(tmp_path, COMPANIES + "defaults: {max_age_days: 5, exclude_unpaid: true}\nprofiles:\n"
                        "  a: {resume: a.pdf, titles_include: [x]}\n  b: {resume: b.pdf, titles_include: [y], max_age_days: 9}"))
    a, b = config.profiles
    assert (a.preferences.max_age_days, b.preferences.max_age_days, b.preferences.exclude_unpaid) == (5, 9, True)
    assert a.resume.name == "a.pdf" and b.resume.parent == tmp_path.resolve()


def test_original_config_format_still_works(tmp_path):
    (profile,) = load(write(tmp_path, COMPANIES + "resume: r.pdf\npreferences: {titles_include: [x]}")).profiles
    assert profile.resume.name == "r.pdf" and profile.preferences.titles_include == ["x"]


@pytest.mark.parametrize("text, message", [
    ("profiles: {a: {titles_include: [x]}}", "resume"),
    ("profiles: {a: {resume: r.pdf}}", "titles_include"),
    ("profiles: {a: {resume: r.pdf, titles_include: [x], typo: 1}}", "typo"),
    ("profiles: {a: {resume: r.pdf, titles_include: [x], missing_qualifications: [Pilot]}}", "Pilot"),
    ("profiles: {a: {resume: r.pdf, titles_include: [x], title_variants: {topics: [x]}}}", "roles"),
])
def test_profile_mistakes_are_explained(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load(write(tmp_path, COMPANIES + text))
