#!/usr/bin/env python3
"""Validate facts.json schema, uniqueness, and Wikipedia source URLs."""
import datetime
import json
import sys

VALID_CATEGORIES = {
    "space", "biology", "science", "history",
    "culture", "tech", "food", "geography"
}

def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "facts.json"
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert isinstance(data, list) and len(data) > 0, "facts.json must be a non-empty JSON array"
    seen_ids = set()
    seen_added = False
    for i, item in enumerate(data):
        for key in ("id", "category", "title", "body", "highlights", "sourceTitle", "sourceUrl"):
            assert key in item and item[key], f"Item #{i} missing required field: {key}"
        assert item["id"] not in seen_ids, f"Duplicate fact id: {item['id']}"
        seen_ids.add(item["id"])
        assert item["category"] in VALID_CATEGORIES, f"Invalid category in {item['id']}: {item['category']}"
        assert item["sourceUrl"].startswith("https://"), f"Non-HTTPS sourceUrl in {item['id']}"
        assert isinstance(item["highlights"], list) and len(item["highlights"]) >= 1, f"Empty highlights in {item['id']}"
        if "addedOn" in item:
            try:
                datetime.date.fromisoformat(item["addedOn"])
            except (TypeError, ValueError):
                raise AssertionError(f"addedOn must be YYYY-MM-DD in {item['id']}: {item['addedOn']!r}")
            seen_added = True
        else:
            # 排程依賴既有題目的順序：沒有 addedOn 的基礎題目不能出現在新題之後
            assert not seen_added, f"{item['id']} has no addedOn but comes after newer facts; append new facts at the end with addedOn"
    print(f"OK: {len(data)} facts validated cleanly.")

if __name__ == "__main__":
    main()
