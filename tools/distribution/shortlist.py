"""Prepare a CSV of free distribution leads from awesome-submitlist's destinations.json.

Run python3 shortlist.py destinations.json --keyword "desktop apps" > leads.csv
Repeat --keyword to match any audience phrase. No network calls or submissions.
"""
import argparse
import csv
import json
import sys
from urllib.parse import urlsplit


def csv_text(value):
    text = str(value or "").strip()
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=argparse.FileType("r", encoding="utf-8"))
    parser.add_argument("--keyword", action="append", required=True)
    args = parser.parse_args()
    keywords = [word.strip().casefold() for word in args.keyword]
    if not all(keywords):
        parser.error("Each keyword must contain an audience or product phrase")
    catalog = json.load(args.catalog)
    rows = catalog.get("destinations")
    if not isinstance(rows, list):
        parser.error("Expected a catalog with a destinations array")
    writer = csv.writer(sys.stdout)
    writer.writerow(["Channel", "Submission URL", "Audience", "Eligibility", "Pricing note",
                     "Catalog date", "Status"])
    seen = set()
    for row in rows:
        if row.get("pricing") != "free":
            continue
        audience = row.get("audience") or ""
        eligibility = row.get("eligibility") or ""
        if not any(word in (audience + " " + eligibility).casefold() for word in keywords):
            continue
        url = row.get("submission_url") or ""
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or url in seen:
            continue
        seen.add(url)
        writer.writerow(map(csv_text, [row.get("name"), url, audience, eligibility,
                                      row.get("pricing_note"), catalog.get("synced_on"),
                                      "Verify publisher terms and audience before submission"]))


if __name__ == "__main__":
    main()
