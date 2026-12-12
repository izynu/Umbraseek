# Additional resources

Annotated pointers for building or evaluating a tool of this kind. Grouped by
purpose. Every link was checked to exist at the 1.0.0 snapshot unless marked
otherwise.

## Tor specifications and documentation

- https://spec.torproject.org/rend-spec-v3 : the onion service protocol,
  including the v3 address format and checksum that `verification/onion.py`
  implements.
- https://support.torproject.org/ : operator and user guidance, including how
  the SOCKS proxy resolves names.
- https://community.torproject.org/onion-services/ : publishing and operating
  onion services.

## Onion indexes and directories

- https://ahmia.fi/ : the search engine whose onion surface Umbraseek queries.
  Its terms and robots rules are required reading before automating against it.
- https://ahmia.fi/documentation/ : what Ahmia indexes and what it filters.
- https://ahmia.fi/blacklist/ : the abuse filter list Ahmia publishes.

## Reference tools

- https://github.com/megadose/OnionSearch : a parallel scraper over a static
  engine list.
- https://github.com/josh0xA/darkdump : an actively maintained search CLI with a
  Flask UI.
- https://github.com/s-rah/onionscan : a service scanner with a useful metadata
  model.
- https://github.com/k4m4/onioff : a small alive/dead URL inspector.
- https://github.com/ail-project/ail-framework : a large analysis framework with
  a modular collector architecture.
- https://github.com/milesrichardson/docker-onion-nmap : a Tor proxying recipe,
  studied for architecture only.

## Libraries

- https://www.textualize.io/ : the terminal application framework used for the
  picker. Its headless test mode is why the whole navigation tree is testable.
- https://www.python-httpx.org/ : async HTTP with SOCKS support. Proxy-side name
  resolution is the reason onion names never reach the local resolver.
- https://www.crummy.com/software/BeautifulSoup/bs4/doc/ : HTML parsing used for
  every provider and for metadata extraction.
- https://lxml.de/ : the parser backend.
- https://www.sqlite.org/lang_vacuum.html and
  https://www.sqlite.org/backup.html : the online backup API used by the
  backup command and the updater.

## Security and ethics

- https://www.torproject.org/ : the project itself, including guidance on what
  onion services are and are not.
- https://www.eff.org/issues/privacy : background on the privacy questions a
  local research tool raises.
- https://www.no-color.org/ : the NO_COLOR convention implemented in the
  terminal theme.

## Formats and standards

- https://tools.ietf.org/html/rfc4648 : base32 encoding, used in the address
  decoder.
- https://html.spec.whatwg.org/ : what the parser is being asked to interpret.
- https://datatracker.ietf.org/doc/html/rfc9309 : robots.txt, honoured by the
  crawler by default.

## Notes on what is not listed

Datasets of onion addresses and "dark web link" wordlists circulate widely.
None are referenced here: their provenance is usually unknown, they age quickly,
and including one in a tool implies an endorsement of its contents that this
project cannot make.
