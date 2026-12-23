from datetime import datetime, timedelta, timezone

import pytest

from jobfinder import cli, discover, schedule, sources
from jobfinder.config import Company, Config, ConfigError, Preferences, load
from jobfinder.filters import reject_reason, required_years
from jobfinder.models import Job, Match, Score
from jobfinder.net import FetchError
from jobfinder.report import render_html
from jobfinder.resume import ResumeError, read_resume
from jobfinder.schedule import ScheduleError
from jobfinder.scoring import Scorer, skills_in
from jobfinder.store import LocalStore, to_row
from jobfinder.text import first_phrase, html_to_text

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
PREFS = Preferences(
    titles_include=["data scientist", "AI/ML", "software engineer", "SDE"],
    titles_exclude=["senior", "sr", "II", "2"], titles_priority=["data scientist"],
    locations=["India", "Bengaluru"], max_age_days=14, max_years_required=2,
)


def job(**changes):
    values = dict(company="Acme", platform="lever", board="acme", id="1", title="Data Scientist",
                  url="https://example.com/1", location="Bengaluru, India",
                  posted_at=NOW - timedelta(days=3), description="Python and SQL")
    values.update(changes)
    return Job(**values)


@pytest.mark.parametrize("changes, reason", [
    ({}, None),
    ({"title": "AI/ML Engineer"}, None),
    ({"title": "SDE-1, Payments"}, None),
    ({"title": "Sr. Data Scientist"}, "too senior or excluded title"),
    ({"title": "Software Engineer II"}, "too senior or excluded title"),
    ({"title": "SDE-2"}, "too senior or excluded title"),
    ({"title": "Accountant"}, "different role"),
    ({"location": "Indianapolis, Indiana"}, "other location"),
    ({"location": "Remote, US", "remote": True}, "other location"),
    ({"location": "Remote", "remote": True}, None),
    ({"location": "Remote - India", "remote": True}, None),
    ({"posted_at": NOW - timedelta(days=15)}, "too old"),
    ({"posted_at": None}, "no posting date"),
])
def test_filters(changes, reason):
    assert reject_reason(job(**changes), PREFS, NOW) == reason


@pytest.mark.parametrize("text, years", [
    ("3+ years of experience in Python", 3),
    ("2-4 years of relevant work experience, and 1+ years experience with Spark", 2),
    ("Experience: 0 – 2 yrs", 0),
    ("Minimum 5 years' hands-on experience", 5),
    ("We have been around for 10 years. You have 1 year of experience.", 1),
    ("Experience\n3-5 years in analytics", 3),
    ("3+ yrs. of experience", 3),
    ("B.E/B.Tech in CS/IS/AI&ML\n5+ years\nBosch", 5),
    ("What You Bring: 2–4 years in analytics engineering", 2),
    ("Join a company with 20+ years of innovation", None),
    ("Bachelor of Technology, 4 years", None),
    ("A 4 year degree in engineering", None),
    ("No numbers here", None),
])
def test_required_years(text, years):
    assert required_years(text) == years


def test_required_years_in_title():
    assert required_years("Great team", "Full Stack Developer_.NET_7 to 8 yrs") == 7


def test_everyday_words_are_not_skills():
    text = "You will excel at this. React to the rest of the team, spark joy, and own R&D this spring."
    assert skills_in(text) == []
    assert {"Excel", "React", "REST APIs", "Spark", "R"} <= set(skills_in("Excel, React.js, REST APIs, PySpark, R, C"))


def test_score_prefers_better_fit():
    scorer = Scorer("Python SQL PyTorch NLP machine learning", PREFS)
    good = scorer.score(job(description="Python, SQL, PyTorch, NLP and machine learning"))
    weak = scorer.score(job(title="Software Engineer", description="Java, Kafka, Kubernetes, Golang", min_years=2))
    assert 0 <= weak.score < good.score <= 100
    assert "Java" in weak.gaps and "Python" in good.matches


def test_score_marks_down_senior_wording():
    scorer = Scorer("Python SQL", PREFS)
    plain = scorer.score(job(description="Python, SQL"))
    senior = scorer.score(job(description="Python, SQL. Extensive years of hands-on industry experience"))
    assert senior.score < plain.score and "experienced hire" in senior.reason


def test_score_rewards_entry_level_jobs():
    scorer = Scorer("Python SQL", PREFS)
    unstated = scorer.score(job())
    for changes in ({"title": "Data Scientist Intern"}, {"description": "Python and SQL. Freshers welcome."}, {"min_years": 0}):
        assert scorer.score(job(**changes)).score > unstated.score
    assert scorer.score(job(min_years=2)).score < unstated.score
    # A stated requirement wins over a passing mention of new graduates.
    assert "asks for 2+" in scorer.score(job(min_years=2, description="Python. Mentor new grads.")).reason


