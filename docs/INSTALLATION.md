# Installation

## Supported systems

Tested on Kali Linux, Debian 12 and Ubuntu 22.04/24.04. Other Linux
distributions will generally work; the installer reports when it is outside
the tested set rather than silently assuming.

## Requirements

- Python 3.10 or newer including `venv`
- About 200 MB of free disk space
- Tor, for onion providers

If your distribution splits out the venv module:

```bash
sudo apt install python3 python3-venv
```

Tor is usually:

```bash
sudo apt install tor
sudo systemctl start tor
```

## Installing

```bash
git clone https://github.com/izynu/Umbraseek.git
cd Umbraseek
./install.sh
```

### What the installer does

1. Prints the banner and starts a log.
2. Detects the distribution and warns if it is outside the tested set.
3. Checks disk space and warns if running as root.
4. Finds a suitable Python and confirms the venv module is present.
5. Checks for a Tor binary and a listening SOCKS port.
6. Creates the install layout under the prefix.
7. Copies the application, moving any previous copy into `backups/`.
8. Creates a virtual environment.
9. Installs the package and its dependencies into that environment.
10. Writes default settings if none exist.
11. Creates and verifies the database.
12. Installs a launcher and, where possible, a symlink in `~/.local/bin`.
13. Writes an installation manifest listing every path it owns.
14. Runs the application's own `doctor` and reports the result.

The installer is idempotent. Running it again upgrades in place and preserves
your settings and data.

### Options

```
--prefix DIR   install root (default ~/.umbraseek, or $UMBRASEEK_HOME)
--yes          accept defaults
--no-tor       reduce Tor checks to informational
--plain        no colour or animation
--verbose      show subprocess output
```

## Exit codes

- `0` installed and passed its health check
- `1` installed but a check failed, or installation could not complete
- `2` invalid arguments

## Verifying

```bash
umbraseek doctor
umbraseek version
```

`doctor` reports Python, platform, store path, database integrity, export
writability, Tor state, Tor binary, and per-provider health. It exits non-zero
if a real check fails.

## Uninstalling

```bash
./uninstall.sh --preview
./uninstall.sh
./uninstall.sh --purge-data
```

## Updating

```bash
./update.sh --check
./update.sh
./update.sh --rollback
```
