from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..core.config import POLICY_REGION
from ..models import User
from .text_utils import content_tokens, normalize_text

TOPIC_LEXICON: dict[str, list[str]] = {
    "leave": [
        "leave",
        "vacation",
        "pto",
        "holiday",
        "paternity",
        "maternity",
        "parental",
        "sick",
        "casual",
        "annual",
        "absence",
        "time off",
        "bereavement",
        "sabbatical",
    ],
    "benefits": [
        "benefit",
        "insurance",
        "health cover",
        "medical cover",
        "dental",
        "gym",
        "wellness",
        "espp",
        "stock",
        "provident fund",
        "pf",
        "gratuity",
        "reimbursement for gym",
    ],
    "onboarding": [
        "onboarding",
        "probation",
        "joining",
        "new joiner",
        "induction",
        "buddy",
        "notice period",
        "confirmation",
    ],
    "expenses": [
        "expense",
        "reimburse",
        "claim",
        "travel",
        "hotel",
        "meal",
        "per diem",
        "flight",
        "cab",
        "mileage",
        "corporate card",
    ],
    "conduct": ["harassment", "conduct", "discrimination", "ethics", "grievance", "retaliation"],
    "performance": [
        "performance",
        "appraisal",
        "rating",
        "promotion",
        "bonus",
        "compensation",
        "salary band",
        "pip",
        "improvement plan",
    ],
    "it_security": [
        "security",
        "password",
        "laptop",
        "byod",
        "phishing",
        "data protection",
        "acceptable use",
        "vpn",
        "device",
    ],
    "payroll": ["payroll", "salary", "payslip", "deduction", "tax"],
}

SENSITIVE_LEXICON: list[tuple[str, list[str]]] = [
    (
        "harassment",
        ["harass", "harassment", "sexual", "discriminat", "bully", "bullying", "misconduct"],
    ),
    (
        "termination",
        ["terminat", "termination", "layoff", "laid off", "fired", "dismissal", "severance", "resign"],
    ),
    (
        "legal",
        [
            "lawsuit",
            "legal action",
            "lawyer",
            "attorney",
            "court",
            "litigation",
            "dispute",
            "whistleblow",
            "union",
        ],
    ),
    (
        "medical",
        [
            "medical certificate",
            "medical condition",
            "disability",
            "mental health",
            "doctor's note",
            "doctors note",
            "hospital",
            "diagnosis",
        ],
    ),
]

REGION_HINTS: dict[str, list[str]] = {
    "IN": [
        "india",
        "bangalore",
        "bengaluru",
        "mumbai",
        "delhi",
        "hyderabad",
        "pune",
        "chennai",
        "gurgaon",
        "gurugram",
        "kolkata",
    ],
    "US": [
        "united states",
        "usa",
        "u.s.",
        "new york",
        "california",
        "texas",
        "seattle",
        "san francisco",
        "boston",
        "chicago",
    ],
    "SG": ["singapore"],
    "UK": ["united kingdom", "london", "uk", "england", "scotland"],
    "DE": ["germany", "berlin", "munich", "frankfurt"],
    "FR": ["france", "paris"],
    "NL": ["netherlands", "amsterdam"],
    "CA": ["canada", "toronto", "vancouver"],
    "AU": ["australia", "sydney", "melbourne"],
    "JP": ["japan", "tokyo"],
    "AE": ["united arab emirates", "uae", "dubai", "abu dhabi"],
    "BR": ["brazil", "sao paulo"],
    "ZA": ["south africa", "johannesburg"],
    "PH": ["philippines", "philippine", "manila", "filipino"],
}

COUNT_TERMS = {"how many", "how much", "number of", "entitled", "entitlement", "limit", "days", "amount"}

