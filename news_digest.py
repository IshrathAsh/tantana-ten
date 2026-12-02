#!/usr/bin/env python3
"""Builds site/data.json: top 10 stories per category. Stdlib only.

Run once a day:  python3 news_digest.py
Summaries use Claude if ANTHROPIC_API_KEY is set, else the feed's own blurb.
Optional X/Twitter (paid token) goes into "World" if X_BEARER_TOKEN is set.
"""
import html, json, os, re, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "news-digest/1.0"}
YT = "https://www.youtube.com/feeds/videos.xml?channel_id="

# ---- configure categories and sources here ----------------------------------
CATEGORIES = {
    "World": {
        "BBC": "https://feeds.bbci.co.uk/news/world/rss.xml",
        "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
        "NPR": "https://feeds.npr.org/1004/rss.xml",
        "Guardian": "https://www.theguardian.com/world/rss",
        "YouTube BBC": YT + "UC16niRr50-MSBwiO3YDb3RA",
        "YouTube Al Jazeera": YT + "UCNye-wNBqNL5ZzHSJj3l8Bg",
        "YouTube DW": YT + "UCknLrEdhRCp1aegoMqRaCZg",
    },
    "AI": {
        "OpenAI": "https://openai.com/news/rss.xml",
        "Anthropic": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml",  # community-made: Anthropic has no official feed
        "Google DeepMind": "https://deepmind.google/blog/rss.xml",
        "Google AI": "https://blog.google/technology/ai/rss/",
        "Microsoft": "https://www.microsoft.com/en-us/ai/blog/feed/",
        "Meta": "https://engineering.fb.com/category/ml-applications/feed/",
        "NVIDIA": "https://blogs.nvidia.com/feed/",
        "Mistral": "https://mistral.ai/rss.xml",
        "Hugging Face": "https://huggingface.co/blog/feed.xml",
        "AWS": "https://aws.amazon.com/blogs/machine-learning/feed/",
        "MIT Tech Review": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
        "The Verge": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        "TechCrunch": "https://techcrunch.com/category/artificial-intelligence/feed/",
    },
    "Tech": {
        "BBC": "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "NPR": "https://feeds.npr.org/1019/rss.xml",
        "Guardian": "https://www.theguardian.com/technology/rss",
        "Hacker News": "https://hnrss.org/frontpage",
        "Ars Technica": "https://feeds.arstechnica.com/arstechnica/index",
    },
    "Business": {
        "BBC": "https://feeds.bbci.co.uk/news/business/rss.xml",
        "NPR": "https://feeds.npr.org/1006/rss.xml",
        "Guardian": "https://www.theguardian.com/business/rss",
        "CNBC": "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    },
    "Science": {
        "BBC": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "NPR": "https://feeds.npr.org/1007/rss.xml",
        "Guardian": "https://www.theguardian.com/science/rss",
        "NASA": "https://www.nasa.gov/feed/",
    },
    "Health": {
        "BBC": "https://feeds.bbci.co.uk/news/health/rss.xml",
        "NPR": "https://feeds.npr.org/1128/rss.xml",
        "Guardian": "https://www.theguardian.com/society/health/rss",
    },
    "Sports": {
        "BBC": "https://feeds.bbci.co.uk/sport/rss.xml",
        "Guardian": "https://www.theguardian.com/sport/rss",
        "ESPN": "https://www.espn.com/espn/rss/news",
    },
    "Entertainment": {
        "BBC": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
        "Guardian": "https://www.theguardian.com/culture/rss",
        "NPR": "https://feeds.npr.org/1008/rss.xml",
    },
}
LABS = {"OpenAI", "Anthropic", "Google DeepMind", "Google AI", "Microsoft", "Meta", "Mistral", "NVIDIA"}  # AI labs' own posts get a boost
X_ACCOUNTS = ["BBCBreaking", "Reuters", "AP", "AJEnglish"]  # needs X_BEARER_TOKEN
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "data.json")
# -----------------------------------------------------------------------------


def get(url, headers=None, data=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})}, data=data)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def parse_date(s):
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return datetime.now(timezone.utc)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parse_feed(source, xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for e in root.iter():
        if e.tag.split("}")[-1] not in ("item", "entry"):
            continue
        f = {c.tag.split("}")[-1]: c for c in e}
        pick = lambda *ks: next((f[k] for k in ks if k in f), None)
        link = ""
        if "link" in f:
            link = f["link"].get("href") or f["link"].text or ""
        title = clean(f["title"].text) if "title" in f else ""
        d_el = pick("description", "summary", "content")
        desc = clean(d_el.text) if d_el is not None else ""
        date = pick("pubDate", "published", "updated")
        if title:
            out.append(dict(source=source, title=title, link=link, blurb=desc,
                            date=parse_date(date.text) if date is not None else datetime.now(timezone.utc)))
    return sorted(out, key=lambda i: i["date"], reverse=True)[:25]   # newest first, whatever order the feed uses


def fetch_one(args):
    name, url = args
    for attempt in (1, 2):
        try:
            return parse_feed(name, get(url))
        except Exception as ex:
            if attempt == 2:
                print(f"[skip] {name}: {ex}", file=sys.stderr)
    return []


def fetch_x():
    tok = os.environ.get("X_BEARER_TOKEN")
    if not tok:
        return []
    q = "(" + " OR ".join(f"from:{a}" for a in X_ACCOUNTS) + ") -is:retweet -is:reply"
    url = ("https://api.x.com/2/tweets/search/recent?max_results=50&tweet.fields=created_at&query="
           + urllib.parse.quote(q))
    try:
        data = json.loads(get(url, {"Authorization": f"Bearer {tok}"}))
        return [dict(source="X", title=clean(t["text"])[:200], blurb=clean(t["text"]),
                     link=f"https://x.com/i/web/status/{t['id']}", date=parse_date(t["created_at"]))
                for t in data.get("data", [])]
    except Exception as ex:
        print(f"[skip] X: {ex}", file=sys.stderr)
        return []


# Instagram: its API only exposes accounts you own, so it is not included.

JUNK = re.compile(r"\b(videos?|podcasts?|watch|live|quiz|photos?|newsletter|explained|what is|who is|who are|why is)\b", re.I)
STOP = set("the a an of to in on for and or at by with from as is are was be after over new says say".split())


def tokens(t):
    return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 2}


