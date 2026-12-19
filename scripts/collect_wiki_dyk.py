#!/usr/bin/env python3
"""每日自動收集維基百科「你知道嗎？」新知，寫進 facts-auto.json 並產生 feed.xml。

只用 Python 標準函式庫，由 GitHub Actions 每天執行（見 .github/workflows/collect.yml）。

流程：
1. 讀取中文維基百科首頁（繁體 zh-tw 字形轉換），找出「你知道嗎？」區塊的每一條。
2. 每條取出粗體連結的條目，排除已收錄或與精選題庫重複的條目。
3. 向維基百科 REST API 取得條目摘要（繁體），組成一則新知。
4. 以 addedOn（台灣日期）附加到 facts-auto.json，並重新產生 RSS 訂閱檔 feed.xml。

本機測試可用 --html-file 指定一份首頁 HTML，並加 --offline 略過摘要下載。
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

API = "https://zh.wikipedia.org/w/api.php"
REST_SUMMARY = "https://zh.wikipedia.org/api/rest_v1/page/summary/"
ARTICLE_BASE = "https://zh.wikipedia.org/zh-tw/"
USER_AGENT = "DailyTriviaBot/3.0 (GitHub Actions; daily-trivia static site; respects Wikimedia API etiquette)"
MAIN_PAGES = ["Wikipedia:首页", "Template:Dyk"]
DYK_HEADING = re.compile(r"你知道[嗎吗]")
NAMESPACE_PREFIX = re.compile(
    r"^(?:File|Image|Wikipedia|WP|Help|Template|Category|Portal|Special|Talk|User|"
    r"檔案|文件|图像|圖像|維基百科|维基百科|幫助|帮助|模板|分類|分类|主題|主题|特殊|使用者|用户|討論|讨论)[:：]",
    re.IGNORECASE,
)
TAIPEI = datetime.timezone(datetime.timedelta(hours=8))
MAX_NEW_PER_RUN = 12
SUMMARY_MAX_CHARS = 420
FEED_ITEMS = 40
SITE_URL = "https://kt-bot12.github.io/daily-trivia/"

# 粗略的關鍵字分類，對應網站的 8 大領域；判斷不出來就歸為 other
CATEGORY_KEYWORDS = [
    ("space", ["行星", "恆星", "衛星", "星系", "天文", "太空", "宇宙", "彗星", "小行星", "望遠鏡", "火箭", "太空人"]),
    ("biology", ["物種", "動物", "植物", "昆蟲", "鳥類", "魚類", "哺乳", "細菌", "真菌", "病毒", "爬行", "兩棲", "學名", "生物", "屬", "科的"]),
    ("food", ["料理", "食物", "菜餚", "飲料", "小吃", "甜點", "茶", "酒", "烹飪", "食材", "餐廳"]),
    ("tech", ["電腦", "軟體", "程式", "網際網路", "網路", "電子", "遊戲", "手機", "演算法", "晶片", "機器人", "人工智慧"]),
    ("science", ["物理", "化學", "數學", "元素", "化合物", "定理", "分子", "原子", "實驗", "氣象", "地質"]),
    ("history", ["王朝", "戰爭", "皇帝", "戰役", "古代", "世紀", "歷史", "帝國", "條約", "革命", "考古"]),
    ("geography", ["城市", "河流", "山脈", "島嶼", "湖泊", "國家", "省", "縣", "鄉", "鎮", "村", "車站", "機場", "海峽", "火山"]),
    ("culture", ["電影", "音樂", "小說", "歌曲", "專輯", "藝術", "畫家", "演員", "歌手", "作家", "宗教", "寺", "廟", "教堂", "運動", "足球", "籃球", "棒球"]),
]


class FetchError(Exception):
    pass


def http_get_json(url, headers=None, retries=3):
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.loads(res.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            last = err
            if isinstance(err, urllib.error.HTTPError) and err.code == 404:
                break
            time.sleep(2 * (attempt + 1))
    raise FetchError(f"GET {url} failed: {last}")


def fetch_page_html(page):
    params = {
        "action": "parse",
        "page": page,
        "prop": "text",
        "variant": "zh-tw",
        "format": "json",
        "formatversion": "2",
        "disablelimitreport": "1",
        "disableeditsection": "1",
    }
    data = http_get_json(API + "?" + urllib.parse.urlencode(params), headers={"Accept-Language": "zh-tw"})
    text = data.get("parse", {}).get("text")
    if not text:
        raise FetchError(f"no HTML for page {page}: {str(data)[:200]}")
    return text


class DykParser(HTMLParser):
    """找出「你知道嗎？」標題之後的第一個清單，收集每個 <li> 的文字與粗體連結。

    若整頁沒有那個標題（例如直接讀 Template:Dyk），就收集第一個清單。
    """

    def __init__(self, require_heading=True):
        super().__init__(convert_charrefs=True)
        self.require_heading = require_heading
        self.heading_seen = not require_heading
        self.text_since_heading_check = ""
        self.list_depth = 0
        self.done = False
        self.items = []
        self._li = None
        self._li_depth = 0
        self._bold = 0

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        attrs = dict(attrs)
        if not self.heading_seen:
            return
        if tag in ("ul", "ol"):
            self.list_depth += 1
            return
        if self.list_depth == 0:
            return
        if tag == "li" and self._li is None:
            self._li = {"text": "", "bold_links": [], "links": []}
            self._li_depth = self.list_depth
        elif self._li is not None:
            if tag == "b" or tag == "strong":
                self._bold += 1
            elif tag == "a":
                href = attrs.get("href") or ""
                title = attrs.get("title") or ""
                if href.startswith("/wiki/") and title and not NAMESPACE_PREFIX.match(title):
                    link = {"href": href, "title": title}
                    self._li["links"].append(link)
                    if self._bold > 0:
                        self._li["bold_links"].append(link)

    def handle_endtag(self, tag):
        if self.done or not self.heading_seen:
            return
        if self._li is not None:
            if tag in ("b", "strong") and self._bold > 0:
                self._bold -= 1
            elif tag == "li" and self.list_depth == self._li_depth:
                self.items.append(self._li)
                self._li = None
                self._bold = 0
        if tag in ("ul", "ol") and self.list_depth > 0:
            self.list_depth -= 1
            if self.list_depth == 0 and self.items:
                self.done = True

    def handle_data(self, data):
        if self.done:
            return
        if not self.heading_seen:
            self.text_since_heading_check = (self.text_since_heading_check + data)[-40:]
            if DYK_HEADING.search(self.text_since_heading_check):
                self.heading_seen = True
            return
        if self._li is not None:
            self._li["text"] += data


def clean_question(text):
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[（(](?:圖|图|圖片|图片|如圖|如图)[)）]", "", text)
    text = text.lstrip("…").strip()
    text = re.sub(r"^\.\.\.\s*", "", text)
    if text and not text.startswith("你知道"):
        text = "……" + text
    return text


def parse_dyk_items(page_html, require_heading=True):
    parser = DykParser(require_heading=require_heading)
    parser.feed(page_html)
    parser.close()
    results = []
    for item in parser.items:
        links = item["bold_links"] or item["links"]
        question = clean_question(item["text"])
        if not links or len(question) < 8 or not re.search(r"[？?]\s*$", question):
            continue
        title = links[0]["title"]
        results.append({"question": question, "article": title})
    return results


def get_dyk_candidates(fetch_html=fetch_page_html):
    errors = []
    for page in MAIN_PAGES:
        try:
            page_html = fetch_html(page)
        except FetchError as err:
            errors.append(str(err))
            continue
        items = parse_dyk_items(page_html, require_heading=(page == MAIN_PAGES[0]))
        if items:
            return items, page
        errors.append(f"no DYK items found in {page}")
    raise FetchError("; ".join(errors))


def fetch_summary(title):
    url = REST_SUMMARY + urllib.parse.quote(title.replace(" ", "_"), safe="")
    data = http_get_json(url, headers={"Accept-Language": "zh-tw"})
    if data.get("type") == "disambiguation":
        raise FetchError(f"{title} is a disambiguation page")
    canonical = data.get("title") or title
    # title 是條目原本的標題（常是簡體）；displaytitle 才是轉成繁體後的顯示標題
    display = strip_tags(data.get("displaytitle") or "") or canonical
    return {
        "title": display,
        "wikiTitle": canonical,
        "extract": (data.get("extract") or "").strip(),
    }


def strip_tags(text):
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def trim_summary(text, limit=SUMMARY_MAX_CHARS):
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind("。"), cut.rfind("！"), cut.rfind("？"))
    if end >= limit // 2:
        return cut[: end + 1]
    return cut.rstrip() + "……"


def guess_category(*texts):
    blob = " ".join(t for t in texts if t)
    best, best_score = "other", 0
    for cat, words in CATEGORY_KEYWORDS:
        score = sum(blob.count(w) for w in words)
        if score > best_score:
            best, best_score = cat, score
    return best


def article_url(title):
    return ARTICLE_BASE + urllib.parse.quote(title.replace(" ", "_"), safe="")


def normalize_key(title):
    return urllib.parse.unquote(title).replace("_", " ").strip().lower()


def curated_articles(facts):
    keys = set()
    for f in facts:
        url = f.get("sourceUrl", "")
        if "/wiki/" in url or "/zh-tw/" in url:
            keys.add(normalize_key(url.rstrip("/").rsplit("/", 1)[-1]))
    return keys


def build_new_items(candidates, existing, curated, today, summarize=fetch_summary, offline=False):
    known = {normalize_key(x["article"]) for x in existing} | curated
    known |= {normalize_key(x["wikiTitle"]) for x in existing if x.get("wikiTitle")}
    seq_prefix = "w" + today.strftime("%Y%m%d")
    used_ids = {x["id"] for x in existing}
    new_items = []
    for cand in candidates:
        if len(new_items) >= MAX_NEW_PER_RUN:
            break
        key = normalize_key(cand["article"])
        if key in known:
            continue
        summary = {"title": cand["article"], "wikiTitle": cand["article"], "extract": ""}
        if not offline:
            try:
                summary = summarize(cand["article"])
            except FetchError as err:
                print(f"skip {cand['article']}: {err}", file=sys.stderr)
                continue
            time.sleep(0.5)
        article = summary["title"]
        wiki_title = summary.get("wikiTitle") or cand["article"]
        if normalize_key(article) in known or normalize_key(wiki_title) in known:
            continue
        n = 1
        while f"{seq_prefix}{n:02d}" in used_ids:
            n += 1
        item_id = f"{seq_prefix}{n:02d}"
        used_ids.add(item_id)
        known.add(key)
        known.add(normalize_key(article))
        known.add(normalize_key(wiki_title))
        new_items.append({
            "id": item_id,
            "question": cand["question"],
            "article": article,
            "wikiTitle": wiki_title,
            "summary": trim_summary(summary["extract"]),
            "category": guess_category(cand["question"], summary["extract"]),
            "sourceTitle": f"維基百科：{article}",
            "sourceUrl": article_url(wiki_title),
            "addedOn": today.isoformat(),
        })
    return new_items


def rfc822(date_str):
    d = datetime.datetime.fromisoformat(date_str).replace(hour=8, tzinfo=TAIPEI)
    return d.strftime("%a, %d %b %Y %H:%M:%S %z")


def build_feed(items, now):
    latest = sorted(items, key=lambda x: (x["addedOn"], x["id"]), reverse=True)[:FEED_ITEMS]
    esc = html.escape
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0">',
        "<channel>",
        "<title>每日冷知識・維基新知庫</title>",
        f"<link>{SITE_URL}</link>",
        "<description>每天自動從維基百科「你知道嗎？」收錄的新知，附條目連結。</description>",
        "<language>zh-TW</language>",
        f"<lastBuildDate>{now.strftime('%a, %d %b %Y %H:%M:%S %z')}</lastBuildDate>",
    ]
    for it in latest:
        desc = it["summary"] or it["question"]
        parts += [
            "<item>",
            f"<title>{esc(it['question'])}</title>",
            f"<link>{esc(it['sourceUrl'])}</link>",
            f"<guid isPermaLink=\"false\">daily-trivia-{esc(it['id'])}</guid>",
            f"<pubDate>{rfc822(it['addedOn'])}</pubDate>",
            f"<description>{esc(desc)}</description>",
            "</item>",
        ]
    parts += ["</channel>", "</rss>", ""]
    return "\n".join(parts)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="facts-auto.json")
    ap.add_argument("--facts", default="facts.json")
    ap.add_argument("--feed", default="feed.xml")
    ap.add_argument("--html-file", help="用本機的首頁 HTML 取代線上讀取（測試用）")
    ap.add_argument("--offline", action="store_true", help="不下載條目摘要（測試用）")
    ap.add_argument("--dry-run", action="store_true", help="只印出結果，不寫檔")
    ap.add_argument("--date", help="指定收錄日期 YYYY-MM-DD（預設為台灣今天）")
    args = ap.parse_args(argv)

    now = datetime.datetime.now(TAIPEI)
    today = datetime.date.fromisoformat(args.date) if args.date else now.date()

    existing = load_json(args.out, [])
    curated = curated_articles(load_json(args.facts, []))

    if args.html_file:
        with open(args.html_file, encoding="utf-8") as f:
            candidates = parse_dyk_items(f.read())
        source = args.html_file
    else:
        candidates, source = get_dyk_candidates()
    print(f"found {len(candidates)} DYK entries in {source}")

    new_items = build_new_items(candidates, existing, curated, today, offline=args.offline)
    print(f"adding {len(new_items)} new items")
    for it in new_items:
        print(f"  + {it['id']} [{it['category']}] {it['article']}")
        print(f"      問：{it['question']}")
        print(f"      摘要：{it['summary'][:80]}")

    merged = existing + new_items
    if args.dry_run:
        return 0
    if new_items or (args.feed and not os.path.exists(args.feed)):
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
            f.write("\n")
        if args.feed:
            with open(args.feed, "w", encoding="utf-8") as f:
                f.write(build_feed(merged, now))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FetchError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(2)
