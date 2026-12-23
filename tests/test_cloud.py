"""The sheet, Telegram, repeats, Workday and the cloud run. Nothing here touches the internet."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from jobfinder import cli, discover, notify, sources, store
from jobfinder.models import Job, Match, Score
from jobfinder.net import FetchError
from jobfinder.notify import MAX_JOBS, build_messages
from jobfinder.store import LocalStore, to_row

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def fresh_gate(monkeypatch):
    monkeypatch.setattr(sources, "_workday_gate", sources.PoliteGate(seconds_between=0))


def job(**changes):
    values = dict(company="Acme", platform="lever", board="acme", id="1", title="Data Scientist",
                  url="https://example.com/1", location="Pune, India", posted_at=NOW - timedelta(days=1),
                  description="Python and SQL")
    values.update(changes)
    return Job(**values)


def row(now=NOW, **changes):
    return to_row(Match(job(**changes), Score(50, "why"), True, ("data",)), now)


def test_reposted_job_is_a_repeat_until_it_is_old(tmp_path):
    memory = LocalStore(tmp_path / "jobs.db")
    memory.add([row()])
    known = memory.known()
    memory.close()
    repost = job(id="99")
    assert known.has(repost, NOW + timedelta(days=30))
    assert not known.has(repost, NOW + timedelta(days=90))
    assert known.has(job(), NOW + timedelta(days=900))  # the very same ad is never listed again
    assert not known.has(job(id="99", location="Delhi, India"), NOW)


def test_history_from_the_first_version_is_kept(tmp_path):
    import sqlite3
    old = sqlite3.connect(str(tmp_path / "jobs.db"))
    old.execute("CREATE TABLE shown (key TEXT PRIMARY KEY, company TEXT, title TEXT, url TEXT, first_shown TEXT)")
    old.execute("INSERT INTO shown VALUES (?, '', '', '', ?)", (job().key, NOW.isoformat()))
    old.commit()
    old.close()
    memory = LocalStore(tmp_path / "jobs.db")
    assert memory.known().has(job(), NOW)
    memory.close()


def test_local_sheet_is_readable_and_safe(tmp_path):
    memory = LocalStore(tmp_path / "jobs.db")
    memory.add([row(title='=HYPERLINK("http://bad")')])
    memory.add([row(title='=HYPERLINK("http://bad")')])
    memory.close()
    lines = memory.sheet.read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) == 2 and "'=HYPERLINK" in lines[1]


def test_messages_fit_telegram_and_escape_html():
    rows = [{**row(), "title": "<b>" + "x" * 140, "location": "y" * 150, "link": "https://e.com/?a=1&b=" + "z" * 200,
             "score": n} for n in range(40)]
    messages = build_messages(rows, "https://sheet")
    assert len(messages) > 1 and all(len(m) <= 4096 for m in messages)
    text = "".join(messages)
    assert "40 new jobs" in text and f"{40 - MAX_JOBS} more" in text and "&lt;b&gt;" in text and "https://sheet" in text


WORKDAY_LIST = {"total": 1, "jobPostings": [
    {"title": "Data Scientist", "externalPath": "/job/Pune/Data-Scientist_JR7", "locationsText": "2 Locations", "postedOn": "Posted 3 Days Ago"},
    {"bulletFields": []}]}
WORKDAY_JOB = {"jobPostingInfo": {"jobDescription": "<p>SQL</p>", "location": "Pune", "additionalLocations": ["Delhi"],
                                  "country": {"descriptor": "India"}, "startDate": "2026-12-20"}}


def test_workday_is_read(monkeypatch):
    asked = []

    def fake(url, payload=None, **_):
        asked.append(url)
        return WORKDAY_LIST if payload else WORKDAY_JOB
    monkeypatch.setattr(sources, "fetch_json", fake)
    (found,) = sources.list_jobs("Acme", "workday", "acme.wd5/Careers")
    assert (found.id, found.url) == ("JR7", "https://acme.wd5.myworkdayjobs.com/Careers/job/Pune/Data-Scientist_JR7")
    assert 2 < (datetime.now(timezone.utc) - found.posted_at).total_seconds() / 86400 < 4
    sources.load_description(found)
    assert asked[-1] == "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/Pune/Data-Scientist_JR7"
    assert found.location == "Pune, Delhi, India" and found.description == "SQL"
    assert found.posted_at == datetime(2026, 12, 20, tzinfo=timezone.utc)


@pytest.mark.parametrize("ages, pages", [
    (lambda n: n // 20, 5),  # pages of 0, 1, 2, 3 and 4 day old jobs: the last one ends it
    (lambda n: 0, 10),  # a very busy employer: stop at the limit
    (lambda n: 0 if n < 25 else None, 2),  # the list simply ends
])
def test_workday_reads_only_the_newest_pages(monkeypatch, ages, pages):
    asked = []

    def fake(url, payload=None, **_):
        asked.append(payload["offset"])
        numbers = [n for n in range(payload["offset"], payload["offset"] + 20) if ages(n) is not None]
        return {"jobPostings": [{"title": "x", "externalPath": f"/job/x_{n}", "postedOn": f"Posted {ages(n)} Days Ago"}
                                for n in numbers]}
    monkeypatch.setattr(sources, "fetch_json", fake)
    sources.list_jobs("Acme", "workday", "acme.wd5/Careers")
    assert asked == [20 * n for n in range(pages)]


def test_workday_is_left_alone_when_it_objects(monkeypatch):
    asked = []

    def refuse(url, **options):
        asked.append(url)
        assert options["retries"] == 0
        error = FetchError("HTTP 429")
        error.status = 429
        raise error
    monkeypatch.setattr(sources, "fetch_json", refuse)
    gate = sources.PoliteGate(seconds_between=0)
    for board in ("a.wd5/x", "a.wd5/x", "b.wd5/y", "c.wd12/z", "c.wd12/z"):
        with pytest.raises(FetchError):
            gate.fetch_json(board, board)
    assert asked == ["a.wd5/x", "c.wd12/z"]  # one try for each server group, then none


def test_requests_to_workday_are_spread_out(monkeypatch):
    monkeypatch.setattr(sources, "fetch_json", lambda url, **_: {})
    gate, start = sources.PoliteGate(seconds_between=0.02), sources.time.monotonic()
    for _ in range(6):
        gate.fetch_json("a.wd5/x", "https://a")
    assert sources.time.monotonic() - start >= 0.09


def test_each_ad_is_read_only_once(cloud, monkeypatch):
    reads, broken = [], [True]

    def read(ad):
        reads.append(ad.id)
        if broken[0]:
            raise FetchError("HTTP 429")
        ad.description = "Python. 9+ years of experience."
    cloud.jobs = [job(description="", posted_at=datetime.now(timezone.utc))]
    monkeypatch.setattr(cli, "list_jobs", lambda *_: [Job(**vars(j)) for j in cloud.jobs])
    monkeypatch.setattr(cli, "load_description", read)
    assert cli.main(cloud.command) == 0  # could not be opened: tried again next time
    broken[0] = False
    assert cli.main(cloud.command) == 0 and cli.main(cloud.command) == 0
    assert len(reads) == 2 and not cloud.rows  # turned down from memory in the third run


def test_job_is_listed_unchecked_after_a_day_of_refusals(tmp_path, monkeypatch):
    from jobfinder.ads import AdCache
    from jobfinder.config import Preferences, Profile
    from jobfinder.matching import Matcher
    from jobfinder.scoring import Scorer

    def refuse(_):
        raise FetchError("HTTP 429")
    monkeypatch.setattr(cli, "load_description", refuse)
    prefs = Preferences(titles_include=["data scientist"], locations=["worldwide"])
    matchers = [Matcher(Profile("data", tmp_path, prefs), Scorer("Python", prefs))]

    def search(when):
        ads = AdCache(tmp_path / "ads.db", when)
        try:
            return cli.shortlist([job(description="")], matchers, when, ads)
        finally:
            ads.close()
    for hours in (0, 3, 23):
        matches, dropped = search(NOW + timedelta(hours=hours))
        assert not matches and dropped["could not be opened (will retry)"] == 1
    (match,), _ = search(NOW + timedelta(hours=24))
    assert match.score.reason.startswith("Unchecked")


def test_too_many_requests_waits_as_asked(monkeypatch):
    import io
    import urllib.error
    from jobfinder import net
    waits = []

    def refuse(*_, **__):
        raise urllib.error.HTTPError("https://x", 429, "slow down", {"Retry-After": "7"}, io.BytesIO())
    monkeypatch.setattr(net.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(net.time, "sleep", waits.append)
    with pytest.raises(FetchError, match="429"):
        net.fetch("https://x")
    assert waits == [7, 7]
    with pytest.raises(FetchError) as refused:
        net.fetch("https://x", retries=0)
    assert refused.value.status == 429 and len(waits) == 2


@pytest.mark.parametrize("text, days", [("Posted Today", 0), ("Posted Yesterday", 1), ("Posted 30+ Days Ago", 31), ("", None)])
def test_workday_dates(text, days):
    assert sources._workday_date(text, NOW) == (None if days is None else NOW - timedelta(days=days))


def test_workday_links_are_recognised():
    page = '<a href="https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/1">x</a> https://b.wd1.myworkdayjobs.com/wday/cxs'
    assert discover.boards_in(page) == [("workday", "acme.wd5/Careers")]


class FakeCloud:
    """Stands in for the Google Sheet and Telegram."""

    def __init__(self):
        self.rows, self.messages, self.check_ins, self.telegram_down = [], [], [], False

    def answer(self, url, payload=None, **_):
        if "telegram" in url:
            if self.telegram_down:
                raise FetchError("HTTP 500")
            self.messages.append(payload["text"])
            return {"ok": True}
        if payload["secret"] != "s3cret":
            return {"ok": False, "error": "wrong secret"}
        action = payload["action"]
        if action == "known":
            return {"ok": True, "link": "https://sheet", "rows": [[r["id"], r["first_seen"]] for r in self.rows]}
        if action == "add":
            self.rows += [dict(r) for r in payload["rows"]]
        elif action == "pending":
            return {"ok": True, "rows": [r for r in self.rows if not r["alerted_at"]]}
        elif action == "mark_alerted":
            for r in self.rows:
                if r["id"] in payload["ids"]:
                    r["alerted_at"] = payload["at"]
        elif action == "check_in":
            self.check_ins.append(payload)
        return {"ok": True}


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    (tmp_path / "data.txt").write_text("Python SQL machine learning " * 20)
    (tmp_path / "config.yaml").write_text(
        "profiles: {data: {resume: data.pdf, titles_include: [data scientist], locations: [worldwide]}}\n"
        "companies: [{name: Acme, platform: lever, id: acme}]")
    fake = FakeCloud()
    monkeypatch.setattr(store, "fetch_json", fake.answer)
    monkeypatch.setattr(notify, "fetch_json", fake.answer)
    for name, value in {"ROLE_RADAR_SHEET_URL": "https://script", "ROLE_RADAR_SHEET_SECRET": "s3cret",
                        "TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}.items():
        monkeypatch.setenv(name, value)
    fake.jobs = [job(posted_at=datetime.now(timezone.utc))]
    monkeypatch.setattr(cli, "list_jobs", lambda *_: list(fake.jobs))
    fake.command = ["run", "--cloud", "--config", str(tmp_path / "config.yaml")]
    return fake


def test_cloud_run_lists_and_alerts_each_job_once(cloud, capsys):
    assert cli.main(cloud.command) == 0 and cli.main(cloud.command) == 0
    assert len(cloud.rows) == 1 and len(cloud.messages) == 1 and len(cloud.check_ins) == 2
    assert "Data Scientist" in cloud.messages[0]
    assert "Data Scientist" not in capsys.readouterr().out  # cloud logs can be public


def test_failed_alert_is_sent_by_the_next_run(cloud):
    cloud.telegram_down = True
    assert cli.main(cloud.command) == 2
    assert len(cloud.rows) == 1 and not cloud.check_ins  # listed, not alerted, and the watchdog is not reassured
    cloud.telegram_down = False
    assert cli.main(cloud.command) == 0
    assert len(cloud.rows) == 1 and len(cloud.messages) == 1


def test_nothing_is_sent_when_the_sheet_is_unreachable(cloud, monkeypatch, capsys):
    monkeypatch.setenv("ROLE_RADAR_SHEET_SECRET", "wrong")
    assert cli.main(cloud.command) == 2
    assert not cloud.messages and "wrong secret" in capsys.readouterr().err


def test_cloud_run_needs_its_settings(cloud, monkeypatch, capsys):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    assert cli.main(cloud.command) == 2
    assert "README" in capsys.readouterr().err


def test_workflow_only_uses_known_settings():
    text = (ROOT / ".github/workflows/find-jobs.yml").read_text(encoding="utf-8")
    steps = yaml.safe_load(text)["jobs"]["search"]["steps"]
    search = next(s for s in steps if "--cloud" in s.get("run", ""))
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "jobfinder").glob("*.py"))
    assert all(f'"{name}"' in code for name in search["env"])


# ---- the Google script, run for real in Node against a pretend spreadsheet ----

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const sheets = {}, props = { SECRET: 's', TELEGRAM_BOT_TOKEN: 't', TELEGRAM_CHAT_ID: '1' }, sent = [];
let clock = Date.parse('2026-12-23T00:00:00Z');
const chain = (extra = {}) => new Proxy(extra, { get: (o, k) => k in o ? o[k] : () => chain(extra) });
function makeSheet() {
  const grid = [];
  const sheet = {
    grid, getLastRow: () => grid.length, getLastColumn: () => Math.max(...grid.map((r) => r.length)),
    getMaxRows: () => 5, insertRowsAfter() {}, setFrozenRows() {}, appendRow: (r) => grid.push(r), deleteRows: (s, n) => grid.splice(s - 1, n),
    getRange: (r, c, h, w) => chain({
      getValues: () => Array.from({ length: h }, (_, i) => Array.from({ length: w }, (_, j) => (grid[r - 1 + i] || [])[c - 1 + j] ?? '')),
      setValues(v) { v.forEach((line, i) => line.forEach((x, j) => { (grid[r - 1 + i] ??= [])[c - 1 + j] = typeof x === 'string' ? x.replace(/^'/, '') : x; })); return chain(); },
    }),
  };
  return sheet;
}
const book = { getSheetByName: (n) => sheets[n] || null, insertSheet: (n) => (sheets[n] = makeSheet()), getUrl: () => 'https://sheet' };
class FakeDate extends Date { constructor(...a) { super(...(a.length ? a : [clock])); } static now() { return clock; } }
const context = {
  Date: FakeDate, JSON, Object, Set, Number, String, Math, Error,
  SpreadsheetApp: { getActive: () => book, newDataValidation: () => chain() },
  ScriptApp: { getProjectTriggers: () => [], deleteTrigger() {}, newTrigger: () => chain() },
  PropertiesService: { getScriptProperties: () => ({ getProperty: (k) => props[k] ?? null, setProperty: (k, v) => { props[k] = v; }, deleteProperty: (k) => { delete props[k]; } }) },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  ContentService: { MimeType: { JSON: 1 }, createTextOutput: (t) => ({ text: t, setMimeType() { return this; } }) },
  UrlFetchApp: { fetch: (u, o) => sent.push(JSON.parse(o.payload).text) },
};
vm.createContext(context); vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
const post = (action, data = {}, secret = 's') => JSON.parse(context.doPost({ postData: { contents: JSON.stringify({ secret, action, ...data }) } }).text);
const row = JSON.parse(process.argv[3]);
const out = {};
out.before = post('known');
context.setup();
out.wrong = post('known', {}, 'nope');
out.unknown = post('constructor');
out.added = [post('add', { rows: [row] }).added, post('add', { rows: [row] }).added];
out.known = post('known');
out.pending = post('pending').rows;
post('mark_alerted', { ids: [row.id], at: 'now' });
out.pendingAfter = post('pending').rows.length;
out.status = sheets.Listings.grid[1][sheets.Listings.grid[0].indexOf('Status')];
sent.length = 0;
const hours = (n) => { for (let i = 0; i < n; i++) { clock += 3600000; context.checkLate(); } };
hours(4); out.quiet = sent.length;
hours(3); out.warned = sent.length;
hours(24); out.reminded = sent.length;
post('check_in', { checked: 5, new: 1, unreachable: '' }); out.recovered = sent[sent.length - 1];
hours(4); out.final = sent.length;
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_google_script(tmp_path):
    harness = tmp_path / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")
    listed = row(title="=1+1")
    result = subprocess.run(["node", str(harness), str(ROOT / "google" / "Code.gs"), json.dumps(listed)],
                            capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert "setup()" in out["before"]["error"]
    assert out["wrong"] == {"ok": False, "error": "wrong secret"} and not out["unknown"]["ok"]
    assert out["added"] == [1, 0]
    assert out["known"]["rows"] == [[listed["id"], listed["first_seen"]]] and out["known"]["link"] == "https://sheet"
    assert out["pending"][0]["title"] == "=1+1" and out["pendingAfter"] == 0 and out["status"] == "New"
    assert (out["quiet"], out["warned"], out["reminded"]) == (0, 1, 2)
    assert "running again" in out["recovered"] and out["final"] == 3


def test_script_and_python_agree_on_columns():
    script = (ROOT / "google" / "Code.gs").read_text(encoding="utf-8")
    block = script[script.index("const COLUMNS"):script.index("};", script.index("const COLUMNS"))]
    assert set(re.findall(r": '(\w+)'", block)) == set(store.COLUMNS) | {"status", "notes"}
