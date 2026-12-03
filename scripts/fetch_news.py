#!/usr/bin/env python3
"""原油相关新闻的公开 RSS 抓取（纯 stdlib）→ `data/news/<日期>.json`，供 EventAgent 读。

为什么要它（docs/02 §M4）：打分器只看数（期货/库存/VIX…），**看不到突发供给事件**
（OPEC+ 决定、制裁、库存投放、地缘）。事件层是唯一可能补上这块的通道。
本脚本**只抓原文**，不做任何判断；判断在 `event_agent.py`，且**影子模式下不改任何提交数值**。

选源依据（2026-10-05 凌晨逐条实测，详见 docs/03 §19）：
  ✅ 可达且免登录：FT Commodities、WSJ Markets、oilprice、Investing.com、Google News（英×2 / 中×1）
  ❌ 已知不可用且不绕过访问控制（docs/00 §3）：Reuters（404）、Energy Voice（403）、CNBC 能源 RSS
     （**HTTP 200 但空响应体**）、BBC（TLS 超时）、EIA 自有 RSS（404）、TradingEconomics guest（410）

合规：公开端点、浏览器 UA、**每个源单次请求**、源间间隔 ≥3s、429/403/超时**直接跳过不硬重试**；
一个源挂了不影响其余源入库。单次运行最多 7 个请求。

用法:
  python3 scripts/fetch_news.py                     # 抓当日
  python3 scripts/fetch_news.py --hours 48          # 放宽回溯窗（默认 36h）
  python3 scripts/fetch_news.py --no-filter         # 不按关键词过滤（看原始量）
  python3 scripts/fetch_news.py --offline           # 离线：只读最近一份已入库 JSON
"""
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEWS = os.path.join(ROOT, "data", "news")
import srclib  # noqa: E402  # 11/07（§85）：留痕表**唯一的写入口与读者**；本文件的插入写法原本是对的，但它复制了一份"取最大编号 +1"的算法 ⇒ 现在只留一份
SEEN = os.path.join(NEWS, "seen_ids.json")
MAX_BYTES = 2_000_000        # 单 feed 上限，防御性截断（实测最大约 150KB）
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
GAP_S = 3.0           # 源间礼貌间隔（docs/00 §3）
CN_TZ = timezone(timedelta(hours=8))   # 新闻按**北京日期**归档：提交窗是北京 00:00–12:00，UTC 日会错一天
MAX_ITEMS_PER_SRC = 40
DEFAULT_HOURS = 36    # 回溯窗：日频提交只需"昨天到现在"，更老的事件 §15 的日频特征已吸收

FEEDS = [
    # (逻辑名, URL, 语言)
    ("ft_commodities", "https://www.ft.com/commodities?format=rss", "en"),
    ("wsj_markets", "https://feeds.a.dj.com/rss/RSSMarketsMain.xml", "en"),
    ("oilprice_main", "https://oilprice.com/rss/main", "en"),
    ("investing_commodities", "https://www.investing.com/rss/commodities.rss", "en"),
    ("gnews_brent", "https://news.google.com/rss/search?q=%22brent%22%20OR%20%22crude%22%20oil%20when:1d"
                    "&hl=en-US&gl=US&ceid=US:en", "en"),
    ("gnews_supply", "https://news.google.com/rss/search?q=OPEC%20OR%20IEA%20OR%20%22oil%20reserve%22"
                     "%20OR%20%22strategic%20reserve%22%20when:1d&hl=en-US&gl=US&ceid=US:en", "en"),
    ("gnews_zh", "https://news.google.com/rss/search?q=%E5%8E%9F%E6%B2%B9%20%E6%B3%95%E6%A1%88%20"
                 "%E5%BA%93%E5%AD%98%20when:1d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans", "zh"),
]
# 曾试过但**不用**的源（实测记录，别再踩）：
#   · CNBC 能源 `search.cnbc.com/rs/...view.xml?id=2091` → HTTP **200 但响应体为空**（静默零条目，最阴的失败形态）
#   · Energy Voice → 403；Maritime Executive → 404；Reuters agency feed → 404；EIA 自有 RSS → 404
#   · BBC business → TLS 握手超时（本机网络）
# 可用的备胎（如需扩源）：Hellenic Shipping News、Offshore Energy（均 200，偏航运/工程，与次日结算关系弱）

# 相关性词表：只留可能与**次日布伦特结算**有关的事。宽进严出 —— 漏一条大事件比多几条噪声贵得多。
KEYS = [
    "brent", "crude", "oil", "opec", "iea", "wti", "condensate", "naphtha",
    "refinery", "refineries", "pipeline", "tanker", "shipping", "sanction",
    "embargo", "inventory", "inventories", "stockpile", "storage", "reserve",
    "spr", "diesel", "gasoline", "jet fuel", "lng", "offshore", "rig",
    "export", "exports", "import", "imports", "production cut", "output cut",
    "supply", "curtail", "spill", "attack", "strike", "war", "israel", "iran",
    "russia", "ukraine", "saudi", "emirate", "libya", "nigeria", "venezuela",
    "iraq", "kazakhstan", "caspian", "hurricane", "gulf", "tariff", "trump",
    "federal reserve", "cpi", "inflation", "dollar", "economy", "demand",
    "布伦特", "原油", "石油", "油价", "欧佩克", "库存", "炼厂", "管道", "制裁",
    "页岩", "减产", "增产", "地缘", "霍尔木兹", "红海", "天然气",
]
KEY_RE = re.compile("|".join(re.escape(k) for k in KEYS), re.IGNORECASE)