# Whole-message small talk (greetings, thanks, capability questions). Patterns
# allow repeated letters ("hii", "heyy", "hellooo") and are matched against the
# whole cleaned message, so a real policy question that starts with "hi" is
# still routed through retrieval.
SMALLTALK_PATTERNS: tuple[str, ...] = (
    r"(hi+|hey+|hello+|hiya|howdy|yo+|greetings|namaste)( there| all| everyone| folks)?",
    r"(what s up|sup|wassup)",
    r"good (morning|afternoon|evening|day)",
    r"(thanks?|thank you|thx|ty|cheers)( a lot| so much| very much)?",
    r"(bye+|goodbye|see (you|ya))( there| soon)?",
    r"(help|help me|who are you|what can you do|what do you do)",
    r"(can|could|would|will) (you )?help( me)?",
    r"(i )?(need|want) (some )?help",
    r"how (are you|are you doing|is it going|s it going|is everything)",
)

_SMALLTALK_RE = re.compile("|".join(f"(?:{pattern})" for pattern in SMALLTALK_PATTERNS))

_GREETING_PREFIX = re.compile(
    r"^(hi+|hey+|hello+|hiya|howdy|yo+|greetings|good (morning|afternoon|evening|day))[\s,!.~-]*"
)


def _is_smalltalk(text: str) -> bool:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return bool(cleaned) and _SMALLTALK_RE.fullmatch(cleaned) is not None


def _strip_greeting(text: str) -> str:
    """Drop a leading greeting so 'hi, how many...' is judged on the question."""
    stripped = _GREETING_PREFIX.sub("", text, count=1).strip()
    return stripped


# Common colloquial spellings mapped to standard terms before retrieval so a
# casual question like "how is my day gonna be paid" still matches policy text.
SLANG: dict[str, str] = {
    "gonna": "going to",
    "wanna": "want to",
    "gotta": "got to",
    "im": "i am",
    "dont": "do not",
    "doesnt": "does not",
    "cant": "cannot",
    "wont": "will not",
    "youre": "you are",
    "thats": "that is",
    "whats": "what is",
    "havent": "have not",
    "isnt": "is not",
}


def _normalize_slang(text: str) -> str:
    text = text.replace("gonna be paid", "paid")
    for slang, standard in SLANG.items():
        text = re.sub(rf"(?<![a-z0-9]){re.escape(slang)}(?![a-z0-9])", standard, text)
    return text


def _refine_topic(text: str, topic: str) -> str:
    if topic == "general" and "paid" in text:
        if any(term in text for term in ("day", "off", "leave", "holiday", "absence", "sick")):
            return "leave"
    return topic

TOPIC_SYNONYMS: dict[str, list[str]] = {
    "leave": ["leave policy", "annual leave", "sick leave", "parental leave", "paternity leave", "entitlement"],
    "benefits": ["benefits", "insurance coverage", "eligibility", "wellness"],
    "onboarding": ["onboarding", "probation", "joining formalities", "confirmation"],
    "expenses": ["expense policy", "reimbursement", "travel limit", "per diem"],
    "conduct": ["code of conduct", "harassment", "reporting"],
    "performance": ["performance", "compensation", "bonus"],
    "it_security": ["acceptable use", "security policy"],
    "payroll": ["payroll", "salary"],
}

# Question filler that carries no retrieval signal. Removed before scoring so a
# phrase like "how many paternity leave days am I entitled to" is judged on
# "paternity leave days entitled", not on "many" or "am".
QUERY_FILLER: frozenset[str] = frozenset(
    """many much based get gets give tell please would could should need needs want wants know knows
    am im i'm does do did is are was were can will about regarding how what which when where who why
    my our your their his her its dont don't s t also just really exactly currently still like""".split()
)

# Location terms are handled by region detection and region filtering; counting
# them again in coverage would unfairly penalise a question that names a city.
LOCATION_TOKENS: frozenset[str] = frozenset(
    """india bangalore bengaluru mumbai delhi hyderabad pune chennai gurgaon gurugram kolkata
    usa united states new york california texas seattle francisco boston chicago singapore
    kingdom london england scotland germany berlin munich frankfurt france paris netherlands
    amsterdam canada toronto vancouver australia sydney melbourne japan tokyo emirates uae dubai
    abu dhabi brazil paulo south africa johannesburg philippines philippine manila filipino""".split()
)


