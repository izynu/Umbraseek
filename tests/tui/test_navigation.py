"""TUI tests: navigation, every menu node, filtering, resize and cancellation.

These run Textual in headless mode, so they exercise real widgets and real
key handling rather than simulating them.
"""

import pytest
import pytest_asyncio

from umbraseek.config.settings import Settings
from umbraseek.database.db import Database
from umbraseek.jobs.manager import JobManager
from umbraseek.tui.app import UmbraseekApp
from umbraseek.tui.menu_tree import MAIN_MENU, index_tree, walk_tree
from umbraseek.tui.screens.dispatch import build_screen


@pytest.fixture
def settings(tmp_path):
    return Settings()


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "t.db")
    write_database_fixture(database)
    yield database
    database.close()


def write_database_fixture(database):
    database.create_session("s1", "search_scan", "cybersecurity research", "full", ["ahmia"], ["q"], {})
    rid = database.add_result("s1", "http://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.onion/x",
                              "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.onion",
                              "ahmia", title="Alpha", description="desc")
    database.update_result(rid, relevance_score=66.0, category="relevant")
    database.add_verification(rid, "http://x.onion", "reachable", 200)


@pytest_asyncio.fixture
async def app(settings, db):
    instance = UmbraseekApp(settings, db, JobManager(), tor_status=None)
    return instance


def test_tree_is_complete():
    nodes = list(walk_tree())
    assert len(MAIN_MENU) == 13
    leaves = [n for n in nodes if not n.is_menu]
    assert len(leaves) == 97
    for leaf in leaves:
        assert leaf.screen, f"{leaf.key} has no screen"
        assert build_screen(leaf.screen) is not None, f"{leaf.key} -> {leaf.screen} unregistered"


def test_tree_keys_unique():
    keys = [n.key for n in walk_tree()]
    assert len(keys) == len(set(keys))


def test_main_menu_labels_match_spec():
    labels = [n.label for n in MAIN_MENU]
    assert labels == [
        "Search", "Scan", "Search & Scan", "Topic Intelligence", "Best Finder",
        "Deep Discovery", "Research Sessions", "Results & Analysis",
        "Export & Reports", "Provider Manager", "Settings & Diagnostics",
        "Help & Documentation", "Exit",
    ]


@pytest.mark.asyncio
async def test_main_picker_opens_first(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        assert app.path[-1].key == "root"
        menu = app.query_one("#menu")
        assert len(menu.entries) == 13
        assert menu.entries[0].label == "Search"


@pytest.mark.asyncio
async def test_number_key_navigation(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("3")
        await pilot.pause()
        assert app.path[-1].key == "search_scan"
        # Second level: Full Topic Search & Scan
        await pilot.press("2")
        await pilot.pause()
        assert app.path[-1].key == "ss.full"
        inputs = app.query("Input")
        assert any(i.id == "topic" for i in inputs)


@pytest.mark.asyncio
async def test_arrow_and_enter_navigation(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("down")
        await pilot.press("enter")
        await pilot.pause()
        assert app.path[-1].key == "scan"


@pytest.mark.asyncio
async def test_escape_returns_one_level(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("3")
        await pilot.pause()
        assert len(app.path) == 2
        await pilot.press("escape")
        await pilot.pause()
        assert app.path[-1].key == "root"


@pytest.mark.asyncio
async def test_q_returns_one_level(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("2")
        await pilot.pause()
        await pilot.press("q")
        await pilot.pause()
        assert app.path[-1].key == "root"


@pytest.mark.asyncio
async def test_filter_narrows_menu(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("slash")
        await pilot.pause()
        assert app.query_one("#filter").has_class("visible")
        for ch in "prov":
            await pilot.press(ch)
        await pilot.pause()
        entries = app.query_one("#menu").entries
        assert [e.label for e in entries] == ["Provider Manager"]
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.query_one("#menu").entries) == 13


@pytest.mark.asyncio
async def test_breadcrumb_tracks_depth(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("3")
        await pilot.pause()
        crumb = app.query_one("#crumb")
        assert crumb._parts == ["Umbraseek", "Search & Scan"]


@pytest.mark.asyncio
async def test_every_leaf_renders(settings, db):
    """Walk every leaf and assert a view mounts without raising."""
    parents = {}
    for parent in walk_tree():
        for child in parent.children:
            parents[child.key] = parent
    failures = []
    leaves = [n for n in walk_tree() if not n.is_menu]
    for node in leaves:
        instance = UmbraseekApp(settings, db, JobManager(), tor_status=None)
        try:
            async with instance.run_test(size=(120, 44)) as pilot:
                instance.path = [instance.root]
                parent = parents.get(node.key)
                if parent is not None and parent.key != "root":
                    instance.path.append(parent)
                instance._render_node(node)
                for _ in range(3):
                    await pilot.pause(0.02)
                mounted = [c for c in instance.query_one("#left").children if c.id != "menu"]
                if not mounted:
                    failures.append((node.key, "no view"))
        except Exception as exc:  # pragma: no cover - reported below
            failures.append((node.key, f"{type(exc).__name__}: {exc}"))
    assert not failures, failures


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (60, 20), (160, 50)])
async def test_renders_at_various_sizes(settings, db, size):
    instance = UmbraseekApp(settings, db, JobManager(), tor_status=None)
    async with instance.run_test(size=size) as pilot:
        await pilot.pause()
        assert instance.query_one("#menu").entries
        await pilot.resize_terminal(*size)
        await pilot.pause()


@pytest.mark.asyncio
async def test_cancel_without_job_is_informative(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+c")
        await pilot.pause()
        # App still alive and on the same node.
        assert app.path[-1].key == "root"


@pytest.mark.asyncio
async def test_search_form_requires_topic(settings, db):
    instance = UmbraseekApp(settings, db, JobManager(), tor_status=None)
    async with instance.run_test(size=(120, 44)) as pilot:
        await pilot.pause()
        await pilot.press("3")
        await pilot.press("2")
        await pilot.pause()
        view = next(c for c in instance.query_one("#left").children if c.id != "menu")
        # Submitting an empty topic must report an error instead of starting a
        # job. The button scrolls out of view in a short terminal, so drive the
        # same code path the button press uses.
        view._start()
        await pilot.pause()
        rendered = str(view.query_one("#run-status").render())
        assert "required" in rendered.lower()
        assert view._job is None


@pytest.mark.asyncio
async def test_help_action_does_not_crash(app):
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        await pilot.press("question_mark")
        await pilot.pause()
        assert app.path[-1].key == "root"
