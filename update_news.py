import json
import logging
import re
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

MAX_AGE = timedelta(days=7)
UAE_TIME = timezone(timedelta(hours=4))
sources = {
    "ICP": "site:icp.gov.ae",
    "MOHRE": "site:mohre.gov.ae",
    "TAMM": "site:dge.gov.ae TAMM",
    "GDRFA": "site:gdrfad.gov.ae",
    "FTA": "site:tax.gov.ae",
    "UAE": "site:u.ae OR site:wam.ae",
}


def publication_date(item):
    """Reject undated, malformed and timezone-less RSS dates."""
    try:
        value = parsedate_to_datetime(item.findtext("pubDate", ""))
        if value.tzinfo is not None and value.utcoffset() is not None:
            return value.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def title_key(title):
    # Google appends a publisher after ' - '; ignore it for duplicate identity.
    title = unicodedata.normalize("NFKC", title.rsplit(" - ", 1)[0]).casefold()
    return " ".join(re.findall(r"\w+", title))


def link_key(link):
    """Ignore common tracking parameters without discarding article IDs."""
    parts = urllib.parse.urlsplit(link)
    query = sorted(
        (key, value) for key, value in urllib.parse.parse_qsl(parts.query)
        if not key.lower().startswith("utm_")
        and key.lower() not in {"gclid", "fbclid", "oc"}
    )
    return urllib.parse.urlunsplit((
        parts.scheme.lower(), parts.netloc.lower(), parts.path,
        urllib.parse.urlencode(query), "",
    ))


def select_recent(root, now, limit=3):
    """Filter all entries before sorting, deduplicating and taking the limit."""
    candidates = []
    for item in root.findall("./channel/item"):
        published = publication_date(item)
        title = " ".join(item.findtext("title", "").split())
        if not title_key(title) or published is None:
            continue
        if not now - MAX_AGE <= published <= now:
            continue
        try:
            link = link_key(item.findtext("link", "").strip())
        except ValueError:
            link = ""
        candidates.append((published, title, link))

    seen_titles, seen_links, selected = set(), set(), []
    for published, title, link in sorted(candidates, key=lambda row: row[0], reverse=True):
        key = title_key(title)
        if key in seen_titles or (link and link in seen_links):
            continue
        seen_titles.add(key)
        if link:
            seen_links.add(link)
        selected.append((published, title))
        if len(selected) == limit:
            break
    return selected


def fetch_feed(query):
    # Parentheses keep the time restriction on both sides of an OR query.
    query = f"({query}) when:7d"
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": query, "hl": "en-AE", "gl": "AE", "ceid": "AE:en",
    })
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        root = ET.fromstring(response.read())
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Expected an RSS channel")
    return root


def display_time(value):
    return value.astimezone(UAE_TIME).strftime("%d %b %Y %H:%M") + " GST (UTC+04:00)"


def build_updates(fetch=fetch_feed, clock=lambda: datetime.now(timezone.utc)):
    data = {}
    for name, query in sources.items():
        try:
            root = fetch(query)
            checked = clock()
            headlines = select_recent(root, checked)
            body = "\n\n".join(
                f"• {title}\nPublished: {display_time(published)}"
                for published, title in headlines
            ) or "No recent updates in the past 7 days"
            data[name] = body + f"\n\nLast checked: {display_time(checked)}"
        except Exception:
            logging.exception("Feed unavailable: %s", name)
            data[name] = f"Feed unavailable\nLast attempted: {display_time(clock())}"
    # Generation time is distinct from the publication dates and source checks.
    data["updated"] = clock().astimezone(timezone.utc).isoformat()
    return data


def main():
    data = build_updates()
    output = Path("updates.json")
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(output)
    # Publish individual department JSON feeds alongside the combined feed.
    feed_dir = Path("feeds")
    feed_dir.mkdir(exist_ok=True)
    for name in sources:
        department = feed_dir / f"{name.lower()}.json"
        temp = department.with_suffix(".json.tmp")
        temp.write_text(json.dumps({name: data[name]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(department)
    print("7S PRO updates generated")


if __name__ == "__main__":
    main()
