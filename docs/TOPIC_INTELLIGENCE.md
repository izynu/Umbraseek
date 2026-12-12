# Topic Intelligence

A topic is the anchor for everything a session does. Topic Intelligence turns
one topic into a set of queries, and records why each one exists.

## Categories

| Category | Source of the variation |
|---|---|
| original | The topic exactly as entered |
| synonym | A domain synonym, or a general word substitution |
| narrower | A subtopic of a matched domain concept |
| broader | A parent concept of a matched domain concept |
| related | A term that co-occurs with the concept in domain literature |
| technical | Documentation, specification or report framing |
| question | A question form that surfaces Q&A and forum content |
| language | A qualifier for a second language |
| custom | A variation the user added |

## How matching works

Concepts are matched against whole words and phrases, not substrings. A topic
like `vintage bicycle restoration` does not match the concept `tor` merely
because "restoration" contains those letters. This is why the generator
produces nothing domain-specific for topics outside the lexicon instead of
inventing plausible-looking nonsense.

## The lexicon

The lexicon is original and deliberately small: sixteen domain concepts with
synonyms, narrower and broader terms, and related terms. It is not a
thesaurus dump. Adding an entry means adding a concept a researcher would
actually search for, not a synonym that inflates the query count.

General English substitutions come from a separate table of roughly twenty
common words. Substitutions preserve the capitalisation of the original word,
so `Cybersecurity Research` becomes `Cybersecurity analysis`, not
`Cybersecurity analysis` from a lowercase `research`.

## Determinism

For a given topic and option set, the generator produces the same variations
in the same order every time. This matters for reproducible research: two runs
of the same topic can be compared directly.

## Selection and editing

After generation, every variation can be:

- toggled on or off
- edited in place
- supplemented with your own
- excluded by term
- saved as a named topic profile

A saved profile stores the topic, the full variation set, the excluded terms
and the languages, and can be reused from **Search → Search Saved Topic
Profile**.

## Excluded terms

Excluded terms are removed from every generated query. They are stored in
`config/excluded.json` and apply to all future generations from the UI.

## Languages

Language qualifiers append a term like `deutsch` or `français` to a variation.
They do not translate the topic. If your topic is discussed in another
language under a different term, add that term as a custom variation.

## Limits

The default maximum is set in Settings and is twenty-four variations. A larger
set is not automatically better: each variation is a separate query against
each provider, so the cost grows linearly.
