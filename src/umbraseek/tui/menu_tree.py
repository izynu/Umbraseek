"""The menu tree.

This module is the single definition of the product's navigation. Every entry
here is wired to a real handler in the UI; none are placeholders. Keeping the
tree declarative makes it testable: a test can walk the whole tree and assert
that each node resolves to an action.

Each Node has:
  key        stable identifier, used in tests and in the CLI
  label      what the user sees
  help       one line shown in the description panel
  screen     which screen builder handles it
  children   submenu entries
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Node:
    key: str
    label: str
    help: str
    screen: str = ""
    children: tuple["Node", ...] = ()

    @property
    def is_menu(self) -> bool:
        return bool(self.children)


def _n(key: str, label: str, help: str, **kwargs) -> Node:
    return Node(key=key, label=label, help=help, **kwargs)


# ---------------------------------------------------------------------------
# Submenus
# ---------------------------------------------------------------------------

SEARCH_MENU = (
    _n("search.topic", "Topic-Based Search", "One topic becomes several traceable queries, then a federated search.", screen="search_topic"),
    _n("search.multi", "Multi-Engine Search", "Send the same query to several providers with bounded concurrency.", screen="search_multi"),
    _n("search.phrase", "Exact Phrase Search", "Quote the topic so engines match the phrase rather than words.", screen="search_phrase"),
    _n("search.advanced", "Advanced Search", "Compose required, optional and excluded terms before searching.", screen="search_advanced"),
    _n("search.keywords", "Keyword Combination Search", "Build queries from chosen keyword subsets.", screen="search_keywords"),
    _n("search.provider", "Search a Specific Provider", "Run a query against one provider only.", screen="search_provider"),
    _n("search.profile", "Search Saved Topic Profile", "Reuse a stored topic and its variation set.", screen="search_profile"),
    _n("search.history", "Search History", "Browse previous search sessions and reopen their results.", screen="search_history"),
)

SCAN_MENU = (
    _n("scan.current", "Scan Current Topic Results", "Re-check every result in the most recent session.", screen="scan_current"),
    _n("scan.selected", "Scan Selected Search Results", "Pick results from a session and check them again.", screen="scan_selected"),
    _n("scan.validate", "Validate Onion Addresses", "Check address syntax, checksum and version without any network request.", screen="scan_validate"),
    _n("scan.availability", "Check Link Availability", "Send one ordinary request per URL and classify the outcome.", screen="scan_availability"),
    _n("scan.metadata", "Inspect Page Metadata", "Retrieve title and description for reachable pages.", screen="scan_metadata"),
    _n("scan.recheck", "Recheck Saved URLs", "Repeat availability checks on URLs stored in an earlier session.", screen="scan_recheck"),
    _n("scan.compare", "Compare Previous Verification Results", "Diff two verification passes for the same session.", screen="scan_compare"),
    _n("scan.history", "View Scan History", "Every verification observation, newest first.", screen="scan_history"),
)

SEARCH_SCAN_MENU = (
    _n("ss.quick", "Quick Search & Scan", "A short run: one query set, two providers, a small result cap.", screen="ss_quick"),
    _n("ss.full", "Full Topic Search & Scan", "The complete pipeline from topic to stored, ranked, verified findings.", screen="ss_full"),
    _n("ss.multi", "Multi-Engine Search & Scan", "Full pipeline with explicit provider and concurrency control.", screen="ss_multi"),
    _n("ss.custom", "Custom Provider Search & Scan", "Full pipeline against providers you select one by one.", screen="ss_custom"),
    _n("ss.categorize", "Search, Verify & Categorize", "Full pipeline with an emphasis on relevance categories.", screen="ss_categorize"),
    _n("ss.resume", "Resume Previous Session", "Continue an interrupted session without losing prior results.", screen="ss_resume"),
)

TOPIC_MENU = (
    _n("topic.generate", "Generate Topic Variations", "Produce grouped, traceable query variations.", screen="topic_generate"),
    _n("topic.related", "Find Related Keywords", "Terms that co-occur with the topic in the domain lexicon.", screen="topic_related"),
    _n("topic.synonyms", "Find Synonyms", "Alternative phrasings of the topic.", screen="topic_synonyms"),
    _n("topic.broader", "Explore Broader Topics", "Parent concepts to widen recall.", screen="topic_broader"),
    _n("topic.narrower", "Explore Narrower Topics", "Subtopic concepts to sharpen the search.", screen="topic_narrower"),
    _n("topic.technical", "Generate Technical Terminology", "Documentation, specification and report framing.", screen="topic_technical"),
    _n("topic.questions", "Create Question-Based Searches", "Question forms that surface Q&A and forum content.", screen="topic_questions"),
    _n("topic.excluded", "Manage Excluded Keywords", "Terms that are stripped from every generated query.", screen="topic_excluded"),
    _n("topic.languages", "Manage Language Variations", "Add language qualifiers to the variation set.", screen="topic_languages"),
    _n("topic.save", "Save Topic Profile", "Store the current topic and its selected variations.", screen="topic_save"),
    _n("topic.profiles", "View Previous Topic Profiles", "Reopen a stored topic profile.", screen="topic_profiles"),
)

BEST_FINDER_MENU = (
    _n("finder.matches", "Best Topic Matches", "Rank every result by explainable topic relevance.", screen="finder_matches"),
    _n("finder.broad", "Broad Source Discovery", "Widen the provider set to find sources the first pass missed.", screen="finder_broad"),
    _n("finder.cross", "Cross-Engine Discovery", "Compare what each provider returns for the same topic.", screen="finder_cross"),
    _n("finder.new", "Discover New Relevant Links", "Search new variations and keep only links not already stored.", screen="finder_new"),
    _n("finder.verify", "Verify Discovered Resources", "Run passive availability checks over discovery candidates.", screen="finder_verify"),
    _n("finder.rank", "Rank and Categorize Results", "Recompute relevance and category for a session.", screen="finder_rank"),
    _n("finder.evidence", "Review Discovery Evidence", "Show why each candidate ranked where it did.", screen="finder_evidence"),
    _n("finder.report", "Generate Best Finder Report", "Write a ranked report with provenance for every finding.", screen="finder_report"),
)

DISCOVERY_MENU = (
    _n("deep.links", "Discover from Verified Links", "Follow links from pages that passed verification, bounded by depth and page count.", screen="deep_links"),
    _n("deep.continue", "Continue Existing Discovery", "Resume a discovery session from its frontier.", screen="deep_continue"),
    _n("deep.related", "Explore Related Pages", "Queue pages linked from a selected result.", screen="deep_related"),
    _n("deep.review", "Review Newly Discovered Links", "Inspect what a discovery run added.", screen="deep_review"),
    _n("deep.compare", "Compare Discovery Sessions", "See what one discovery run found that another did not.", screen="deep_compare"),
    _n("deep.report", "Generate Discovery Report", "Export the crawl graph and its evidence.", screen="deep_report"),
)

SESSIONS_MENU = (
    _n("sessions.active", "Active Sessions", "Sessions currently marked running.", screen="sessions_active"),
    _n("sessions.completed", "Completed Sessions", "Finished sessions with their stats.", screen="sessions_completed"),
    _n("sessions.failed", "Failed Sessions", "Sessions that ended with an error.", screen="sessions_failed"),
    _n("sessions.cancelled", "Cancelled Sessions", "Sessions cancelled by the user.", screen="sessions_cancelled"),
    _n("sessions.resume", "Resume Supported Sessions", "Continue a session that can be resumed.", screen="sessions_resume"),
    _n("sessions.delete", "Delete Selected Session", "Remove a session and its results after confirmation.", screen="sessions_delete"),
)

RESULTS_MENU = (
    _n("results.all", "All Results", "Every stored result, newest first.", screen="results_all"),
    _n("results.reachable", "Reachable Links", "Results whose latest check was successful.", screen="results_reachable"),
    _n("results.unavailable", "Unavailable Links", "Results whose latest check failed.", screen="results_unavailable"),
    _n("results.duplicates", "Duplicate Results", "Hosts that produced more than one result.", screen="results_duplicates"),
    _n("results.unverified", "Unverified Links", "Results that have not been checked.", screen="results_unverified"),
    _n("results.relevance", "Relevance Categories", "Group results by relevance category.", screen="results_relevance"),
    _n("results.sources", "Source Breakdown", "Counts by provider.", screen="results_sources"),
    _n("results.detail", "Individual Result Details", "Open one result with its full verification history.", screen="results_detail"),
)

EXPORT_MENU = (
    _n("export.json", "JSON", "Complete machine-readable session export.", screen="export_json"),
    _n("export.csv", "CSV", "One row per result for spreadsheets.", screen="export_csv"),
    _n("export.markdown", "Markdown", "A readable report suitable for notes or a repository.", screen="export_markdown"),
    _n("export.html", "HTML", "A self-contained report with no external assets.", screen="export_html"),
    _n("export.summary", "Research Summary", "Topic, providers, counts and notable findings.", screen="export_summary"),
    _n("export.provider", "Provider Report", "Per-provider yield, failures and timing.", screen="export_provider"),
    _n("export.verification", "Verification Report", "Every availability observation for the session.", screen="export_verification"),
    _n("export.discovery", "Discovery Report", "Crawl frontier, visited nodes and discovered links.", screen="export_discovery"),
)

PROVIDER_MENU = (
    _n("providers.view", "View Providers", "Registered providers and their capabilities.", screen="providers_view"),
    _n("providers.enable", "Enable Provider", "Turn a provider on for future searches.", screen="providers_enable"),
    _n("providers.disable", "Disable Provider", "Turn a provider off without deleting its config.", screen="providers_disable"),
    _n("providers.health", "Check Provider Health", "Perform a real health check and record the result.", screen="providers_health"),
    _n("providers.configure", "Configure Provider", "Inspect and edit provider settings.", screen="providers_configure"),
    _n("providers.failures", "View Failures", "Recent provider errors.", screen="providers_failures"),
    _n("providers.docs", "View Provider Documentation", "Where each integration is documented.", screen="providers_docs"),
    _n("providers.test", "Test Provider Integration", "Run one query and show the parsed hits.", screen="providers_test"),
)

SETTINGS_MENU = (
    _n("settings.general", "General Settings", "Defaults that apply to every workflow.", screen="settings_general"),
    _n("settings.tor", "Tor Connection", "Mode, proxy address and connection test.", screen="settings_tor"),
    _n("settings.network", "Network Configuration", "Timeouts, concurrency and rate limits.", screen="settings_network"),
    _n("settings.database", "Database", "Location, size, integrity check and backup.", screen="settings_database"),
    _n("settings.limits", "Search Limits", "Default result caps and variation counts.", screen="settings_limits"),
    _n("settings.crawl", "Crawling Limits", "Depth, page count and response size limits.", screen="settings_crawl"),
    _n("settings.theme", "Terminal Themes", "Dark, light, monochrome and NO_COLOR behaviour.", screen="settings_theme"),
    _n("settings.logging", "Logging", "Log level and where logs are written.", screen="settings_logging"),
    _n("settings.privacy", "Privacy", "What is stored, retention and redaction.", screen="settings_privacy"),
    _n("settings.install", "Installation Information", "Paths, versions and the installation manifest.", screen="settings_install"),
    _n("settings.health", "Health Checks", "Database, Tor, providers and export directory.", screen="settings_health"),
    _n("settings.version", "Version and Updates", "Installed version and update instructions.", screen="settings_version"),
)

HELP_MENU = (
    _n("help.quickstart", "Quick Start", "The shortest path from install to a verified result.", screen="help_quickstart"),
    _n("help.keys", "Keyboard Reference", "Every binding in the application.", screen="help_keys"),
    _n("help.concepts", "Core Concepts", "Topics, variations, providers, verification and relevance.", screen="help_concepts"),
    _n("help.providers", "Provider Guide", "What each provider does and what it cannot do.", screen="help_providers"),
    _n("help.commands", "Command Line Reference", "Non-interactive usage for automation.", screen="help_commands"),
    _n("help.security", "Security and Responsible Use", "What the tool does not do, and why.", screen="help_security"),
    _n("help.about", "About Umbraseek", "Version, repository and license.", screen="help_about"),
)

# ---------------------------------------------------------------------------
# Root
# ---------------------------------------------------------------------------

MAIN_MENU = (
    _n("search", "Search", "Turn a topic into queries and collect results from onion indexes.", children=SEARCH_MENU),
    _n("scan", "Scan", "Validate addresses and passively check whether links answer.", children=SCAN_MENU),
    _n("search_scan", "Search & Scan", "The complete pipeline: topic, queries, results, checks, report.", children=SEARCH_SCAN_MENU),
    _n("topic", "Topic Intelligence", "Inspect and control how a topic becomes queries.", children=TOPIC_MENU),
    _n("finder", "Best Finder", "Rank and explain the best matches for a topic.", children=BEST_FINDER_MENU),
    _n("deep", "Deep Discovery", "Bounded, topic-focused crawling from verified seeds.", children=DISCOVERY_MENU),
    _n("sessions", "Research Sessions", "Browse, resume and delete research sessions.", children=SESSIONS_MENU),
    _n("results", "Results & Analysis", "Explore stored results by state, source and relevance.", children=RESULTS_MENU),
    _n("export", "Export & Reports", "Write session data as JSON, CSV, Markdown or HTML.", children=EXPORT_MENU),
    _n("providers", "Provider Manager", "Inspect, enable, test and troubleshoot search providers.", children=PROVIDER_MENU),
    _n("settings", "Settings & Diagnostics", "Configuration, health checks and installation details.", children=SETTINGS_MENU),
    _n("help", "Help & Documentation", "Concepts, keys, commands and responsible use.", children=HELP_MENU),
    _n("exit", "Exit", "Leave Umbraseek. Running jobs are cancelled cleanly.", screen="exit"),
)


def index_tree() -> dict[str, Node]:
    """Flatten the tree by key for lookup and tests."""
    out: dict[str, Node] = {}

    def walk(nodes: tuple[Node, ...]) -> None:
        for node in nodes:
            out[node.key] = node
            walk(node.children)

    walk(MAIN_MENU)
    return out


def walk_tree(nodes: tuple[Node, ...] = MAIN_MENU):
    for node in nodes:
        yield node
        yield from walk_tree(node.children)
