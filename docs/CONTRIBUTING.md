# Contributing to Umbraseek

## Before you open a pull request

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Every test must pass. If you add a provider, add fixtures for it. If you change
a menu node, the tree test will tell you whether its screen is still
registered.

## What makes a good contribution

- **A provider adapter** for a source that actually works today, with a test
  that uses a saved response rather than the live site.
- **A parser fix** when a provider changes its markup. Include the response
  shape in the test fixture.
- **A lexicon improvement** for Topic Intelligence. Terms must be real and
  domain-relevant; do not pad the list to increase query counts.
- **A documentation correction**, especially where the README claims something
  the code does not do.

## What will be declined

- Active scanning, exploitation, credential handling, or anything that defeats
  a provider's access controls.
- Features that fabricate health, progress, metrics or trust scores.
- Provider integrations that were not verified to work.
- Telephone-number style additions to the variation generator.

## Rules for provider adapters

1. One file per provider in `src/umbraseek/providers/`.
2. Subclass `BaseProvider`. Do not import another adapter.
3. Declare a `ProviderMeta` with a real documentation or source URL where one
   exists, and an attribution line.
4. On an unexpected layout, raise `ProviderUnavailable` with a specific
   message. Never return an empty list and call it success.
5. Add a test using `httpx.MockTransport` with a captured response.
6. Register it in `registry.py` and add it to no default-enabled set unless it
   has been verified working.

## Commit style

Describe why, not just what. Reference the issue if one exists. Keep commits
focused.

## Reporting a broken provider

Include the output of **Provider Manager → Test Provider Integration** and the
version from `umbraseek version`. Do not include research content from your
database unless it is necessary to reproduce the problem.
