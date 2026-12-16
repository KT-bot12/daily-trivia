"""collect_wiki_dyk.py 的單元測試：python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import collect_wiki_dyk as c  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "dyk_mainpage.html")


def fake_summary(title):
    if title == "某古廟":
        raise c.FetchError("404")
    return {"title": title, "extract": f"{title}是一個用來測試的條目。" * 40}


class ParseTests(unittest.TestCase):
    def setUp(self):
        with open(FIXTURE, encoding="utf-8") as f:
            self.html = f.read()

    def test_finds_only_dyk_items(self):
        items = c.parse_dyk_items(self.html)
        self.assertEqual([i["article"] for i in items], ["燈塔水母", "某古廟", "測試行星", "金星"])

    def test_question_is_cleaned(self):
        q = c.parse_dyk_items(self.html)[0]["question"]
        self.assertTrue(q.startswith("……燈塔水母"))
        self.assertNotIn("（圖）", q)
        self.assertTrue(q.endswith("？"))

    def test_bold_link_wins_over_plain_link(self):
        self.assertEqual(c.parse_dyk_items(self.html)[1]["article"], "某古廟")

    def test_missing_heading_gives_nothing(self):
        self.assertEqual(c.parse_dyk_items("<ul><li>……<b><a href='/wiki/A' title='A'>A</a></b>？</li></ul>"), [])
        self.assertEqual(len(c.parse_dyk_items("<ul><li>……<b><a href='/wiki/A' title='A'>A</a></b>其實是一種很特別的東西？</li></ul>", require_heading=False)), 1)


class BuildTests(unittest.TestCase):
    def test_build_skips_known_curated_and_failed(self):
        cands = c.parse_dyk_items(open(FIXTURE, encoding="utf-8").read())
        curated = c.curated_articles([{"sourceUrl": "https://zh.wikipedia.org/zh-tw/%E9%87%91%E6%98%9F"}])
        existing = [{"id": "w2026121501", "article": "燈塔水母"}]
        today = datetime.date(2026, 12, 16)
        new = c.build_new_items(cands, existing, curated, today, summarize=fake_summary)
        self.assertEqual([n["article"] for n in new], ["測試行星"])
        item = new[0]
        self.assertEqual(item["id"], "w2026121601")
        self.assertEqual(item["addedOn"], "2026-12-16")
        self.assertEqual(item["category"], "space")
        self.assertLessEqual(len(item["summary"]), c.SUMMARY_MAX_CHARS + 2)
        self.assertTrue(item["sourceUrl"].startswith("https://zh.wikipedia.org/zh-tw/"))

    def test_feed_is_valid_xml(self):
        import xml.etree.ElementTree as ET
        items = [{"id": "w1", "question": "……A & B？", "summary": "<x>", "sourceUrl": "https://zh.wikipedia.org/zh-tw/A", "addedOn": "2026-12-16"}]
        root = ET.fromstring(c.build_feed(items, datetime.datetime(2026, 12, 16, tzinfo=c.TAIPEI)).encode("utf-8"))
        self.assertEqual(root.find("channel/item/title").text, "……A & B？")

    def test_guess_category(self):
        self.assertEqual(c.guess_category("這種昆蟲的學名"), "biology")
        self.assertEqual(c.guess_category("完全無關"), "other")


if __name__ == "__main__":
    unittest.main()