def _clean(text):
    if not text:
        return ""
    t = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", t).strip()


def _parse_date(raw):
    """RSS pubDate(RFC822) / Atom published 都试；再兜几种常见 ISO/空格格式。解析失败返回 None。"""
    if not raw:
        return None
    raw = raw.strip()
    try:
        d = email.utils.parsedate_to_datetime(raw)
        if d:
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            d = datetime.strptime(raw[:len(raw)], fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    m = re.match(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})", raw)   # 带 +08:00 之类尾缀
    if m:
        try:
            return datetime.fromisoformat(raw).astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def _texts(el, tags):
    for t in tags:
        for child in el.iter():
            if child.tag.endswith(t) and (child.text or "").strip():
                return child
    return None


def _link_of(el):
    ln = _texts(el, ("link",))
    if ln is not None and ln.text and ln.text.strip():
        return ln.text.strip()
    for child in el:                                    # Atom: <link href=...>
        if child.tag.endswith("link") and child.get("href"):
            return child.get("href").strip()
    return ""


def parse_feed(blob, src, lang):
    """RSS 2.0 与 Atom 都吃；命名空间用 endswith 匹配（Google News 带 media: 扩展）。"""
    if "<!doctype" in blob[:2000].lower():              # 外部实体/实体膨胀是解析器侧的攻击面
        raise ValueError("feed 含 DOCTYPE，拒绝解析（不解析不可信实体的源）")
    root = ET.fromstring(blob)
    nodes = [el for el in root.iter() if el.tag.endswith("item") or el.tag.endswith("entry")]
    if not nodes:
        raise ValueError("feed 可达但零条目（HTTP 200 空壳，如 CNBC 能源 RSS，不算成功）")
    out = []
    for el in nodes[:MAX_ITEMS_PER_SRC]:
        title = _clean(el.findtext(_tag(el, "title")) or "")
        if not title:
            continue
        desc = el.findtext(_tag(el, "description")) or el.findtext(_tag(el, "summary")) or ""
        pub = (el.findtext(_tag(el, "pubDate")) or el.findtext(_tag(el, "published"))
               or el.findtext(_tag(el, "updated")) or "")
        d = _parse_date(pub)
        link = _link_of(el)
        out.append({
            "id": hashlib.sha1((link or title).encode("utf-8")).hexdigest()[:12],
            "title": title[:400],
            "link": link,
            "source": src,
            "lang": lang,
            "published_utc": d.isoformat() if d else None,
            "age_hours": round((datetime.now(timezone.utc) - d).total_seconds() / 3600.0, 1) if d else None,
            "snippet": _clean(desc)[:600],
        })
    return out


def _tag(el, name):
    """返回该元素下第一个匹配（忽略命名空间）的**完整 tag 路径**，供 findtext 使用。"""
    for child in el:
        if child.tag.endswith(name):
            return child.tag
    return name


