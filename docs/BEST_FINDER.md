# Best Finder

Best Finder answers one question: among everything this session found, what
matches the topic best, and why?

It is analysis over collected data plus deliberate discovery passes. It does
not silently re-run searches under a different name.

## Ranking

Relevance is a lexical score from zero to one hundred, computed from:

| Component | Weight | Meaning |
|---|---|---|
| title coverage | 55% | share of topic terms present in the title |
| description coverage | 25% | share present in the description |
| combined coverage | 20% | share present in title and description together |
| URL match | small | a topic term appears in the URL |
| provider weight | small | full-text index hits outrank directory hits |
| metadata bonus | small | a page with both title and description |
| duplicate penalty | negative | other entries on the same host |

The coverage terms are combined and raised to a power, so a page matching half
of a two-word topic scores well under half of a full match. This is what stops
a shopping page titled "Research Chemicals" from ranking as a strong match for
"cybersecurity research".

Every component is stored with the result and shown in the interface under
"why this ranked here". Nothing is a black box.

## What ranking is not

The score measures lexical overlap with your topic. It is not a measure of
trust, quality, safety or legality. A high score means the page uses your
words prominently. **Best Finder never labels a source safe or legitimate.**

## Discovery

| Screen | What it runs |
|---|---|
| Best Topic Matches | Ranks the newest session's results, with explanations |
| Broad Source Discovery | Runs the topic against every registered provider, including disabled ones |
| Cross-Engine Discovery | Compares which hosts each provider found |
| Discover New Relevant Links | A fresh run whose results are compared against what is stored |
| Verify Discovered Resources | Availability checks over discovery candidates |
| Rank and Categorize Results | Recomputes relevance for a session |
| Review Discovery Evidence | Shows the stored explanation for each candidate |
| Generate Best Finder Report | Writes the Markdown report |

## Reports

The Best Finder report is the Markdown export, which opens with the session
summary, lists the queries, and presents every result with its score,
category, provider and host. It ends with the same warning that travels with
every export: relevance is lexical, and reachable is not vetted.
