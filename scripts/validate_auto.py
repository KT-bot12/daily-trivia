#!/usr/bin/env python3
"""Validate facts-auto.json (auto-collected Wikipedia DYK items)."""
import datetime
import json
import sys

VALID_CATEGORIES = {"space", "biology", "science", "history", "culture", "tech", "food", "geography", "other"}
REQUIRED = ("id", "question", "article", "sourceTitle", "sourceUrl", "addedOn", "category")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "facts-auto.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    assert isinstance(data, list), "facts-auto.json must be a JSON array"
    seen_ids, seen_articles = set(), set()
    for i, item in enumerate(data):
        for key in REQUIRED:
            assert isinstance(item.get(key), str) and item[key], f"Item #{i} missing field: {key}"
        assert isinstance(item.get("summary", ""), str), f"summary must be text in {item['id']}"
        assert item["id"] not in seen_ids, f"Duplicate id: {item['id']}"
        seen_ids.add(item["id"])
        art = item["article"].strip().lower()
        assert art not in seen_articles, f"Duplicate article: {item['article']}"
        seen_articles.add(art)
        assert item["category"] in VALID_CATEGORIES, f"Invalid category in {item['id']}"
        assert item["sourceUrl"].startswith("https://zh.wikipedia.org/"), f"Unexpected sourceUrl in {item['id']}"
        datetime.date.fromisoformat(item["addedOn"])
    print(f"OK: {len(data)} auto items validated cleanly.")


if __name__ == "__main__":
    main()
