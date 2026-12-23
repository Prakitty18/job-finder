"""Score how well a job fits the resume, from 0 to 100, using skills, title and experience."""
import re
from typing import Dict, List, Tuple

from .config import Preferences
from .models import Job, Score
from .text import first_phrase, normalize

# Display name -> spellings to look for. Whole words only, compared after normalize().
SKILLS: Dict[str, Tuple[str, ...]] = {
    "Python": ("python",), "SQL": ("sql", "mysql", "postgresql", "postgres"),
    "Java": ("java",),
    "C++": ("c++",), "Go (Golang)": ("golang",), "Scala": ("scala",), "Kotlin": ("kotlin",),
    "JavaScript/TypeScript": ("javascript", "typescript"),
    "Node.js": ("node", "nodejs", "node js"), "FastAPI/Flask/Django": ("fastapi", "flask", "django"),
    "Spring Boot": ("spring boot", "springboot"),
    "Machine learning": ("machine learning", "ml"), "Deep learning": ("deep learning", "neural network"),
    "NLP": ("nlp", "natural language processing"), "Computer vision": ("computer vision",),
    "LLMs": ("llm", "large language model", "gpt"), "Generative AI": ("generative ai", "genai", "gen ai"),
    "RAG": ("rag", "retrieval augmented generation", "retrieval augmented"),
    "AI agents": ("ai agent", "agentic", "agentic ai", "multi agent", "llm agent"),
    "LangChain": ("langchain", "langgraph", "llamaindex"),
    "Vector databases": ("vector database", "vector db", "faiss", "chromadb", "pinecone", "milvus", "weaviate"),
    "PyTorch": ("pytorch",), "TensorFlow": ("tensorflow", "keras"),
    "Scikit-learn": ("scikit learn", "sklearn"), "XGBoost": ("xgboost", "lightgbm", "catboost", "gradient boosting"),
    "Pandas/NumPy": ("pandas", "numpy"), "Hugging Face": ("hugging face", "huggingface"),
    "Recommender systems": ("recommender system", "recommendation system", "recommendation engine", "recommendation"),
    "Statistics": ("statistics", "statistical", "probability"), "Forecasting": ("forecasting", "time series"),
    "A/B testing": ("a b test", "a b testing", "ab testing", "experimentation"),
    "Causal inference": ("causal inference", "causal"), "Credit risk": ("credit risk", "risk model", "risk modeling", "risk modelling", "collections", "underwriting"),
    "Fraud detection": ("fraud",), "Airflow": ("airflow",),
    "Kafka": ("kafka",), "Delta Lake": ("delta lake", "databricks"), "ETL/data pipelines": ("etl", "data pipeline", "elt"),
    "dbt": ("dbt",), "Snowflake/BigQuery": ("snowflake", "bigquery", "redshift"), "Hadoop/Hive": ("hadoop", "hive"),
    "Dashboards/BI": ("superset", "tableau", "power bi", "looker", "dashboard", "metabase"),
    "AWS": ("aws", "amazon web services"), "GCP": ("gcp", "google cloud"), "Azure": ("azure",),
    "Docker": ("docker",), "Kubernetes": ("kubernetes", "k8s"), "Terraform": ("terraform",),
    "CI/CD": ("ci cd", "cicd"), "MLOps": ("mlops", "mlflow", "model monitoring", "model deployment"),
    "Redis": ("redis",), "MongoDB/NoSQL": ("mongodb", "nosql", "dynamodb", "cassandra"),
    "Microservices": ("microservice", "distributed system"), "Algorithms": ("data structure", "algorithm"),
    "Linux": ("linux", "unix"), "Git": ("git", "github", "gitlab"),
    # Business, product and program roles
    "Product management": ("product management", "product roadmap", "product strategy", "product requirement", "prd"),
    "Stakeholder management": ("stakeholder", "stakeholder management"),
    "Market research": ("market research", "market sizing", "competitor analysis", "competitive analysis", "competitor intelligence", "competitive intelligence"),
    "Go-to-market": ("go to market", "gtm"),
    "Business strategy": ("business strategy", "corporate strategy", "growth strategy", "strategic planning"),
    "User acquisition/retention": ("user acquisition", "customer acquisition", "user retention", "customer retention", "growth marketing", "funnel"),
    "Financial modelling": ("financial modelling", "financial modeling", "financial analysis", "valuation"),
    "Project management": ("project management", "program management", "programme management"),
    "Agile/Scrum": ("agile", "scrum", "jira"), "User research": ("user research", "usability", "customer interview"),
    "Business development": ("business development", "partnership"),
    "Process improvement": ("process improvement", "process optimization", "process optimisation", "six sigma", "operational excellence"),
    "Pricing": ("pricing",), "CRM": ("crm", "hubspot"), "Supply chain": ("supply chain",),
    "Operations research": ("operations research",), "KPIs": ("kpi", "okr"), "Presentations": ("powerpoint", "presentation"),
}