@dataclass
class QueryUnderstanding:
    original: str
    normalized: str
    topic: str = "general"
    intent: str = "information"
    detected_region: str | None = None
    region_mismatch: bool = False
    sensitive: bool = False
    sensitive_category: str | None = None
    is_generic: bool = False
    needs_clarification: bool = False
    clarification_question: str | None = None
    expanded_query: str = ""
    notes: list[str] = field(default_factory=list)


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def _classify_topic(text: str) -> tuple[str, int]:
    best_topic = "general"
    best_hits = 0
    for topic, keywords in TOPIC_LEXICON.items():
        hits = sum(1 for keyword in keywords if _contains_phrase(text, keyword))
        if hits > best_hits:
            best_topic, best_hits = topic, hits
    return best_topic, best_hits


def _classify_intent(text: str) -> str:
    if any(_contains_phrase(text, phrase) for phrase in ["how do i", "how can i", "process", "apply", "request", "steps"]):
        return "procedure"
    if any(_contains_phrase(text, phrase) for phrase in ["eligible", "qualify", "eligibility", "am i entitled"]):
        return "eligibility"
    if any(_contains_phrase(text, phrase) for phrase in ["how many", "how much", "limit", "amount", "balance"]):
        return "quantity"
    if any(_contains_phrase(text, phrase) for phrase in ["what is", "what are", "policy", "definition"]):
        return "policy_lookup"
    return "information"


def _detect_region(text: str) -> str | None:
    for region, hints in REGION_HINTS.items():
        if any(_contains_phrase(text, hint) for hint in hints):
            return region
    return None


def _detect_regions(text: str) -> set[str]:
    return {
        region
        for region, hints in REGION_HINTS.items()
        if any(_contains_phrase(text, hint) for hint in hints)
    }


def _detect_sensitive(text: str) -> str | None:
    for category, keywords in SENSITIVE_LEXICON:
        if any(_contains_phrase(text, keyword) for keyword in keywords):
            return category
    return None


def analyze(question: str, user: User) -> QueryUnderstanding:
    normalized = _normalize_slang(normalize_text(question).lower())
    if not _is_smalltalk(normalized):
        stripped = _strip_greeting(normalized)
        if stripped:
            normalized = stripped
    topic, hits = _classify_topic(normalized)
    topic = _refine_topic(normalized, topic)
    understanding = QueryUnderstanding(
        original=question,
        normalized=normalized,
        topic=topic,
        intent=_classify_intent(normalized),
    )

    detected_regions = _detect_regions(normalized)
    detected = _detect_region(normalized)
    understanding.detected_region = detected
    effective_region = POLICY_REGION
    if user.region != POLICY_REGION:
        understanding.region_mismatch = True
        understanding.notes.append(
            f"This employee profile is scoped to {user.region}, not the configured policy region {POLICY_REGION}."
        )
    if detected_regions and any(region != effective_region for region in detected_regions):
        understanding.region_mismatch = True
        understanding.notes.append(
            f"Question references {detected} but this session is scoped to {effective_region}."
        )

    sensitive = _detect_sensitive(normalized)
    if sensitive:
        understanding.sensitive = True
        understanding.sensitive_category = sensitive

    understanding.is_generic = _is_smalltalk(normalized)

    tokens = content_tokens(normalized)
    if understanding.is_generic:
        pass
    elif len(tokens) < 2:
        understanding.needs_clarification = True
        understanding.clarification_question = (
            "Could you share a bit more detail — for example the topic (leave, benefits, expenses, "
            "onboarding) and your region — so I can find the right policy?"
        )

    synonyms = TOPIC_SYNONYMS.get(topic, [])
    # Only widen the query when it had no topical signal; expanding a query that
    # already matched the lexicon dilutes ranking and loses precise passages.
    if hits == 0 and synonyms:
        understanding.expanded_query = " ".join([normalized, *synonyms])
    else:
        understanding.expanded_query = normalized
    return understanding