def test_optional_skills_count_less():
    scorer = Scorer("Python SQL", PREFS)
    must = scorer.score(job(description="Requirements:\nPython\nSQL\nKubernetes\nTerraform"))
    nice = scorer.score(job(description="Requirements:\nPython\nSQL\nNice to have:\nKubernetes\nTerraform"))
    after = scorer.score(job(description="Nice to have:\nKubernetes\nRequirements:\nPython\nSQL\nTerraform"))
    assert must.score < after.score < nice.score
    assert "Terraform" in nice.gaps


def test_resume_files(tmp_path):
    words = "Python SQL and AWS (S3) " * 12
    stream = b"BT /F1 6 Tf 10 100 Td (" + words.replace("(", "\\(").replace(")", "\\)").encode() + b") Tj ET"
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(
        b"%%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 2000 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        b"4 0 obj<</Length %d>>stream\n%s\nendstream endobj\n"
        b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%%%EOF" % (len(stream), stream))
    assert "AWS (S3)" in read_resume(pdf)
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf")
    (tmp_path / "short.txt").write_text("hi")
    (tmp_path / "r.docx").write_text("x")
    for name in ("broken.pdf", "short.txt", "r.docx", "missing.pdf"):
        with pytest.raises(ResumeError):
            read_resume(tmp_path / name)


def test_text_helpers():
    assert html_to_text("&lt;p&gt;A &amp;amp; B&lt;/p&gt;&lt;li&gt;C&lt;/li&gt;", escaped=True) == "A & B\nC"
    assert html_to_text("<style>x{}</style><p>Hi</p>") == "Hi"
    assert first_phrase("Machine Learning Engineers", ["machine learning engineer"])
    assert not first_phrase("Email specialist", ["ai"])


FEEDS = {
    "greenhouse": {"jobs": [{"id": 7, "title": " Data Scientist ", "absolute_url": "https://g/7",
                             "location": {"name": "Pune"}, "first_published": "2026-12-20T03:00:00-05:00",
                             "updated_at": "2026-12-22T03:00:00-05:00"}]},
    "lever": [{"id": "7", "text": "Data Scientist", "hostedUrl": "https://g/7", "country": "IN",
               "categories": {"location": "multiple"}, "createdAt": 1797753600000,
               "descriptionPlain": "Intro", "lists": [{"text": "Need", "content": "<li>SQL</li>"}]}],
    "ashby": {"jobs": [{"id": "7", "title": "Data Scientist", "jobUrl": "https://g/7", "location": "Pune",
                        "publishedAt": "2026-12-20T08:00:00.159+00:00", "isRemote": False,
                        "address": {"postalAddress": {"addressCountry": "India"}}, "descriptionPlain": "x"},
                       {"id": "8", "title": "Hidden", "jobUrl": "https://g/8", "isListed": False}]},
    "smartrecruiters": {"totalFound": 1, "content": [{"id": 7, "name": "Data Scientist",
                        "releasedDate": "2026-12-20T08:00:00.026Z", "location": {"fullLocation": "Pune, MH, India"}}]},
}


@pytest.mark.parametrize("platform", sorted(FEEDS))
def test_every_platform_is_read_the_same_way(platform, monkeypatch):
    monkeypatch.setattr(sources, "fetch_json", lambda url: FEEDS[platform])
    (found,) = sources.list_jobs("Acme", platform, "acme")
    assert (found.title, found.id) == ("Data Scientist", "7")
    assert found.posted_at == datetime(2026, 12, 20, 8, 0, 0, found.posted_at.microsecond, timezone.utc)
    assert "Pune" in found.location or "India" in found.location
    if platform == "lever":
        assert "SQL" in found.description


def test_changed_feed_is_reported_not_crashed(monkeypatch):
    monkeypatch.setattr(sources, "fetch_json", lambda url: {"unexpected": True})
    for platform in FEEDS:
        with pytest.raises(FetchError):
            sources.list_jobs("Acme", platform, "acme")


def test_smartrecruiters_reads_every_page(monkeypatch):
    def page(url):
        start = int(url.split("offset=")[1])
        items = [{"id": n, "name": "x", "location": {}} for n in range(start, min(start + 100, 150))]
        return {"totalFound": 150, "content": items}
    monkeypatch.setattr(sources, "fetch_json", page)
    assert len({j.id for j in sources.list_jobs("Acme", "smartrecruiters", "acme")}) == 150


def test_report_escapes_untrusted_text_and_links():
    bad = job(title="<script>alert(1)</script>", url="javascript:alert(1)")
    page = render_html([Match(bad, Score(50, "<b>x</b>"), True)], {"Beta": "HTTP 500"}, 10, 1, 14, NOW)
    assert "<script>" not in page and "javascript:" not in page and "<b>x</b>" not in page
    assert "Beta (HTTP 500)" in page


def test_board_links_are_recognised():
    page = """<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>
      <a href="https://jobs.lever.co/beta/123">x</a> "https:\\/\\/jobs.ashbyhq.com\\/gamma"
      <a href="https://careers.smartrecruiters.com/Delta?x=1">y</a>"""
    assert set(discover.boards_in(page)) == {
        ("greenhouse", "acme"), ("lever", "beta"), ("ashby", "gamma"), ("smartrecruiters", "Delta")}


def test_discover_follows_careers_link(monkeypatch):
    pages = {"https://acme.com": '<a href="/team/join-us">Join us</a>',
             "https://acme.com/team/join-us": '<a href="https://jobs.lever.co/acme">Roles</a>'}

    def fake_fetch(url, **_):
        if url in pages:
            return pages[url], url
        raise FetchError("HTTP 404")
    monkeypatch.setattr(discover, "fetch", fake_fetch)
    monkeypatch.setattr(discover, "list_jobs", lambda *_: [job()])
    board, _ = discover.discover("acme.com")
    assert (board.platform, board.id) == ("lever", "acme")


def test_new_badge_appears_once(tmp_path):
    store = LocalStore(tmp_path / "jobs.db")
    assert not store.known().has(job(), NOW)
    store.add([to_row(Match(job(), Score(50, "x"), True), NOW)])
    assert store.known().has(job(), NOW) and not store.known().has(job(id="2", title="Other"), NOW)
    store.close()


def test_config_errors_are_readable(tmp_path):
    path = tmp_path / "config.yaml"
    with pytest.raises(ConfigError, match="not found"):
        load(path)
    path.write_text("resume: r.pdf\npreferences: {titles_include: [x], typo: 1}\ncompanies: [{name: A, platform: lever, id: a}]")
    with pytest.raises(ConfigError, match="typo"):
        load(path)


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A complete setup with one fake company, for running real commands."""
    for name in ("ROLE_RADAR_SHEET_URL", "ROLE_RADAR_SHEET_SECRET", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)  # tests must never write to the real sheet or chat
    (tmp_path / "resume.txt").write_text("Python SQL machine learning " * 20)
    (tmp_path / "config.yaml").write_text(
        "resume: resume.txt\npreferences: {titles_include: [data scientist], locations: [India]}\n"
        "companies: [{name: Acme, platform: lever, id: acme}]")
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    fresh = job(posted_at=datetime.now(timezone.utc) - timedelta(days=1))
    monkeypatch.setattr(cli, "list_jobs", lambda *_: [fresh])
    return tmp_path, opened


def test_daily_run_opens_only_new_jobs(project):
    folder, opened = project
    command = ["run", "--daily", "--config", str(folder / "config.yaml")]
    assert cli.main(command) == 0
    assert len(opened) == 1 and opened[0].startswith("file://")
    assert cli.main(command) == 0
    assert len(opened) == 1 and len(list((folder / "reports").iterdir())) == 1  # nothing new: no page


def test_normal_run_does_not_open_a_browser(project, capsys):
    folder, opened = project
    assert cli.main(["run", "--config", str(folder / "config.yaml")]) == 0
    assert not opened and "https://example.com/1" in capsys.readouterr().out


def test_daily_run_waits_for_internet(project, monkeypatch):
    folder, opened = project
    tries = []

    def flaky(*_):
        tries.append(1)
        if len(tries) < 3:
            raise FetchError("offline")
        return [job(posted_at=datetime.now(timezone.utc))]
    monkeypatch.setattr(cli, "list_jobs", flaky)
    assert cli.main(["run", "--daily", "--config", str(folder / "config.yaml")]) == 0
    assert len(tries) == 3 and len(opened) == 1


def test_offline_run_fails_clearly(project, monkeypatch, capsys):
    folder, _ = project

    def offline(*_):
        raise FetchError("offline")
    monkeypatch.setattr(cli, "list_jobs", offline)
    assert cli.main(["run", "--daily", "--config", str(folder / "config.yaml")]) == 1
    assert "internet" in capsys.readouterr().out


def test_schedule_contents(tmp_path):
    plist = schedule.build_plist("7:05", tmp_path / "config.yaml")
    assert plist["StartCalendarInterval"] == {"Hour": 7, "Minute": 5}
    assert plist["ProgramArguments"][1:5] == ["-m", "jobfinder", "run", "--daily"]
    for bad in ("25:00", "9", "09:75", "nine"):
        with pytest.raises(ScheduleError):
            schedule.build_plist(bad, tmp_path / "config.yaml")


def test_no_paid_services():
    """This project must stay free: no AI SDKs or paid APIs may be added."""
    import pathlib
    root = pathlib.Path(cli.__file__).parent
    text = (root.parent / "requirements.txt").read_text() + "".join(p.read_text(encoding="utf-8") for p in root.glob("*.py"))
    for name in ("anthropic", "openai", "api_key", "API_KEY"):
        assert name not in text
