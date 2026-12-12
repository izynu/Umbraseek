# Command reference

Running `umbraseek` with no arguments opens the interactive picker when a
terminal is available. The commands below are for automation; they do not
replace the picker.

## Global

| Command | Purpose |
|---|---|
| `umbraseek` | Open the picker |
| `umbraseek tui --theme umbraseek-mono` | Open with a specific theme |
| `umbraseek version` | Print version and repository |
| `umbraseek doctor` | Health check, exit code 1 on failure |
| `umbraseek update --check` | Ask update.sh whether a newer checkout exists |

## Search

```
umbraseek search --topic TEXT [--providers LIST] [--limit N] [--variations N] [--no-verify] [--json]
```

`--providers` is a comma-separated list of provider names. With no argument the
enabled providers are used. `--variations` controls how many generated queries
to send; zero sends the topic as written.

`--json` prints a machine-readable object with the session id, counters and
results, and nothing else.

## Scan

```
umbraseek scan --session ID [--validate-only]
```

Without `--validate-only`, each stored URL receives one availability check and
the observation is appended to its history. With it, only offline address
validation runs; no network request is made.

## Run and Finder

```
umbraseek run --topic TEXT [--providers LIST] [--limit N]
umbraseek finder --topic TEXT [--limit N]
```

`run` is the full pipeline with generated variations. `finder` uses a wider
variation set aimed at discovery.

## Providers

```
umbraseek providers
umbraseek providers --enable NAME
umbraseek providers --disable NAME
umbraseek providers --test NAME
umbraseek providers --health
```

`--test` runs one query and prints the parsed hits. `--health` probes every
provider and records the result in the database.

## Export

```
umbraseek export --session ID --format json|csv|markdown|html [--out PATH]
```

## Dashboard

```
umbraseek dashboard [--host HOST] [--port PORT] [--token TOKEN]
```

Defaults to `127.0.0.1:8731`. A non-local host requires a token.

## Environment

| Variable | Effect |
|---|---|
| `UMBRASEEK_HOME` | Install and data root |
| `UMBRASEEK_DB` | Path to the database file |
| `NO_COLOR` | Force monochrome output |
| `UMBRASEEK_ASCII` | Use ASCII glyphs instead of unicode |
| `UMBRASEEK_PLAIN` | Plain output for scripts |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | A check failed or the run did not complete |
| 2 | Invalid arguments or unknown session |
