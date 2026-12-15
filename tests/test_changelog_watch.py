from initiatives.scout.miners.changelog_watch import KEYWORDS, feed_link, parse_feed

RSS = """<rss><channel><item><title>Deprecation of the legacy Widgets API</title><link>https://x/y</link>
<pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate><description>Apps must migrate by March 1, 2027.</description></item>
<item><title>New colors</title><link>https://x/z</link></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Revenue share update</title>
<link href="https://a/b"/><updated>2026-12-01</updated><summary>0% fee</summary></entry></feed>"""


def test_parses_rss_and_atom_with_dates_and_summaries():
    rss = parse_feed(RSS)
    assert rss[0]["date"].startswith("Mon, 14 Dec 2026") and "migrate" in rss[0]["summary"]
    atom = parse_feed(ATOM)
    assert atom[0]["link"] == "https://a/b" and atom[0]["date"] == "2026-12-01"


def test_keywords_flag_forced_changes_and_money_programs_only():
    assert KEYWORDS.search("Deprecation of the legacy Widgets API")
    assert KEYWORDS.search("Revenue share update")
    assert not KEYWORDS.search("New colors for buttons")


def test_feed_link_is_resolved_against_the_page():
    html = '<link rel="alternate" type="application/rss+xml" href="/changelog/feed.xml">'
    assert feed_link("https://shopify.dev/changelog", html) == "https://shopify.dev/changelog/feed.xml"
