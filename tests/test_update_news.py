import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import patch

import update_news as news

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)


def feed(*rows):
    root = ET.Element("rss")
    channel = ET.SubElement(root, "channel")
    for title, date, link in rows:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = title
        if date is not None:
            ET.SubElement(item, "pubDate").text = (
                format_datetime(date) if isinstance(date, datetime) else date
            )
        ET.SubElement(item, "link").text = link
    return root


class FilteringTests(unittest.TestCase):
    def test_rejects_2022_and_filters_before_limit_and_sorts(self):
        root = feed(
            ("TAMM at GITEX Global 2022", NOW.replace(year=2022), "old"),
            ("Old 2", NOW - timedelta(days=10), "old2"),
            ("Old 3", NOW - timedelta(days=20), "old3"),
            ("Recent A", NOW - timedelta(days=2), "a"),
            ("Recent B", NOW, "b"),
            ("Recent C", NOW - timedelta(days=1), "c"),
            ("Recent D", NOW - timedelta(days=3), "d"),
        )
        self.assertEqual([title for _, title in news.select_recent(root, NOW)],
                         ["Recent B", "Recent C", "Recent A"])

    def test_cutoff_and_future_boundaries(self):
        cutoff = NOW - news.MAX_AGE
        root = feed(
            ("At cutoff", cutoff, "a"),
            ("Too old", cutoff - timedelta(seconds=1), "b"),
            ("Future", NOW + timedelta(seconds=1), "c"),
            ("Now", NOW, "d"),
        )
        self.assertEqual([t for _, t in news.select_recent(root, NOW)],
                         ["Now", "At cutoff"])

    def test_invalid_missing_and_naive_dates(self):
        for value in [None, "", "not a date", "Mon, 07 Dec 2026 10:00:00"]:
            with self.subTest(value=value):
                self.assertEqual(news.select_recent(feed(("Title", value, "x")), NOW), [])

    def test_timezone_offsets(self):
        local = NOW.astimezone(timezone(timedelta(hours=4)))
        result = news.select_recent(feed(("Offset date", local, "x")), NOW)
        self.assertEqual(result, [(NOW, "Offset date")])

    def test_deduplicates_titles_and_tracking_urls_keeps_newest(self):
        root = feed(
            ("New policy! - Publisher A", NOW, "https://example.gov/a?utm_source=x"),
            ("NEW  POLICY - Publisher B", NOW - timedelta(hours=1), "other"),
            ("Alternate headline", NOW - timedelta(hours=2), "https://example.gov/a#top"),
            ("Different policy", NOW, "https://example.gov/b"),
        )
        self.assertEqual([t for _, t in news.select_recent(root, NOW)],
                         ["New policy! - Publisher A", "Different policy"])

    def test_distinct_article_query_ids_are_not_duplicates(self):
        root = feed(("One", NOW, "https://example.gov/article?id=1"),
                    ("Two", NOW, "https://example.gov/article?id=2"))
        self.assertEqual(len(news.select_recent(root, NOW)), 2)

    def test_blank_titles_and_missing_links(self):
        root = feed(("  ", NOW, ""), ("One", NOW, ""), ("Two", NOW, ""))
        self.assertEqual([t for _, t in news.select_recent(root, NOW)], ["One", "Two"])

    def test_empty_and_stale_feeds_do_not_reuse_old_headlines(self):
        for root in [feed(), feed(("GITEX 2022", NOW.replace(year=2022), "old"))]:
            result = news.build_updates(fetch=lambda _: root, clock=lambda: NOW)
            self.assertIn("No recent updates in the past 7 days", result["TAMM"])
            self.assertNotIn("GITEX", result["TAMM"])

    def test_keys_types_and_timestamps_remain_compatible(self):
        result = news.build_updates(
            fetch=lambda _: feed(("New announcement", NOW, "x")), clock=lambda: NOW)
        self.assertEqual(set(result), {"ICP", "MOHRE", "TAMM", "GDRFA", "FTA", "UAE", "updated"})
        self.assertTrue(all(isinstance(value, str) for value in result.values()))
        self.assertEqual(result["updated"], NOW.isoformat())
        self.assertIn("Published: 07 Dec 2026 16:00 GST (UTC+04:00)", result["TAMM"])
        self.assertIn("Last checked: 07 Dec 2026 16:00 GST (UTC+04:00)", result["TAMM"])

    def test_source_failure_is_explicit_and_other_sections_continue(self):
        def fetch(query):
            if query == news.sources["TAMM"]:
                raise OSError("Network unavailable")
            return feed(("Recent news", NOW, "x"))
        with self.assertLogs(level="ERROR"):
            result = news.build_updates(fetch=fetch, clock=lambda: NOW)
        self.assertIn("Feed unavailable\nLast attempted:", result["TAMM"])
        self.assertNotIn("Last checked:", result["TAMM"])
        self.assertIn("Recent news", result["ICP"])

    def test_malformed_xml_or_wrong_feed_is_rejected(self):
        from io import BytesIO
        for payload in [b"<broken", b"<html/>"]:
            with self.subTest(payload=payload), patch.object(
                news.urllib.request, "urlopen", return_value=BytesIO(payload)
            ):
                with self.assertRaises((ET.ParseError, ValueError)):
                    news.fetch_feed(news.sources["TAMM"])

    def test_query_hint_applies_to_entire_or_query(self):
        from io import BytesIO
        with patch.object(news.urllib.request, "urlopen", return_value=BytesIO(b"<rss><channel/></rss>")) as opened:
            news.fetch_feed(news.sources["UAE"])
        query = news.urllib.parse.parse_qs(news.urllib.parse.urlsplit(opened.call_args.args[0].full_url).query)
        self.assertEqual(query["q"], ["(site:u.ae OR site:wam.ae) when:7d"])


if __name__ == "__main__":
    unittest.main()
