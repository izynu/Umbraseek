import pytest

from umbraseek.topic_intelligence.engine import TopicEngine, normalize
from umbraseek.topic_intelligence.lexicon import STOPWORDS


@pytest.fixture
def engine():
    return TopicEngine()


def test_generates_grouped_variations(engine):
    ctx = engine.generate("Cybersecurity Research")
    assert len(ctx.variations) >= 8
    categories = {v.category for v in ctx.variations}
    assert "original" in categories
    assert "synonym" in categories
    assert "narrower" in categories


def test_every_variation_has_a_rationale_and_anchor(engine):
    ctx = engine.generate("threat intelligence")
    for v in ctx.variations:
        assert v.rationale, v.text
        assert v.topic_anchor == "threat intelligence"


def test_no_duplicate_variations(engine):
    ctx = engine.generate("Tor onion services")
    texts = [normalize(v.text) for v in ctx.variations]
    assert len(texts) == len(set(texts))


def test_excluded_terms_are_removed(engine):
    ctx = engine.generate("cybersecurity research", excluded=["malware", "threat"])
    lowered = [v.text.lower() for v in ctx.variations]
    assert not any("malware" in t or "threat" in t for t in lowered)


def test_word_boundary_matching_does_not_match_substrings(engine):
    # 'tor' must not match 'restoration'; 'research' must match itself.
    ctx = engine.generate("vintage bicycle restoration")
    texts = " ".join(v.text.lower() for v in ctx.variations)
    assert "onion" not in texts
    assert "hidden services" not in texts


def test_unknown_topic_still_produces_useful_queries(engine):
    ctx = engine.generate("vintage bicycle restoration")
    texts = [v.text for v in ctx.variations]
    assert "vintage bicycle restoration" in texts
    assert any("resources" in t for t in texts)
    assert any(v.category == "technical" for v in ctx.variations)


def test_deterministic_output(engine):
    a = [v.text for v in engine.generate("digital privacy").variations]
    b = [v.text for v in engine.generate("digital privacy").variations]
    assert a == b


def test_max_variations_is_respected(engine):
    ctx = engine.generate("cybersecurity research", max_variations=5)
    assert len(ctx.variations) == 5


def test_stopwords_do_not_become_terms():
    ctx = TopicEngine().generate("the of and")
    # Only the original plus generic expansions, no per-word synonyms.
    assert not any(v.category == "synonym" for v in ctx.variations)


def test_related_and_synonym_helpers(engine):
    related = engine.related_keywords("cybersecurity research")
    assert any("threat" in term for term, _ in related)
    synonyms = engine.synonyms("cybersecurity research")
    assert any("information security" in term for term, _ in synonyms)


def test_narrower_and_broader(engine):
    narrower = [t for t, _ in engine.narrower("cybersecurity")]
    broader = [t for t, _ in engine.broader("cybersecurity")]
    assert "network security" in narrower
    assert "information technology" in broader


def test_phrase_syntax_quotes():
    assert TopicEngine.to_engine_syntax("exact phrase", "phrase") == '"exact phrase"'


def test_empty_topic_raises(engine):
    with pytest.raises(ValueError):
        engine.generate("   ")


def test_capitalisation_is_preserved_in_replacement(engine):
    ctx = engine.generate("Tor onion services")
    texts = [v.text for v in ctx.variations]
    # A capitalised matched term stays capitalised in the substitution.
    assert all(not t.startswith("tor ") for t in texts if "network" in t)