def cluster(items, boost=()):
    """Group items about the same story; score = #distinct sources + freshness."""
    groups = []
    for it in items:
        tk = tokens(it["title"])
        for g in groups:
            if len(tk & g["tk"]) / max(1, len(tk | g["tk"])) >= 0.3:
                g["items"].append(it); g["tk"] |= tk
                break
        else:
            groups.append(dict(items=[it], tk=set(tk)))
    now = datetime.now(timezone.utc)
    for g in groups:
        srcs = {i["source"] for i in g["items"]}
        age_h = max(0, (now - max(i["date"] for i in g["items"])).total_seconds() / 3600)
        g["sources"] = sorted(srcs)
        g["age_h"] = round(age_h, 1)
        g["score"] = len(srcs) * 10 + max(0, 96 - age_h) / 8
        # prefer an article over a video/tweet as the lead
        g["lead"] = max(g["items"], key=lambda i: (not i["source"].startswith(("YouTube", "X")), len(i["blurb"])))
        if g["lead"]["source"] in boost:
            g["score"] += 8
        if len(tidy(g["lead"]["title"], g["lead"]["blurb"])) >= 80:
            g["score"] += 3          # prefer stories that come with a real summary
    # drop videos, explainers and anything whose only lead is a video
    groups = [g for g in groups if not g["lead"]["source"].startswith("YouTube") and not JUNK.search(g["lead"]["title"])]
    return sorted(groups, key=lambda g: -g["score"])


def tidy(title, blurb, limit=240):
    """Feed blurb -> short readable summary ('' if the feed only repeats the headline)."""
    b = blurb.strip()
    if b.lower().startswith(title.lower()[:40]):
        b = b[len(title):].lstrip(" -\u2013\u2014:.")
    if len(b) < 40:
        return ""
    if len(b) <= limit:
        return b
    cut = b[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if end > 120:
        return cut[:end + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "\u2026"


def pick(groups, n=10, cap=3):
    """Top n stories, but no single source may supply more than `cap` of them."""
    out, used = [], {}
    for g in groups:
        src = g["lead"]["source"]
        if len(g["sources"]) == 1 and used.get(src, 0) >= cap:
            continue
        used[src] = used.get(src, 0) + 1
        out.append(g)
        if len(out) == n:
            break
    return out


def summarize(top):
    fallback = [tidy(g["lead"]["title"], g["lead"]["blurb"]) for g in top]
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key or not top:
        return fallback
    prompt = ("Write a neutral 2-sentence summary for each numbered story, using only the "
              "given text. Return a JSON array of strings, same order, nothing else.\n\n"
              + "\n".join(f"{i+1}. {g['lead']['title']} -- {g['lead']['blurb'][:600]}" for i, g in enumerate(top)))
    body = json.dumps({"model": "claude-sonnet-5-5", "max_tokens": 2000,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    try:
        r = json.loads(get("https://api.anthropic.com/v1/messages",
                           {"x-api-key": key, "anthropic-version": "2023-06-01",
                            "content-type": "application/json"}, body))
        txt = r["content"][0]["text"]
        arr = json.loads(txt[txt.index("["): txt.rindex("]") + 1])
        return arr if len(arr) == len(top) else fallback
    except Exception as ex:
        print(f"[note] summarizer failed ({ex}); using blurbs", file=sys.stderr)
        return fallback


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("[note] ANTHROPIC_API_KEY not set: summaries will be feed blurbs", file=sys.stderr)
    jobs = [(c, n, u) for c, srcs in CATEGORIES.items() for n, u in srcs.items()]
    with ThreadPoolExecutor(10) as ex:
        results = list(ex.map(lambda j: fetch_one((j[1], j[2])), jobs))
    by_cat = {c: [] for c in CATEGORIES}
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    for (c, _, _), items in zip(jobs, results):
        by_cat[c] += [i for i in items if i["date"] >= cutoff]
    by_cat["World"] += fetch_x()

    out = {"generated": datetime.now(timezone.utc).isoformat(), "categories": {}}
    for c, items in by_cat.items():
        top = pick(cluster(items, LABS if c == "AI" else ()), cap=2 if c == "AI" else 3)
        for g, s in zip(top, summarize(top)):
            g["summary"] = s
        out["categories"][c] = [dict(title=g["lead"]["title"], summary=g["summary"],
                                     link=g["lead"]["link"], sources=g["sources"],
                                     # hype 1-5 = how many outlets/channels carry it (capped at 5)
                                     hype=min(5, len(g["sources"])), age_h=g["age_h"]) for g in top]
        print(f"{c}: {len(top)} stories", file=sys.stderr)
    if not any(out["categories"].values()):
        sys.exit("No items fetched (network blocked?)")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
