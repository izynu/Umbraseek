# Security model

Umbraseek is a passive research client. This document describes what it
touches, what it refuses to do, and where the boundaries are.

## Network behaviour

| Action | What leaves the machine |
|---|---|
| Search | A query string to each provider you selected |
| Verification | One GET request to each URL you asked to check |
| Crawling | GET requests to links discovered within your configured limits |
| Anything else | Nothing |

There is no telemetry, no update check on startup, and no analytics. The only
outbound requests are the ones a workflow explicitly makes.

## Tor handling

- Onion names are resolved by the SOCKS proxy, not the local resolver. There is
  no DNS leak path for `.onion` traffic.
- When Tor is unavailable, onion requests are refused before they are
  attempted, and are recorded as `skipped`, not as failures of the site.
- Umbraseek can start a Tor binary you point it at, under its own data
  directory, and stops it when it exits. It never modifies a system Tor
  configuration.

## Untrusted content

Web pages are hostile input.

- HTML is parsed with BeautifulSoup and lxml. No JavaScript is executed.
- Response bodies are capped at a byte limit (`crawl.max_response_bytes`,
  default 1 MB), and the cap is enforced while reading, not after buffering.
- Extracted text is stored as data. It is never evaluated, templated, or
  interpreted as instructions.
- Export templates HTML-escape every interpolated value.
- The HTML report contains no scripts.

## Request scope

- Verification is one ordinary GET per URL. No port scanning, no path
  enumeration, no authentication attempts, no CAPTCHA solving.
- Redirects are reported rather than chased by default, and are bounded when
  following is enabled.
- Rate limiting is per provider and configurable. A 429 is honoured, not
  retried harder.

## Crawling

- Depth, page count, links per page and response size are hard limits.
- Same-origin is the default.
- `robots.txt` is fetched and respected by default.
- The crawler starts only from URLs already stored in a session.

## Local data

- One SQLite file plus configuration, both under the installation prefix.
- The database is not encrypted at rest. If your threat model includes a
  compromised local disk, use full-disk encryption.
- Logs can be configured to redact hosts.
- Retention is configurable; zero means keep until deleted.

## Dashboard

- Binds to `127.0.0.1` by default.
- Binding to any other address requires a token; the server refuses to start
  without one.
- The token is compared in constant time and may be supplied as a header or a
  query parameter.

## Reporting a vulnerability

Open a private security advisory on the repository rather than a public issue.
Include the version, the configuration that reproduces the problem, and the
narrowest reproduction you can produce.
