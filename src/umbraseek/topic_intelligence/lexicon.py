"""Original domain lexicon for topic expansion.

These term maps were written for Umbraseek. They are deliberately small and
curated rather than exhaustive: the goal is a real, useful expansion for the
task, not a thesaurus dump. General English synonyms come from a modest
built-in table; anything a user needs beyond it is provided through custom
variations or a lexicon file they control.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TermGroup:
    canonical: str
    synonyms: tuple[str, ...] = ()
    hyponyms: tuple[str, ...] = ()   # narrower
    hypernyms: tuple[str, ...] = ()  # broader
    related: tuple[str, ...] = ()


# Domain-aware knowledge. Keys are lower case canonical concepts.
TERMS: dict[str, TermGroup] = {
    "cybersecurity": TermGroup(
        "cybersecurity",
        synonyms=("information security", "infosec", "digital security", "computer security"),
        hyponyms=(
            "network security", "application security", "threat intelligence",
            "vulnerability research", "incident response", "digital forensics",
            "malware analysis", "security operations",
        ),
        hypernyms=("information technology", "risk management"),
        related=(
            "penetration testing", "security audit", "threat modeling", "zero day research",
            "security research publications", "security incident analysis",
        ),
    ),
    "threat intelligence": TermGroup(
        "threat intelligence",
        synonyms=("cyber threat intelligence", "CTI", "threat intel"),
        hyponyms=("indicators of compromise", "adversary tracking", "malware intelligence"),
        hypernyms=("cybersecurity", "intelligence analysis"),
        related=("threat actor profiles", "campaign tracking", "threat feeds"),
    ),
    "privacy": TermGroup(
        "privacy",
        synonyms=("data protection", "personal data privacy", "online privacy"),
        hyponyms=("data minimisation", "anonymity networks", "tracking protection"),
        hypernyms=("civil liberties", "digital rights"),
        related=("encryption", "metadata resistance", "surveillance research"),
    ),
    "osint": TermGroup(
        "osint",
        synonyms=("open source intelligence", "open-source intelligence"),
        hyponyms=("social media intelligence", "geolocation analysis", "corporate intelligence"),
        hypernyms=("intelligence analysis", "research methods"),
        related=("public records research", "source verification", "investigative research"),
    ),
    "tor": TermGroup(
        "tor",
        synonyms=("tor network", "tor anonymity network"),
        hyponyms=("onion services", "hidden services", "tor relays", "tor bridges"),
        hypernyms=("anonymity networks", "privacy technology"),
        related=("onion routing", "traffic analysis", "censorship circumvention"),
    ),
    "onion services": TermGroup(
        "onion services",
        synonyms=("hidden services", "onion sites", "onion addresses"),
        hyponyms=("onion directories", "onion search engines", "onion mirrors"),
        hypernyms=("tor network", "anonymity networks"),
        related=("v3 onion addressing", "onion service descriptors"),
    ),
    "open source": TermGroup(
        "open source",
        synonyms=("open-source software", "free software"),
        hyponyms=("source available", "FOSS", "public domain software"),
        hypernyms=("software licensing", "software development"),
        related=("license compliance", "software supply chain", "package registries"),
    ),
    "research": TermGroup(
        "research",
        synonyms=("investigation", "study", "analysis"),
        hyponyms=("literature review", "empirical study", "field research"),
        hypernyms=("knowledge work", "academic activity"),
        related=("methodology", "reproducibility", "peer review"),
    ),
    "malware": TermGroup(
        "malware",
        synonyms=("malicious software"),
        hyponyms=("ransomware", "trojan", "rootkit", "botnet", "spyware", "wiper"),
        hypernyms=("security threats", "software"),
        related=("malware families", "command and control infrastructure", "detection signatures"),
    ),
    "encryption": TermGroup(
        "encryption",
        synonyms=("cryptography", "encipherment"),
        hyponyms=("symmetric encryption", "public key encryption", "end to end encryption"),
        hypernyms=("information security", "mathematics"),
        related=("key management", "cryptographic protocols", "post quantum cryptography"),
    ),
    "journalism": TermGroup(
        "journalism",
        synonyms=("reporting", "news reporting"),
        hyponyms=("investigative journalism", "data journalism", "fact checking"),
        hypernyms=("media", "communication"),
        related=("source protection", "editorial standards", "verification practice"),
    ),
    "vulnerability": TermGroup(
        "vulnerability",
        synonyms=("security flaw", "security defect", "weakness"),
        hyponyms=("remote code execution", "privilege escalation", "cross site scripting", "sql injection"),
        hypernyms=("software defect", "security risk"),
        related=("disclosure policy", "patch management", "CVE records", "exploit development"),
    ),
    "data breach": TermGroup(
        "data breach",
        synonyms=("data leak", "security breach", "data exposure"),
        hyponyms=("credential leak", "database exposure", "insider leak"),
        hypernyms=("security incident", "incident response"),
        related=("breach notification", "leaked datasets", "credential exposure"),
    ),
    "surveillance": TermGroup(
        "surveillance",
        synonyms=("monitoring", "observation"),
        hyponyms=("mass surveillance", "targeted surveillance", "commercial surveillance"),
        hypernyms=("privacy", "state power"),
        related=("lawful interception", "tracking technology", "surveillance oversight"),
    ),
    "activism": TermGroup(
        "activism",
        synonyms=("advocacy", "campaigning"),
        hyponyms=("digital activism", "human rights advocacy"),
        hypernyms=("civil society", "social movements"),
        related=("civic technology", "protest research", "digital rights advocacy"),
    ),
    "cryptocurrency": TermGroup(
        "cryptocurrency",
        synonyms=("crypto assets", "digital currency"),
        hyponyms=("bitcoin", "monero", "stablecoins", "smart contracts"),
        hypernyms=("financial technology", "payments"),
        related=("blockchain analysis", "wallet tracking", "exchange compliance"),
    ),
    "artificial intelligence": TermGroup(
        "artificial intelligence",
        synonyms=("AI", "machine intelligence"),
        hyponyms=("machine learning", "large language models", "computer vision", "natural language processing"),
        hypernyms=("computer science", "automation"),
        related=("model evaluation", "AI safety", "training data governance"),
    ),
    "supply chain": TermGroup(
        "supply chain",
        synonyms=("logistics network", "procurement chain"),
        hyponyms=("software supply chain", "hardware supply chain"),
        hypernyms=("operations", "commerce"),
        related=("dependency risk", "vendor risk", "build integrity"),
    ),
}

# Generic English synonym pairs used when no domain group matches.
GENERIC_SYNONYMS: dict[str, tuple[str, ...]] = {
    "guide": ("handbook", "manual", "tutorial"),
    "list": ("catalogue", "directory", "collection"),
    "tool": ("utility", "software", "application"),
    "news": ("updates", "reports", "announcements"),
    "database": ("repository", "archive", "dataset"),
    "analysis": ("assessment", "evaluation", "examination"),
    "report": ("study", "paper", "writeup"),
    "search": ("lookup", "query", "discovery"),
    "resource": ("reference", "material", "source"),
    "community": ("forum", "group", "network"),
    "documentation": ("docs", "reference manual", "specification"),
    "example": ("sample", "case study", "demonstration"),
    "security": ("protection", "safety", "defence"),
    "network": ("infrastructure", "system", "mesh"),
    "monitoring": ("observability", "tracking", "watch"),
    "research": ("investigation", "study", "analysis"),
    "incident": ("event", "case", "occurrence"),
    "attack": ("intrusion", "compromise", "offensive operation"),
    "defence": ("defense", "protection", "mitigation"),
    "data": ("information", "records", "dataset"),
    "policy": ("regulation", "guideline", "standard"),
}

# Words that add no retrieval value on their own.
STOPWORDS = frozenset(
    """a an and are as at be by for from has have how in into is it its of on or
    that the their there these this to was were what when where which who why will with
    about after all also any can could do does each for more most other over such than
    then they through under up use using via we you your""".split()
)

QUESTION_TEMPLATES = (
    "what is {topic}",
    "how does {topic} work",
    "why is {topic} important",
    "where to find {topic} resources",
    "best {topic} resources",
)

# Language variants for the most common structural words. Not a translator: a
# small, honest set of prefix/suffix forms used to widen recall. Terms not in a
# map are left in their original language.
LANGUAGE_QUALIFIERS = {
    "en": (),
    "de": ("deutsch", "german"),
    "fr": ("français", "french"),
    "es": ("español", "spanish"),
    "ru": ("russian",),
    "pt": ("português", "portuguese"),
    "it": ("italiano", "italian"),
    "nl": ("nederlands", "dutch"),
    "pl": ("polski", "polish"),
    "ar": ("arabic",),
    "zh": ("中文", "chinese"),
    "ja": ("日本語", "japanese"),
}

DOMAIN_MARKERS = {
    "cybersecurity", "threat intelligence", "malware", "encryption", "vulnerability",
    "osint", "tor", "onion services", "surveillance", "privacy", "data breach",
}