def fetch_one(name, url, lang):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/rss+xml,application/atom+xml,application/xml,text/xml,*/*"})
    with urllib.request.urlopen(req, timeout=25) as r:
        blob = r.read(MAX_BYTES).decode("utf-8", "ignore")
    return parse_feed(blob, name, lang)


def norm_title(t):
    t = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", t.lower())
    t = re.sub(r"(reuters|ap|bloomberg|cnbc|ft|marketwatch|oilprice|investingcom)$", "", t)
    return t[:120]


def core_title(it):
    """Google News 的标题是 `原文标题 - 转载媒体`，同一件事会带 N 个后缀重复出现。
    取最后一段之前的部分作"标题核"，否则去重形同虚设（实测同一事件占 5 行）。"""
    t = it["title"]
    if it["source"].startswith("gnews") and " - " in t:
        t = t.rsplit(" - ", 1)[0]
    return t


def dedupe(items):
    seen, out = set(), []
    for it in items:
        keys = [it["id"], norm_title(core_title(it))]
        if any(k in seen for k in keys) or not keys[1]:
            continue
        seen.update(keys)
        out.append(it)
    return out


def load_seen():
    try:
        with open(SEEN) as f:
            return set(json.load(f).get("ids", []))
    except Exception:
        return set()


def save_seen(ids):
    ids = sorted(ids)[-4000:]                 # 有界：只留最近 4000 条指纹
    os.makedirs(NEWS, exist_ok=True)
    with open(SEEN, "w") as f:
        json.dump({"updated": datetime.now(timezone.utc).isoformat(), "ids": ids}, f)


def append_source_log(date, stats, hours):
    """往 `data/source_log.md` 的"已获取"表插一行（该表 10 列）。"""
    ok = sum(s["items"] for s in stats.values() if s["status"] == "ok")
    bad = [k for k, s in stats.items() if s["status"] != "ok"]
    # 11/07（docs/03 §85）：这一支的**插入**一直是四份里唯一写对的（按行 insert，不是 replace），
    # 但它自己复制了一份"取最大编号 +1"的算法 ⇒ 现在编号与插入都交给 srclib，只留一份。
    srclib.append_row(
        [None, "原油相关公开新闻（RSS 聚合：FT Commodities / CNBC Energy / oilprice / "
               "Investing / Google News ×2 英文 ×1 中文）",
         "各源公开 RSS",
         "`scripts/fetch_news.py` 的 `FEEDS` 常量（逐条 URL）",
         datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
         "`title`,`link`,`published_utc`,`snippet`,`matched`,`source`,`lang`",
         "近 %dh 滚动窗" % int(hours),
         ok,
         "EventAgent 的事件原料；**影子模式：只记录、不进任何提交数值**（docs/03 §19）",
         "公开 RSS，免登录；浏览器 UA、每源单次请求、源间 ≥3s、429/403/超时不重试。"
         "本次失败源：%s；落盘 `data/news/%s.json`" % (",".join(bad) or "无", date)],
        numbered=True,
        dedup="data/news/%s.json" % date,
        quiet=True)


def main(argv):
    hours = DEFAULT_HOURS
    no_filter = "--no-filter" in argv
    if "--offline" in argv:
        latest = sorted(f for f in (os.listdir(NEWS) if os.path.isdir(NEWS) else [])
                        if f.endswith(".json") and not f.startswith("seen"))
        if not latest:
            print("无已入库新闻（先不带 --offline 跑一次）")
            return
        with open(os.path.join(NEWS, latest[-1])) as f:
            doc = json.load(f)
        print("离线读 %s：%d 条" % (latest[-1], len(doc["items"])))
        for it in doc["items"][:10]:
            print("  [%s] %s" % (it["source"], it["title"][:90]))
        return
    if "--hours" in argv:
        hours = float(argv[argv.index("--hours") + 1])
    os.makedirs(NEWS, exist_ok=True)
    cut = datetime.now(timezone.utc) - timedelta(hours=hours)
    allitems, stats = [], {}
    for i, (name, url, lang) in enumerate(FEEDS):
        if i:
            time.sleep(GAP_S)
        try:
            items = fetch_one(name, url, lang)
            stats[name] = {"status": "ok", "items": len(items)}
            allitems.extend(items)
        except Exception as e:
            stats[name] = {"status": "fail", "error": str(e)[:160]}
            print("!! %s 抓取失败（不重试）：%s" % (name, str(e)[:90]))
    got = len(allitems)
    allitems = dedupe(allitems)
    n_dedup = len(allitems)
    for it in allitems:
        hay = (it["title"] + " " + it["snippet"]).lower()
        it["matched"] = sorted({k for k in KEYS if k.lower() in hay})[:12]
    if not no_filter:
        fresh = [it for it in allitems
                 if it["age_hours"] is None or it["published_utc"] is None
                 or datetime.fromisoformat(it["published_utc"]) >= cut]
        kept = [it for it in fresh if it["matched"]]
    else:
        kept = allitems
    kept.sort(key=lambda it: it["published_utc"] or "", reverse=True)
    seen = load_seen()
    for it in kept:
        it["is_new"] = it["id"] not in seen
    save_seen(seen | {it["id"] for it in kept})
    date = datetime.now(CN_TZ).strftime("%Y-%m-%d")   # 文件名按北京日：提交窗口是北京 00:00–12:00，
    #                                                    用 UTC 日会把"今天这份"标成昨天
    doc = {"fetched_at_utc": datetime.now(timezone.utc).isoformat(),
           "window_hours": hours, "raw_count": got, "kept_count": len(kept),
           "new_count": sum(1 for it in kept if it["is_new"]),
           "feeds": stats, "items": kept}
    path = os.path.join(NEWS, "%s.json" % date)
    with open(path, "w") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    append_source_log(date, stats, hours)
    print("抓取 %d 源 → 原始 %d 条 → 去重 %d → 相关性+时窗保留 %d（其中新 %d）→ %s"
          % (len(FEEDS), got, n_dedup, len(kept), doc["new_count"], path))
    for name, s in stats.items():
        print("   %-22s %s" % (name, "ok %d 条" % s["items"] if s["status"] == "ok"
                               else "FAIL %s" % s["error"][:60]))
    print("   标题预览：")
    for it in kept[:8]:
        print("     %s | %-18s %s" % (it["published_utc"] or "无日期", it["source"], it["title"][:78]))


if __name__ == "__main__":
    main(sys.argv[1:])
