"""Topic Intelligence: turn one topic into a set of traceable queries.

Every variation records the category it belongs to ('synonym', 'narrower',
'broader', 'technical', 'question', 'language', 'custom') and a short
rationale naming the rule that produced it, so the UI can show provenance
rather than a wall of unexplained strings.

The generator is deterministic for a given input and options. That matters:
results must be reproducible and diffable across sessions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .lexicon import (
    GENERIC_SYNONYMS,
    LANGUAGE_QUALIFIERS,
    QUESTION_TEMPLATES,
    STOPWORDS,
    TERMS,
)

CATEGORIES = ("original", "synonym", "related", "narrower", "broader", "technical", "question", "language", "custom")

_SEPARATORS = re.compile(r"[;,]")
_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WS.sub(" ", text.strip().lower())


def _keywords(topic: str) -> list[str]:
    return [w for w in normalize(topic).split() if w not in STOPWORDS and len(w) > 2]


def title_case(text: str) -> str:
    """Capitalise only where it does not damage acronyms."""
    out = []
    for word in text.split():
        if word.isupper() and len(word) > 1:
            out.append(word)
        elif any(ch.isupper() for ch in word[1:]):
            out.append(word)
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


@dataclass
class Variation:
    text: str
    category: str
    rationale: str
    syntax: str = "plain"
    confidence: float = 1.0
    origin: str = "generated"
    selected: bool = True
    topic_anchor: str = ""

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "category": self.category,
            "rationale": self.rationale,
            "syntax": self.syntax,
            "confidence": self.confidence,
            "origin": self.origin,
            "selected": self.selected,
            "topic_anchor": self.topic_anchor,
        }


@dataclass
class TopicContext:
    topic: str
    language: str = "en"
    excluded: list[str] = field(default_factory=list)
    variations: list[Variation] = field(default_factory=list)
    group: str = ""

    @property
    def selected_texts(self) -> list[str]:
        return [v.text for v in self.variations if v.selected]

    def keywords(self) -> list[str]:
        return _keywords(self.topic)


class TopicEngine:
    def __init__(self, lexicon: dict | None = None, generic: dict | None = None):
        self.lexicon = lexicon or TERMS
        self.generic = generic or GENERIC_SYNONYMS

    # ---- lookup -------------------------------------------------------
    def _match_terms(self, topic: str) -> list:
        """Find lexicon concepts present as whole words or phrases.

        Matching is word-bounded. Substring matching would make 'tor' match
        'restoration' and 'research' match 'recherche', filling the menu with
        nonsense variations.
        """
        topic_norm = normalize(topic)
        matches = []
        for key, group in self.lexicon.items():
            pattern = re.compile(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])")
            if pattern.search(topic_norm):
                matches.append((key, group))
        # Prefer longer, more specific keys first so "threat intelligence" wins
        # over "intelligence" when both could match.
        matches.sort(key=lambda kv: len(kv[0]), reverse=True)
        deduped = []
        seen_terms: set[str] = set()
        for key, group in matches:
            if key in seen_terms:
                continue
            seen_terms.add(key)
            deduped.append((key, group))
        return deduped

    # ---- generation ---------------------------------------------------
    def generate(self, topic: str, *, language: str = "en", excluded: list[str] | None = None,
                 include_questions: bool = True, include_language: bool = False,
                 max_variations: int = 24, style: str = "balanced") -> TopicContext:
        topic = topic.strip()
        if not topic:
            raise ValueError("topic cannot be empty")
        excluded = [normalize(e) for e in (excluded or [])]
        ctx = TopicContext(topic=topic, language=language, excluded=excluded)
        seen: set[str] = set()

        def add(text: str, category: str, rationale: str, confidence: float = 1.0,
                syntax: str = "plain", origin: str = "generated") -> None:
            text = _WS.sub(" ", text.strip())
            key = normalize(text)
            if not key or key in seen:
                return
            if any(ex in key for ex in excluded if ex):
                return
            seen.add(key)
            ctx.variations.append(Variation(
                text=text, category=category, rationale=rationale,
                confidence=confidence, syntax=syntax, origin=origin,
                topic_anchor=topic,
            ))

        matches = self._match_terms(topic)
        topic_norm = normalize(topic)

        add(topic, "original", "the topic exactly as entered", 1.0)
        # The canonical topic plus the generic research suffix, if not already present.
        if not any(w in topic_norm for w in ("resource", "guide", "list", "directory")):
            add(f"{topic} resources", "related", "topic plus 'resources', the most common label for curated indexes", 0.9)

        for key, group in matches:
            for syn in group.synonyms:
                add(self._rephrase(topic, key, syn), "synonym",
                    f"'{key}' is also written as '{syn}'", 0.85)
            for hypo in group.hyponyms:
                add(f"{hypo}", "narrower", f"'{hypo}' is a narrower concept within '{key}'", 0.8)
                add(f"{hypo} research", "narrower", f"research framed around the subtopic '{hypo}'", 0.7)
            for hyper in group.hypernyms:
                add(f"{hyper} resources", "broader", f"'{hyper}' is a broader field containing '{key}'", 0.6)
            for rel in group.related:
                add(f"{rel}", "related", f"'{rel}' co-occurs with '{key}' in domain literature", 0.7)

        # Generic synonym substitution on a per-word basis. Replacement keeps the
        # original word's capitalisation when it started the phrase, since a
        # lowercase substitute at the head of a title reads as a typo.
        words = topic.split()
        for idx, word in enumerate(words):
            for syn in self.generic.get(normalize(word), ()):
                new_words = list(words)
                new_words[idx] = title_case(syn) if word[:1].isupper() else syn
                add(" ".join(new_words), "synonym", f"general synonym: '{normalize(word)}' -> '{syn}'", 0.55)

        # Technical terminology: common documentation qualifiers.
        for qualifier, rationale in (
            ("documentation", "official or community documentation usually uses this label"),
            ("specification", "standards and specifications for the topic"),
            ("research paper", "academic literature on the topic"),
            ("technical report", "technical rather than marketing material"),
        ):
            add(f"{topic} {qualifier}", "technical", rationale, 0.6)

        if include_questions:
            for template in QUESTION_TEMPLATES:
                add(template.format(topic=topic.lower()), "question",
                    "question-form query improves recall on Q&A and forum sources", 0.5)

        if include_language:
            for qualifier in LANGUAGE_QUALIFIERS.get(language, ()):
                add(f"{topic} {qualifier}", "language",
                    f"language qualifier for '{language}'", 0.5)

        if style == "focused":
            ctx.variations = [v for v in ctx.variations if v.category in ("original", "synonym", "narrower")]
        elif style == "broad":
            pass

        # Deterministic ordering: category priority, then confidence, then text.
        priority = {c: i for i, c in enumerate(CATEGORIES)}
        ctx.variations.sort(key=lambda v: (priority.get(v.category, 99), -v.confidence, v.text))
        if max_variations and len(ctx.variations) > max_variations:
            ctx.variations = ctx.variations[:max_variations]
            for v in ctx.variations[len(ctx.variations):]:
                v.selected = False
        return ctx

    def _rephrase(self, topic: str, key: str, replacement: str) -> str:
        topic_norm = normalize(topic)
        if key in topic_norm:
            # Preserve the user's capitalisation style: if the matched span was
            # capitalised, capitalise the substitute too, otherwise a title like
            # "Tor onion services" becomes "tor network onion services".
            pattern = re.compile(re.escape(key), re.IGNORECASE)

            def _sub(m: re.Match) -> str:
                return title_case(replacement) if m.group(0)[:1].isupper() else replacement

            result = pattern.sub(_sub, topic)
            if result.lower() == replacement.lower():
                return replacement
            return result
        return f"{replacement} {topic}"

    # ---- incremental helpers -----------------------------------------
    def related_keywords(self, topic: str, limit: int = 20) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        seen = {normalize(topic)}
        for key, group in self._match_terms(topic):
            for term in group.related + group.hyponyms + group.synonyms:
                if normalize(term) not in seen:
                    seen.add(normalize(term))
                    out.append((term, f"from '{key}'"))
        for word in _keywords(topic):
            for syn in self.generic.get(word, ()):
                if normalize(syn) not in seen:
                    seen.add(normalize(syn))
                    out.append((syn, f"synonym of '{word}'"))
        return out[:limit]

    def synonyms(self, topic: str, limit: int = 20) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        seen = set()
        for key, group in self._match_terms(topic):
            for syn in group.synonyms:
                if normalize(syn) not in seen:
                    seen.add(normalize(syn))
                    out.append((syn, f"term group '{key}'"))
        for word in _keywords(topic):
            for syn in self.generic.get(word, ()):
                if normalize(syn) not in seen:
                    seen.add(normalize(syn))
                    out.append((syn, f"general synonym of '{word}'"))
        return out[:limit]

    def narrower(self, topic: str, limit: int = 20) -> list[tuple[str, str]]:
        out = []
        for key, group in self._match_terms(topic):
            for term in group.hyponyms:
                out.append((term, f"narrower than '{key}'"))
        return out[:limit]

    def broader(self, topic: str, limit: int = 20) -> list[tuple[str, str]]:
        out = []
        for key, group in self._match_terms(topic):
            for term in group.hypernyms:
                out.append((term, f"broader than '{key}'"))
        return out[:limit]

    # ---- engine syntax -------------------------------------------------
    @staticmethod
    def to_engine_syntax(variation: str, syntax: str) -> str:
        """Convert a plain variation into a provider-specific expression.

        We keep this intentionally conservative: the only rewrites are the ones
        that are safe across engines (quoted phrase, required term, negation).
        """
        if syntax == "phrase":
            return f'"{variation}"'
        if syntax == "all_terms":
            return " ".join(f"+{w}" for w in variation.split() if w.lower() not in STOPWORDS)
        return variation
