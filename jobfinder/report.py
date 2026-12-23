import html
from datetime import datetime
from typing import Dict, List, NamedTuple

from .models import Job, Score


class Match(NamedTuple):
    job: Job
    score: Score
    is_new: bool


def age(job: Job, now: datetime) -> str:
    days = max(0, (now - job.posted_at).days) if job.posted_at else None
    if days is None:
        return "date unknown"
    return "today" if days == 0 else "1 day ago" if days == 1 else f"{days} days ago"


_STYLE = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1f21;--mute:#61666c;--line:#e2e3e0;--accent:#0b5cad;--new:#0f7a45}
@media(prefers-color-scheme:dark){:root{--bg:#16181a;--card:#1f2225;--ink:#eceded;--mute:#a2a8ae;--line:#33373b;--accent:#7db7f5;--new:#6fd6a0}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:820px;margin:auto;padding:32px 20px 64px}h1{font-size:1.6rem;margin:0 0 4px}
.mute{color:var(--mute)}.warn{border-left:3px solid #c77700;padding:4px 12px;margin:16px 0}
article{display:grid;grid-template-columns:56px 1fr;gap:16px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:14px 0}
.score{font-size:1.5rem;font-weight:650;text-align:right;font-variant-numeric:tabular-nums}
h2{font-size:1.08rem;margin:0}h2 a{color:var(--accent)}p{margin:6px 0 0}.new{color:var(--new);font-weight:650;font-size:.85rem}
.small{font-size:.92rem}
"""


def render_html(matches: List[Match], failures: Dict[str, str], unscored: int, engine: str,
                checked: int, companies: int, days: float, now: datetime) -> str:
    esc = html.escape
    how = "Claude read each posting against your resume" if engine == "claude" else \
        "basic keyword match, a rough guide only"
    new = sum(m.is_new for m in matches)
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Job matches {now:%d %b %Y}</title><style>{_STYLE}</style></head><body><main>",
        f"<h1>{len(matches)} job match{'' if len(matches) == 1 else 'es'}, {new} new</h1>",
        f"<p class='mute'>{now.astimezone():%d %b %Y, %H:%M}. Checked {checked:,} open jobs at {companies} "
        f"companies, posted in the last {days:g} days. Scores: {how}.</p>",
    ]
    if failures:
        listed = "; ".join(f"{esc(name)} ({esc(reason)})" for name, reason in failures.items())
        parts.append(f"<p class='warn'>Could not read: {listed}. Their jobs are missing here.</p>")
    if unscored:
        parts.append(f"<p class='warn'>{unscored} more suitable jobs were not scored this time.</p>")
    if not matches:
        parts.append("<p>No jobs matched. Try more days, titles or locations in config.yaml.</p>")
    for job, score, is_new in matches:
        url = job.url if job.url.lower().startswith(("https://", "http://")) else "#"
        facts = [job.company, job.location or "Location not stated", f"posted {age(job, now)}"]
        parts.append(
            f"<article><div class='score'>{score.score}</div><div>"
            f"<h2><a href='{esc(url, quote=True)}' target='_blank' rel='noopener noreferrer'>{esc(job.title)}</a>"
            f"{' <span class=new>New</span>' if is_new else ''}</h2>"
            f"<p class='mute small'>{esc(' · '.join(facts))}</p><p>{esc(score.reason)}</p>"
        )
        if score.matches:
            parts.append(f"<p class='small'><b>You have:</b> {esc(', '.join(score.matches))}</p>")
        if score.gaps:
            parts.append(f"<p class='small'><b>Gaps:</b> {esc(', '.join(score.gaps))}</p>")
        parts.append("</div></article>")
    parts.append("</main></body></html>")
    return "".join(parts)


def render_text(matches: List[Match], now: datetime, limit: int) -> str:
    lines = []
    for job, score, is_new in matches[:limit]:
        lines.append(f"{score.score:>3}  {job.title} | {job.company} | {job.location} | {age(job, now)}{'  [new]' if is_new else ''}")
        lines.append(f"     {job.url}")
    return "\n".join(lines)
