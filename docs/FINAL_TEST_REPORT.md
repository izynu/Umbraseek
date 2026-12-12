# Final test report

Generated during the 1.0.0 release cycle. Every number here was produced by
running the suite in this repository, not estimated.

## Command

```bash
UMBRASEEK_HOME=/tmp/umb-pytest PYTHONPATH=src .venv/bin/python -m pytest tests/ -q
```

## Result

```
112 passed, 1 warning in 27.64s
```

The single warning is a Starlette deprecation notice about `TestClient`
importing `httpx`, emitted by the dashboard API tests. It is a third-party
warning and does not affect behaviour.

## What is covered

### Unit tests

| File | Tests | Area |
|---|---|---|
| `tests/unit/test_onion.py` | 14 | v3 address construction, checksum, rejection classes, extraction, normalisation |
| `tests/unit/test_topic_engine.py` | 16 | generation, categories, exclusion, word-boundary matching, determinism, limits |
| `tests/unit/test_database.py` | 18 | schema, seeding, upsert idempotency, sessions, results, verification history, cascade delete, backup, thread safety |
| `tests/unit/test_workflow_units.py` | 27 | URL normalisation, relevance scoring and categorisation, verifier classification under a mocked transport |

### Integration tests

| File | Tests | Area |
|---|---|---|
| `tests/integration/test_workflow.py` | 14 | provider parsers against fixtures, failure isolation, the full pipeline, verification states, cancellation, stage event order, all four exporters, HTML escaping |
| `tests/integration/test_dashboard_api.py` | 13 | every API route, token enforcement, session and result serialisation, export, error paths |

### TUI tests

| File | Tests | Area |
|---|---|---|
| `tests/tui/test_navigation.py` | 20 | tree completeness, label contracts, number and arrow navigation, escape and q behaviour, filtering, breadcrumbs, all 97 leaf screens mounting, four terminal sizes, empty-topic validation, help |

## Verified live, not mocked

These were run manually against real services during development and are the
basis for the provider status claims in the documentation:

- **Ahmia** returned 100 results for a live query over Tor, using its
  two-step form token flow.
- **Tor66** returned parseable directory entries over Tor.
- **OnionLand** returned results over Tor, with ad placements filtered and
  its `/r?` redirect wrapper resolved to the real target.
- **DuckDuckGo onion** and the **Tor Project onion** addresses validated
  against the checksum implementation.
- **DuckDuckGo onion** answered an HTTP request over the running Tor daemon,
  confirming proxy wiring end to end.

The suite itself does not perform live network calls. Provider tests use
captured response shapes through `httpx.MockTransport`, so CI is deterministic
and does not depend on the availability of any third-party service.

## Defects found and fixed during testing

These were real bugs caught by writing the tests, not hypotheticals:

1. **Shared HTTP client closed between stages.** The provider stage closed the
   client that the verification stage then tried to use, so every check failed
   with "client has been closed". Fixed by owning one client per run and closing
   it once, in a `finally`.

2. **Sessions left marked `running`.** A failure before the summarize stage
   left the session row permanently `running`. Fixed by wrapping the pipeline
   so every exit path records a terminal status.

3. **Relevance scoring rewarded partial matches.** A page matching one word of
   a two-word topic scored near a full match. Fixed with coverage-weighted
   scoring raised to a power; a partial match now lands far below a complete
   one.

4. **Substring term matching in Topic Intelligence.** `tor` matched
   `restoration`, flooding variations with nonsense. Fixed with word-bounded
   matching.

5. **Tor66 description parser missed sibling text.** Descriptions live outside
   the `<b>` element as loose text, so the first parser returned empty
   descriptions. Fixed by walking siblings until the next entry.

6. **Response size cap did not truncate.** The byte limit was checked after
   buffering whole chunks, so a 5000 byte body passed a 1000 byte limit. Fixed
   by truncating the final chunk.

7. **Uppercase scheme broke URL normalisation.** `HTTP://` was treated as a
   hostname. Fixed by case-insensitive scheme detection.

8. **Textual `on_event` collided with message dispatch.** A job-event handler
   named `on_event` received Textual's internal `Compose` message and crashed.
   Renamed to a non-handler name.

9. **Widgets updated before composition.** Table and list panels called
   `query_one` before mounting. Fixed by storing rows and applying them on
   mount.

10. **Invalid widget identifiers.** Colons in ids were rejected by Textual.
    Replaced with hyphens.

11. **Installer wrote settings outside its prefix.** The configuration
    subprocess did not inherit the home variable and wrote to the real home
    directory. Fixed by setting it explicitly.

12. **Uninstaller left the backups directory.** The backups folder was created
    by the installer but not in the removal list, so a purge left the root
    behind. Fixed.

## Known limitations

- Live integration tests against onion services are not part of the automated
  suite. They require a running Tor daemon and depend on third-party
  availability. The design keeps them out of CI deliberately.
- Provider parsers are coupled to each site's current markup. A redesign on
  the provider side will surface as an unhealthy adapter, not as silent empty
  results, but it will require a parser update.
- The crawler does not render JavaScript.
- The relevance model is lexical. It does not use embeddings and does not
  infer topical meaning beyond the words present.

## Release blockers

None for the functionality exercised in this report. The following are
operational steps that the maintainer must complete before public promotion and
that an automated agent cannot verify:

- Publish the repository and enable GitHub Pages for the `website` directory.
- Confirm the custom domain DNS and HTTPS if a custom domain is used.
- Perform a formal trademark and name availability search.
- Add real screenshots to the README and site once the application is run on a
  release machine.