# Names that are also everyday words ("the rest of", "you will excel"), so case matters.
CASED_SKILLS = {
    "R": re.compile(r"(?<![\w&/.'])R(?=\s*[,/;)]|\s+(?:and|or|programming)\b)"),
    "Excel": re.compile(r"\bExcel\b(?!\s+(?:in|at)\b)"),
    "REST APIs": re.compile(r"\bREST(?:ful)?\b|\bRestful\b"),
    "Spark": re.compile(r"\b(?:Py)?Spark\b"),
    "React": re.compile(r"\bReact(?:\.?[jJ][sS])?\b(?!\s+to\b)|\bNext\.?[jJ][sS]\b"),
}


# Ads that want an experienced hire without giving a number of years.
_SENIOR_WORDING = re.compile(
    r"\bextensive (?:[\w-]+ ){0,4}(?:experience|years)\b|\b(?:demonstrated|proven|strong) track record\b",
    re.IGNORECASE,
)

_ENTRY_TITLE = re.compile(r"\b(?:intern(?:ship)?|trainee|fresher|apprentice|new grad(?:uate)?|graduate|entry[- ]level|campus)\b", re.IGNORECASE)
_ENTRY_WORDING = re.compile(r"\b(?:freshers?|entry[- ]level|new grad(?:uate)?s?|recent graduates?|fresh graduates?|final[- ]year students?)\b", re.IGNORECASE)
_OPTIONAL = re.compile(r"\b(?:nice[- ]to[- ]haves?|good[- ]to[- ]have|preferred|bonus(?: points| if|:)|(?:is|are|as) an? (?:added |big )?(?:plus|advantage)|desirable)\b", re.IGNORECASE)
_SECTION = re.compile(r"\W*(?:about|benefits|education|experience|how|key|minimum|perks|qualifications|required|requirements|responsibilities|role|skills|the role|what|who|why|you)\b", re.IGNORECASE)


def skills_in(text: str) -> List[str]:
    padded = f" {normalize(text)} "
    found = [
        name for name, spellings in SKILLS.items()
        if any(f" {s} " in padded or f" {s}s " in padded for s in spellings)
    ]
    return found + [name for name, pattern in CASED_SKILLS.items() if pattern.search(text)]


def skills_text(skills: List[str]) -> str:
    """A stand-in resume that scores the same as the real one but holds no personal details."""
    return ("Skills list made by RoleRadar from a resume. It is used only for scoring and contains no personal "
            "details, employers, dates or contact information. The skills that were found are listed here: "
            + ", ".join(skills) + ",")


def split_optional(description: str) -> Tuple[str, str]:
    """Split an ad into what it requires and what it calls optional."""
    required, optional, in_optional_section = [], [], False
    for line in description.split("\n"):
        says_optional = bool(_OPTIONAL.search(line))
        if len(line) < 60 and (says_optional or line.rstrip().endswith(":") or _SECTION.match(line)):
            in_optional_section = says_optional  # a new heading starts a new section
        (optional if in_optional_section or says_optional else required).append(line)
    return "\n".join(required), "\n".join(optional)


class Scorer:
    """Free and offline: nothing about you or the job leaves this computer."""

    def __init__(self, resume: str, prefs: Preferences) -> None:
        self.have = set(skills_in(resume))
        self.prefs = prefs

    def score(self, job: Job) -> Score:
        required_text, optional_text = split_optional(job.description)
        required = skills_in(f"{job.title}\n{required_text}")
        optional = [s for s in skills_in(optional_text) if s not in required]
        wanted = required + optional
        matches = [s for s in wanted if s in self.have]
        gaps = [s for s in wanted if s not in self.have]
        weight = {**{s: 0.4 for s in optional}, **{s: 1.0 for s in required}}
        # Smoothing: an ad naming one skill you have is weaker evidence than one naming ten.
        overlap = sum(weight[s] for s in matches) / (sum(weight.values()) + 3)
        title = 25 if first_phrase(job.title, self.prefs.titles_priority) else 10
        experience, stated = self._experience(job)
        total = round(60 * overlap + title + experience)
        reason = f"{len(matches)} of {len(wanted)} listed skills are on your resume; {stated}."
        skill_match = len(matches) / len(wanted) if wanted else 0.0
        return Score(max(0, min(total, 100)), reason, matches, gaps, skill_match)

    def _experience(self, job: Job) -> Tuple[int, str]:
        years = job.min_years
        if _ENTRY_TITLE.search(job.title) or (not years and _ENTRY_WORDING.search(job.description)):
            return 15, "open to interns, freshers or new graduates"
        if years is not None:
            points = 15 if years == 0 else 10 if years <= self.prefs.preferred_years else 3
            return points, f"asks for {years}+ years"
        if _SENIOR_WORDING.search(job.description):
            return -15, "the wording suggests they want an experienced hire"
        return 6, "years of experience not stated"
