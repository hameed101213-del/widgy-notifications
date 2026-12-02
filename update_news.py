
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

sources = {
    "ICP": "site:icp.gov.ae",
    "MOHRE": "site:mohre.gov.ae",
    "TAMM": "site:dge.gov.ae TAMM",
    "GDRFA": "site:gdrfad.gov.ae",
    "FTA": "site:tax.gov.ae",
    "UAE": "site:u.ae OR site:wam.ae"
}

data = {}

for name, query in sources.items():
    try:
        url = (
            "https://news.google.com/rss/search?q="
            + urllib.parse.quote(query)
            + "&hl=en-AE&gl=AE&ceid=AE:en"
        )

        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with urllib.request.urlopen(req, timeout=30) as response:
            root = ET.fromstring(response.read())

        headlines = [
            item.findtext("title", "")
            for item in root.findall("./channel/item")[:3]
        ]

        data[name] = "\n\n".join(
            "• " + title for title in headlines
        ) or "No updates found"

    except Exception:
        data[name] = "Feed unavailable"

data["updated"] = datetime.now(
    timezone.utc
).isoformat()

with open("updates.json", "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

print("7S PRO updates generated")
