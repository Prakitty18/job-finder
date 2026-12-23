"""Rules that read the full ad: unpaid work, scams, and mandatory things you don't have.

When the wording is unclear the job is kept: a wrongly kept job costs a glance, while a
wrongly dropped one is never seen.
"""
import re
from typing import Dict, List, NamedTuple, Optional, Pattern

from .config import Preferences
from .models import Job
from .text import first_phrase


class Qualification(NamedTuple):
    mention: Pattern[str]
    alternative: Optional[Pattern[str]] = None  # wording that offers another way to qualify
    at_start: bool = False  # a bullet that simply starts with it ("PhD in Physics") is a requirement
    except_at_home: bool = False


def _words(pattern: str) -> Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_MUST = _words(
    r"\b(?:must|required?|requires|requirement|mandatory|only|essential|need(?:ed)?|necessary|"
    r"active|obtain|eligible|hold)\b"
)
_OPTIONAL = _words(
    r"\b(?:prefer(?:red|ably|ence)?|plus|bonus|nice|desirable|desired|advantage|asset|ideally|beneficial|"
    r"not (?:required|necessary|mandatory|needed)|no .{0,30}required)\b"
)
_OTHER_DEGREE = _words(
    r"\bbachelor|\bmaster|\bb\.?\s?(?:s|a|e|sc|tech)\b|\bm\.?\s?(?:s|a|e|sc|tech)\b|\bundergraduate|\bgraduate degree"
    r"|\bequivalent|\bany degree|\bengineering degree|\bor (?:a |an )?(?:recent|comparable|\d+\+? years)"
)
_LANGUAGES = (
    "arabic|cantonese|chinese|czech|danish|dutch|finnish|french|german|greek|hebrew|hungarian|indonesian|"
    "italian|japanese|korean|mandarin|norwegian|polish|portuguese|romanian|russian|spanish|swedish|thai|"
    "turkish|ukrainian|vietnamese"
)

QUALIFICATIONS: Dict[str, Qualification] = {
    "PhD": Qualification(_words(r"\bph\.?\s?d\b|\bdoctorate\b"), _OTHER_DEGREE, at_start=True),
    "MBA": Qualification(_words(r"\bmba\b"), _OTHER_DEGREE, at_start=True),
    "chartered accountant": Qualification(
        _words(r"\bchartered accountant\b|\bcertified public accountant\b|\bcpa (?:licen[cs]e|certifi\w+|required)|\bqualified ca\b"),
        _OTHER_DEGREE, at_start=True),
    "security clearance": Qualification(_words(r"\bsecurity clearance\b|\bTS/SCI\b")),
    "US citizenship": Qualification(_words(r"\bUS citizen(?:s|ship)?\b|\bunited states citizen(?:s|ship)?\b")),
    "visa sponsorship": Qualification(
        _words(
            r"\b(?:unable|not able|cannot|can ?not|can't|won't|will not|do(?:es)? not|don't|not)\b[^.]{0,40}\bsponsor"
            r"|\bno (?:visa |immigration |work )?sponsorship|\bwithout (?:[\w-]+ ){0,6}sponsorship"
            r"|\bsponsorship (?:is |will )?(?:not|un)(?: be)? ?(?:available|offered|provided)"),
        except_at_home=True),
    "foreign language": Qualification(
        _words(rf"\b(?:fluen\w+|native|proficien\w+|business[- ]level|mother tongue|c1|c2)\b[^.]{{0,40}}\b(?:{_LANGUAGES})\b"
               rf"|\b(?:{_LANGUAGES})\b[^.]{{0,25}}\b(?:fluen\w+|native|proficien\w+|required|mandatory|c1|c2|speaker)\b"),
        _words(r"\benglish or\b|\bor (?:fluen|proficien|native)|\bor english\b|\bone (?:or more )?of\b|\bany (?:other|additional)\b")),
}
_SELF_EVIDENT = {"visa sponsorship", "foreign language"}  # the wording itself states a requirement

_UNPAID = _words(
    r"\bunpaid (?:\w+ ){0,2}(?:intern(?:ship)?|position|role|opportunity|volunteer|work|traineeship)\b"
    r"|\b(?:position|role|internship|opportunity) is (?:an )?unpaid\b|\bno (?:stipend|salary)\b|\bwithout (?:pay|stipend)\b"
)
_COMMISSION = _words(r"\bcommission[- ]only\b|\b(?:purely|solely|100%|entirely) commission\b|\bcommission[- ]based only\b")
_SCAM = _words(
    r"\b(?:registration|training|application|enrol?lment|processing) fees? (?:of|is|are|will|must|required|payable)\b"
    r"|\b(?:refundable|security) deposit\b[^.]{0,40}\b(?:join|start|onboard|candidate|applicant)"
    r"|\bpay (?:a|the) (?:registration|training|joining) fee\b"
)
_NEGATED = _words(r"\b(?:never|not|no|don't|won't)\b[^.]{0,60}$")


def _sentences(text: str) -> List[str]:
    text = re.sub(r"\bU\.\s?S\.?(?:A\.?)?(?=\W)", "US", text)
    text = re.sub(r"\bPh\.\s?D\.?", "PhD", text)  # so its dots do not end the sentence
    text = re.sub(r"\b([BM])\.\s?(S|A|E|Sc|Tech)\b\.?", r"\1\2", text)
    return [s.strip(" \t-*•·–—") for line in text.split("\n") for s in re.split(r"(?<=[.;!?])\s+", line) if s.strip()]


def _requires(sentence: str, name: str, rule: Qualification) -> bool:
    mention = rule.mention.search(sentence)
    if not mention or _OPTIONAL.search(sentence):
        return False
    if rule.alternative and rule.alternative.search(sentence):
        return False
    return name in _SELF_EVIDENT or bool(_MUST.search(sentence)) or (rule.at_start and mention.start() == 0)


def _stated(pattern: Pattern[str], sentences: List[str]) -> bool:
    """True when a sentence says it, unless it is denied ("we never ask for a training fee")."""
    for sentence in sentences:
        match = pattern.search(sentence)
        if match and not _NEGATED.search(sentence[:match.start()]):
            return True
    return False


def find_dealbreaker(job: Job, required_text: str, prefs: Preferences) -> Optional[str]:
    """Why an ad is ruled out, or None. `required_text` is the ad without its optional parts."""
    if prefs.exclude_unpaid:
        everything = _sentences(f"{job.title}\n{job.description}")
        if _stated(_UNPAID, everything):
            return "unpaid"
        if _stated(_COMMISSION, everything):
            return "commission only"
        if _stated(_SCAM, everything):
            return "asks for money"
    sentences = _sentences(required_text)
    at_home = bool(first_phrase(job.location, prefs.home_locations))
    for name in prefs.missing_qualifications:
        rule = QUALIFICATIONS[name]
        if rule.except_at_home and at_home:
            continue
        in_title = rule.at_start and rule.mention.search(job.title) and not rule.alternative.search(job.title)
        if in_title or any(_requires(sentence, name, rule) for sentence in sentences):
            return f"no {name}" if name == "visa sponsorship" else f"requires {name}"
    return None
