# License and attribution

## Project license

Umbraseek is released under the MIT License. See `LICENSE`.

## Reference projects

No code from any reference project is included in Umbraseek. Design ideas were
taken from studying them, and each is credited in
`docs/RESEARCH_AND_ARCHITECTURE.md`.

| Project | License (from its tree) | Code reused | Design idea taken |
|---|---|---|---|
| megadose/OnionSearch | none present at snapshot | no | parallel provider querying |
| OnionSearcher/.OnionSearcher | GPL-3.0 | no | separation of crawl and query storage |
| josh0xA/darkdump | MIT | no | ad filtering, live progress |
| s-rah/onionscan | NOASSERTION | no | passive metadata subset |
| k4m4/onioff | MIT | no | availability classification vocabulary |
| ail-project/ail-framework | AGPL-3.0 | no | event-driven ingestion |
| milesrichardson/docker-onion-nmap | none present at snapshot | no | none at runtime |

Because no code was copied, the MIT license of this project is not constrained
by the GPL or AGPL terms of the reference projects. If a future contribution
copies code from any of them, that contribution must carry the source license
and this table must be updated.

## Provider terms

Umbraseek queries third-party services. Users are responsible for complying with
each provider's terms.

- **Ahmia** (https://ahmia.fi/) publishes documentation and a robots policy.
  Umbraseek queries its onion surface rather than its clearnet site, where
  automated querying is disallowed, and performs one query per variation with
  pacing.
- **Tor66** is a directory listing. Umbraseek reads its search results as an
  ordinary visitor would, with a minimum interval between requests.
- **OnionLand** is a search engine that includes paid placements. Umbraseek
  filters those placements and does not follow their tracking endpoints.

Provider names are used descriptively. This project is not affiliated with,
endorsed by, or sponsored by any of them.

## Lexicon

The synonym and concept lexicon in `topic_intelligence/lexicon.py` was written
for this project. It is not derived from WordNet, Roget, or any licensed
thesaurus.

## Icons and visual assets

The logo and favicon are original SVG drawn for this project. They contain no
third-party marks.

## Trademark and name availability

**No formal trademark search has been performed.** Name and domain availability
were checked only to the extent of confirming that a GitHub repository and a
PyPI package name were free at the snapshot. Before public promotion, the
maintainer must:

1. Search registered trademarks in the relevant jurisdictions.
2. Confirm the domain and organisation names are not in use by another software
   project.
3. Record the result here.

This section exists because an automated agent cannot perform a legal
availability check, and claiming otherwise would be misleading.
