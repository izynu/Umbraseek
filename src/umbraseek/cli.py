"""Command line entry point.

`umbraseek` with no arguments always opens the interactive picker when a
terminal is available. Commands exist for automation and never replace the
picker. In a non-interactive environment the bare command prints help and exits
non-zero rather than starting a TUI that cannot render.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import sys
from pathlib import Path

from .config.settings import (
    APP_DISPLAY_NAME,
    APP_VERSION,
    REPO_URL,
    SITE_URL,
    TAGLINE,
    Settings,
    platform_info,
)
from .database.db import Database
from .jobs.manager import JobManager
from .tor.manager import TorManager, find_tor_binary


def _banner() -> str:
    from .tui.themes import LOGO

    return f"{LOGO}\n  {TAGLINE}\n  v{APP_VERSION}  ·  {REPO_URL}\n"


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="umbraseek",
        description=f"{APP_DISPLAY_NAME}: topic-based search, verified discovery, organized intelligence.",
        epilog="Run with no arguments to open the interactive picker.",
    )
    parser.add_argument("--version", action="version", version=f"{APP_DISPLAY_NAME} {APP_VERSION}")
    sub = parser.add_subparsers(dest="command")

    p_tui = sub.add_parser("tui", help="open the interactive picker")
    p_tui.add_argument("--theme", choices=["umbraseek-dark", "umbraseek-light", "umbraseek-mono"], default=None)

    p_search = sub.add_parser("search", help="run a search")
    p_search.add_argument("--topic", required=True)
    p_search.add_argument("--providers", default="")
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--variations", type=int, default=4)
    p_search.add_argument("--no-verify", action="store_true")
    p_search.add_argument("--json", action="store_true", help="emit JSON to stdout")

    p_scan = sub.add_parser("scan", help="recheck a stored session")
    p_scan.add_argument("--session", required=True)
    p_scan.add_argument("--validate-only", action="store_true")

    p_run = sub.add_parser("run", help="full workflow: search, verify, rank, store")
    p_run.add_argument("--topic", required=True)
    p_run.add_argument("--providers", default="")
    p_run.add_argument("--limit", type=int, default=20)

    p_finder = sub.add_parser("finder", help="ranked discovery for a topic")
    p_finder.add_argument("--topic", required=True)
    p_finder.add_argument("--limit", type=int, default=20)

    p_providers = sub.add_parser("providers", help="list providers and health")
    p_providers.add_argument("--test", default="", help="run one query against a provider")
    p_providers.add_argument("--enable", default="")
    p_providers.add_argument("--disable", default="")
    p_providers.add_argument("--health", action="store_true")

    p_export = sub.add_parser("export", help="export a session")
    p_export.add_argument("--session", required=True)
    p_export.add_argument("--format", choices=["json", "csv", "markdown", "html"], default="json")
    p_export.add_argument("--out", default="")

    p_dash = sub.add_parser("dashboard", help="start the local web dashboard")
    p_dash.add_argument("--host", default="")
    p_dash.add_argument("--port", type=int, default=0)
    p_dash.add_argument("--token", default="")

    sub.add_parser("doctor", help="run environment and configuration checks")
    sub.add_parser("version", help="print version information")

    p_update = sub.add_parser("update", help="check for updates")
    p_update.add_argument("--check", action="store_true")
    p_update.add_argument("--rollback", action="store_true")

    return parser


def _settings() -> Settings:
    settings = Settings.load()
    settings.ensure_dirs()
    return settings


def _open_db(settings: Settings) -> Database:
    return Database(settings.db_path)


def cmd_tui(args) -> int:
    settings = _settings()
    if args.theme:
        settings.ui.theme = args.theme
    db = _open_db(settings)
    jobs = JobManager()
    tor = TorManager(settings)
    status = asyncio.run(tor.ensure())
    from .tui.app import UmbraseekApp

    app = UmbraseekApp(settings, db, jobs, tor_status=status)
    try:
        app.run()
    finally:
        tor.stop()
        db.close()
    return 0


def _health_line(ok: bool, label: str, detail: str) -> str:
    mark = "ok  " if ok else "fail"
    return f"  [{mark}] {label:32} {detail}"


def cmd_doctor(args) -> int:
    settings = _settings()
    inf = platform_info()
    print(_banner())
    print("Environment")
    print(_health_line(True, "python", f"{inf['implementation']} {inf['python']}"))
    print(_health_line(True, "platform", f"{inf['distro']} ({inf['machine']})"))
    print(_health_line(True, "store", str(settings.home)))
    ok = True

    try:
        db = _open_db(settings)
        integrity, detail = db.integrity_check()
        print(_health_line(integrity, "database", f"{settings.db_path} ({detail})"))
        counts = db.counts()
        print(_health_line(True, "database contents",
                           f"{counts['sessions']} sessions, {counts['results']} results"))
        ok = ok and integrity
    except Exception as exc:
        print(_health_line(False, "database", str(exc)))
        ok = False

    try:
        settings.exports_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.exports_dir / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        print(_health_line(True, "exports writable", str(settings.exports_dir)))
    except OSError as exc:
        print(_health_line(False, "exports writable", str(exc)))
        ok = False

    tor = TorManager(settings)
    status = asyncio.run(tor.ensure())
    print(_health_line(status.usable, "tor", status.describe()))
    binary = find_tor_binary(settings.tor.tor_binary)
    print(_health_line(bool(binary), "tor binary", binary or "not found (set tor_binary in settings)"))
    if not status.usable:
        print("       onion providers will report unavailable; clearnet providers are unaffected")
    tor.stop()

    db = _open_db(settings)
    rows = db.providers()
    if rows:
        print("Providers")
        for row in rows:
            state = row["health"]
            enabled = "enabled" if row["enabled"] else "disabled"
            print(f"  [{state:12}] {row['name']:12} {enabled:9} {row['failure_reason'][:60]}")
    print()
    print("Result:", "healthy" if ok else "problems detected")
    return 0 if ok else 1


def _run_workflow(settings: Settings, db: Database, topic: str, providers: list[str],
                  limit: int, verify: bool, variations: int) -> dict:
    from .app.workflow import ResearchRunner, WorkflowOptions

    jobs = JobManager()
    job = jobs.create("cli", topic)
    tor = TorManager(settings)
    status = asyncio.run(tor.ensure())
    engine_ctx = None
    if variations:
        from .topic_intelligence.engine import TopicEngine

        engine_ctx = TopicEngine().generate(topic, max_variations=variations, include_questions=False)
    options = WorkflowOptions(
        topic=topic,
        variations=engine_ctx.selected_texts if engine_ctx else [topic],
        providers=providers,
        per_provider_limit=limit,
        verify=verify,
        limit_verifications=limit * max(1, len(providers)) * 2,
    )
    runner = ResearchRunner(settings, db, tor_status=status)

    async def go():
        try:
            return await jobs.run(job, lambda j: runner.run(j, options))
        finally:
            tor.stop()

    asyncio.run(go())
    summary = job.summary()
    summary["result"] = job.result
    return summary


def _enabled_providers(db: Database, requested: str) -> list[str]:
    if requested:
        return [p.strip() for p in requested.split(",") if p.strip()]
    rows = [r["name"] for r in db.providers() if r["enabled"]]
    return rows or ["ahmia"]


def cmd_search(args) -> int:
    settings = _settings()
    db = _open_db(settings)
    providers = _enabled_providers(db, args.providers)
    summary = _run_workflow(settings, db, args.topic, providers, args.limit,
                            not args.no_verify, args.variations or 0)
    result = summary.get("result")
    if args.json:
        import json

        payload = {
            "session": summary["job_id"],
            "topic": args.topic,
            "status": summary["status"],
            "counters": summary["counters"],
            "counts": getattr(result, "counts", {}),
            "results": [
                {"url": r["url"], "title": r["title"], "provider": r["provider"],
                 "relevance": r["relevance_score"], "category": r["category"]}
                for r in (getattr(result, "results", None) or [])
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        _print_summary(summary)
    db.close()
    return 0 if summary["status"] == "completed" else 1


def _print_summary(summary: dict) -> None:
    c = summary["counters"]
    print(f"session      {summary['job_id']}")
    print(f"status       {summary['status']}")
    print(f"elapsed      {summary['elapsed']}s")
    print(f"queries      {c.get('queries_sent', 0)}")
    print(f"results      {c.get('results_unique', 0)} unique, {c.get('duplicates_removed', 0)} duplicates removed")
    print(f"reachable    {c.get('verified_reachable', 0)}")
    print(f"unreachable  {c.get('verified_failed', 0)}")
    if summary.get("errors"):
        print("errors:")
        for err in summary["errors"]:
            print(f"  {err}")


def cmd_run(args) -> int:
    return cmd_search(argparse.Namespace(topic=args.topic, providers=args.providers,
                                         limit=args.limit, no_verify=False,
                                         variations=4, json=False))


def cmd_finder(args) -> int:
    return cmd_search(argparse.Namespace(topic=args.topic, providers="", limit=args.limit,
                                         no_verify=False, variations=6, json=False))


def cmd_scan(args) -> int:
    from .verification.onion import validate as validate_onion

    settings = _settings()
    db = _open_db(settings)
    session = db.get_session(args.session)
    if session is None:
        print(f"no such session: {args.session}", file=sys.stderr)
        return 2
    results = db.results_for_session(args.session)
    print(f"session {args.session}: {session.topic} ({len(results)} results)")
    if args.validate_only:
        for r in results:
            check = validate_onion(r["url"])
            print(f"  {check.status.value:18} {r['host'][:50]}")
        return 0
    from .core.http import build_client
    from .verification.verifier import Verifier

    tor = TorManager(settings)
    status = asyncio.run(tor.ensure())

    async def go():
        client = build_client(settings, status)
        verifier = Verifier(client, timeout=settings.verify.timeout, tor_available=status.usable)
        try:
            for r in results:
                v = await verifier.verify(r["url"])
                db.add_verification(r["id"], r["url"], v.state.value, status_code=v.status_code,
                                    final_url=v.final_url, redirect_chain=v.redirect_chain,
                                    elapsed_ms=v.elapsed_ms, error_class=v.error_class,
                                    error_detail=v.error_detail)
                print(f"  {v.label:22} {r['host'][:50]}")
        finally:
            await client.aclose()
            tor.stop()

    asyncio.run(go())
    db.close()
    return 0


def cmd_providers(args) -> int:
    settings = _settings()
    db = _open_db(settings)
    if args.enable:
        db.set_provider_state(args.enable, enabled=True)
        db.conn.execute("UPDATE providers SET health='not_tested' WHERE name=?", (args.enable,))
        db.conn.commit()
        print(f"enabled {args.enable}")
    if args.disable:
        db.set_provider_state(args.disable, enabled=False)
        db.conn.execute("UPDATE providers SET health='disabled' WHERE name=?", (args.disable,))
        db.conn.commit()
        print(f"disabled {args.disable}")
    if args.test:
        from .core.http import build_client
        from .providers.registry import build

        tor = TorManager(settings)
        status = asyncio.run(tor.ensure())
        if not status.usable:
            print("tor unavailable; onion providers cannot be tested", file=sys.stderr)

        async def go():
            client = build_client(settings, status)
            try:
                provider = build(args.test, client=client, min_interval=0.5, timeout=40)
                hits = await provider.run_search("cybersecurity", limit=5)
                for hit in hits:
                    print(f"  {hit.title[:60]:62} {hit.url[:70]}")
                return len(hits)
            finally:
                await client.aclose()
                tor.stop()

        try:
            n = asyncio.run(go())
            print(f"{n} hits from {args.test}")
        except Exception as exc:
            print(f"test failed: {exc}", file=sys.stderr)
            db.close()
            return 1
    if args.health:
        from .core.http import build_client
        from .providers.registry import build

        tor = TorManager(settings)
        status = asyncio.run(tor.ensure())

        async def go():
            client = build_client(settings, status)
            try:
                for row in db.providers():
                    provider = build(row["name"], client=client, min_interval=0.4, timeout=30)
                    if provider.meta.requires_tor and not status.usable:
                        print(f"  {'skipped':12} {row['name']:12} requires Tor")
                        continue
                    health = await provider.probe()
                    print(f"  {health.value:12} {row['name']:12} {provider.last_error[:60]}")
                    db.set_provider_state(row["name"], health=health.value,
                                          failure_reason=provider.last_error,
                                          success=health.value == "operational")
            finally:
                await client.aclose()
                tor.stop()

        asyncio.run(go())
        db.close()
        return 0
    for row in db.providers():
        enabled = "enabled" if row["enabled"] else "disabled"
        print(f"  {row['name']:12} {row['health']:12} {enabled:9} {row['failure_reason'][:60]}")
    db.close()
    return 0


def cmd_export(args) -> int:
    from .exports import export_session

    settings = _settings()
    db = _open_db(settings)
    if db.get_session(args.session) is None:
        print(f"no such session: {args.session}", file=sys.stderr)
        return 2
    directory = Path(args.out).parent if args.out else settings.exports_dir
    path = export_session(db, args.session, args.format, directory)
    if args.out and Path(args.out) != path:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        path.replace(target)
        path = target
    print(path)
    db.close()
    return 0


def cmd_dashboard(args) -> int:
    from .dashboard import serve

    settings = _settings()
    host = args.host or settings.dashboard.host
    port = args.port or settings.dashboard.port
    token = args.token or settings.dashboard.token
    print(f"dashboard: http://{host}:{port}/")
    if token:
        print("token required; append ?token=... to the URL")
    serve(host, port, token)
    return 0


def cmd_version(args) -> int:
    print(f"{APP_DISPLAY_NAME} {APP_VERSION}")
    print(TAGLINE)
    print(f"repository: {REPO_URL}")
    print(f"website:    {SITE_URL}")
    return 0


def cmd_update(args) -> int:
    script = Path(__file__).resolve().parents[2] / "update.sh"
    if not script.exists():
        print("update.sh is not present next to the installation; "
              "re-install or run update.sh from the source checkout.", file=sys.stderr)
        return 1
    argv = [str(script)]
    if args.check:
        argv.append("--check")
    if args.rollback:
        argv.append("--rollback")
    os.execv(str(script), argv)
    return 0


def _print_help_when_noninteractive() -> int:
    parser = build_parser()
    print(_banner())
    parser.print_help()
    print("\nThis environment is not an interactive terminal, so the picker was not started.")
    print("Use a subcommand, for example: umbraseek search --topic \"cybersecurity research\"")
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        if _interactive():
            return cmd_tui(argparse.Namespace(theme=None))
        return _print_help_when_noninteractive()
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "tui": cmd_tui,
        "search": cmd_search,
        "scan": cmd_scan,
        "run": cmd_run,
        "finder": cmd_finder,
        "providers": cmd_providers,
        "export": cmd_export,
        "dashboard": cmd_dashboard,
        "doctor": cmd_doctor,
        "version": cmd_version,
        "update": cmd_update,
    }
    if args.command is None:
        if _interactive():
            return cmd_tui(argparse.Namespace(theme=None))
        return _print_help_when_noninteractive()
    handler = handlers.get(args.command)
    if handler is None:
        parser.print_help()
        return 2
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
