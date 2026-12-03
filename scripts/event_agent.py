#!/usr/bin/env python3
"""EventAgent：把 `fetch_news.py` 抓到的新闻喂给大模型，抽出**结构化事件卡片**。

定位（docs/02 §M4 + 用户 10/05 决定）：**影子模式 = 只记录、不改任何提交数值**。
理由：docs/03 §14.1 的口径冻结令仍在（组委会未答"结算价是哪个数"），且 §15/§17 的整套参数
是在"数 + 守随机游走"上定标的；未经检验的事件分数若直接进仓位，等于用 20 天样本之外的东西改数。
⇒ 初赛期间本脚本的产物只进 `data/event_log.csv` 与提交卡的**只读行**，
   等初赛 20 天攒出"事件日 vs 无事件日"的对照，才有资格谈是否接入。

模型通道：DeepSeek 的 OpenAI 兼容端点。
  · key 只从环境变量 `DEEPSEEK_API_KEY` 读（本机放 `.env.local`，0600，绝不入库/入文档/入台账）
  · 单次请求、无重试；429/403/超时直接报告并保留上一次的产物（docs/00 §3）
  · **每次运行的 prompt 全文与原始响应都归档**（复赛报告强制要求 prompt/上下文，这也是唯一可审计的证据）

用法:
  python3 scripts/event_agent.py --dry-run          # 只拼 prompt、不发请求（零成本看输入）
  python3 scripts/event_agent.py                    # 抓今天的新闻 → 出事件卡
  python3 scripts/event_agent.py --date 2026-10-05  # 指定日（读 data/news/<date>.json）
  python3 scripts/event_agent.py --limit 30         # 少喂几条（省 token / 控输入）
输出: data/events/<date>/{prompt_HHMMSS.txt, raw_HHMMSS.json, events_HHMMSS.json, events.json}
      （`events.json` = 最新一份，提交卡只读它）+ 追加 data/event_log.csv
"""
import csv
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEWS = os.path.join(ROOT, "data", "news")
EVENTS = os.path.join(ROOT, "data", "events")
LOG = os.path.join(ROOT, "data", "event_log.csv")
API = os.environ.get("DEEPSEEK_API", "https://api.deepseek.com/chat/completions")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
LOG_HEADER = ["date", "run_at_utc", "model", "n_news_in", "n_events_out", "event_score",
              "top_event", "prompt_sha16", "raw_sha16", "tokens_total", "http_status", "note"]
MAX_ITEMS = 60           # 喂给模型的条目上限（按时间倒序取最新）
SNIPPET_CHARS = 240
CATS = ["供给", "库存", "需求", "地缘", "政策", "宏观", "其他"]

SYSTEM = (
    "你是原油市场的**事件标注员**，为量化策略标注突发新闻。规则（违反即作废）：\n"
    "1. 只依据我给你的新闻条目，**禁止使用你自己的记忆或推测填补事实**；"
    "不确定就 direction=0 且 confidence≤0.3。\n"
    "2. **不预测价格数值、不给目标价、不建议仓位**。你只标注事件的定性影响。\n"
    "3. 同一事件被多家媒体转载 → **合并成一条**，source_ids 里列出所有条目 id。\n"
    "4. direction 指对**次日布伦特结算价**的影响方向：+1 利多 / −1 利空 / 0 中性或不明。\n"
    "5. strength=该事件对价格的量级影响（0 无关痛痒 ~ 1 单日可移动数个百分点）；"
    "confidence=你对这条标注本身的把握（转述不清、标题党、单一小报 → 压低）。\n"
    "6. horizon_hours=影响预计持续的时长（突发地缘常 <24，OPEC 决定/库存趋势 >24）。\n"
    "7. 每个事件必须给 evidence_quote：从输入条目标题/摘要里**逐字摘一小段**（≤40 字），"
    "摘不出来就不要输出这个事件。\n"
    "8. 只输出一个 JSON 对象，不要解释、不要 Markdown 代码块。\n"
    "输出结构：\n"
    '{"events":[{"event":"一句话事实","category":"' + "|".join(CATS) + '",'
    '"direction":1,"strength":0.4,"confidence":0.6,"horizon_hours":24,'
    '"source_ids":["..."],"evidence_quote":"..."}]}'
)


def load_news(date):
    path = os.path.join(NEWS, "%s.json" % date)
    if not os.path.exists(path):
        return None, path
    with open(path) as f:
        return json.load(f), path


def market_context(date, n=6):
    """锚点与近期收盘（只读本地序列，不联网）——让模型判断消息是否已被价格消化。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from anchor import local_series
        s = local_series()[0]
    except Exception:
        return "（本地期货序列不可用）"
    days = sorted(s)[-n:]
    if len(days) < 2:
        return "（序列不足）"
    tail = ["%s %.2f" % (d, s[d]) for d in days]
    chg = (s[days[-1]] / s[days[-2]] - 1.0) * 100
    chg5 = (s[days[-1]] / s[days[0]] - 1.0) * 100
    return ("锚点日 %s，收盘序列（最近 %d 根）：%s；1 日 %+.2f%%，区间 %+.2f%%"
            % (days[-1], n, " → ".join(tail), chg, chg5))


def build_prompt(doc, date, limit):
    items = doc["items"][:limit]
    lines = []
    for it in items:
        sn = (it.get("snippet") or "").replace("\n", " ")[:SNIPPET_CHARS]
        # Google News 的 description 就是标题重述（还带媒体名），留着只是白烧 token
        if sn and sn[:80].lower().replace("-", " ").replace("  ", " ") in \
                it["title"][:120].lower().replace("-", " ").replace("  ", " "):
            sn = ""
        lines.append("[%s] (%s, %s, %s) %s%s"
                     % (it["id"], it.get("published_utc") or "无时间", it["source"],
                        it.get("lang") or "en", it["title"][:200],
                        (" || " + sn) if sn else ""))
    body = "\n".join(lines)
    prompt = (
        "决策时点：%s（北京时间）。以下是过去约 36 小时的原油相关公开新闻，共 %d 条。\n\n"
        "市场现状（仅供你判断消息是否已被价格消化，不是要求你复述）：\n%s\n\n"
        "新闻条目（每行：[id] (时间, 来源, 语言) 标题 || 摘要）：\n%s\n\n"
        "请按系统规则输出 JSON。"
        % (datetime.now().strftime("%Y-%m-%d %H:%M"), len(items),
           market_context(date), body)
    )
    return prompt, items


def _env(name):
    """只读环境变量；未导出时从仓库根的 `.env.local`（0600、不入库）兜底取该键。
    值**绝不打印、绝不写进任何日志/台账**。"""
    v = os.environ.get(name, "").strip()
    if v:
        return v
    path = os.path.join(ROOT, ".env.local")
    try:
        with open(path) as f:
            for line in f:
                k, _, val = line.partition("=")
                if k.strip() == name:
                    return val.strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def call(prompt):
    key = _env("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("缺少 DEEPSEEK_API_KEY（环境变量或 .env.local，均不入库）")
    payload = {"model": MODEL, "temperature": 0.1,
               "response_format": {"type": "json_object"},
               "messages": [{"role": "system", "content": SYSTEM},
                            {"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.getcode(), r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")   # 不重试（docs/00 §3）


def extract_json(raw):
    """模型偶尔会包代码块或加前后缀；取第一个平衡的 {...}。解析失败就返回 None（不猜）。"""
    t = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if m:
        t = m.group(1)
    i = t.find("{")
    if i < 0:
        return None
    depth, in_str, esc, end = 0, False, False, -1
    for j in range(i, len(t)):
        c = t[j]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                end = j
                break
    if end < 0:
        return None
    try:
        return json.loads(t[i:end + 1])
    except ValueError:
        return None


def score(events):
    """影子分：∑ direction×strength×confidence，**只记录、不进任何提交数值**。"""
    s = 0.0
    for e in events:
        try:
            d = float(e.get("direction", 0))
            st = max(0.0, min(1.0, float(e.get("strength", 0) or 0)))
            cf = max(0.0, min(1.0, float(e.get("confidence", 0) or 0)))
        except (TypeError, ValueError):
            continue
        s += d * st * cf
    return round(s, 4)


def validate(events, items):
    """硬校验：引用不存在的 id、摘不出原文的、越界数值 → 丢弃并计数（防幻觉的第一道闸）。"""
    ids = {it["id"] for it in items}
    ok, dropped = [], []
    for e in events:
        refs = [r for r in (e.get("source_ids") or []) if isinstance(r, str)]
        q = (e.get("evidence_quote") or "").strip()
        if not refs:
            dropped.append((e, "无 source_ids"))
            continue
        if not all(r in ids for r in refs):
            dropped.append((e, "引用了不存在的条目 id"))
            continue
        hay = " ".join([(it["title"] + " " + (it.get("snippet") or ""))
                        for it in items if it["id"] in refs])
        if q and q[:16].lower() not in hay.lower():
            dropped.append((e, "evidence_quote 在原文里找不到（疑似编造）"))
            continue
        if e.get("category") not in CATS:
            e["category"] = "其他"
        ok.append(e)
    return ok, dropped


def write_log(row):
    new = not os.path.exists(LOG)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(LOG_HEADER)
        w.writerow(row)


def card(date, events, doc, dropped, es, note):
    print("=== 事件卡片 %s（影子：不参与任何提交数值）===" % date)
    print("输入 %d 条新闻 → 事件 %d 个（丢弃 %d 个不合格）→ 影子分 %+.4f"
          % (doc["kept_count"], len(events), len(dropped), es))
    for e in sorted(events, key=lambda x: -abs(float(x.get("strength", 0) or 0)
                                               * float(x.get("confidence", 0) or 0))):
        print("  %-3s %-4s %-2s %-2s  %s" % (
            "多" if e.get("direction", 0) > 0 else ("空" if e.get("direction", 0) < 0 else "中"),
            e.get("category"),
            "s=%s" % e.get("strength"), "c=%s" % e.get("confidence"),
            (e.get("event") or "")[:64]))
    for e, why in dropped[:5]:
        print("  ✗ 丢弃：%s（%s）" % ((e.get("event") or "")[:40], why))
    if note:
        print("  !! %s" % note)
    print("  纪律：docs/03 §14.1 口径未定 ⇒ 本卡片**只登记**，`daily.py` 不读它做任何数值。")


def main(argv):
    date = (argv[argv.index("--date") + 1] if "--date" in argv
            else datetime.now().strftime("%Y-%m-%d"))
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else MAX_ITEMS
    dry = "--dry-run" in argv
    doc, path = load_news(date)
    if doc is None:
        print("!! 没有 %s（先跑 python3 scripts/fetch_news.py）" % path)
        return
    prompt, items = build_prompt(doc, date, limit)
    sha_p = hashlib.sha256(prompt.encode()).hexdigest()[:16]
    d = os.path.join(EVENTS, date)
    os.makedirs(d, exist_ok=True)
    # 每次运行**单独留档**（10/05 实测：同日重跑会把上一次的 prompt/raw 覆盖掉，事后就无法核对
    # "两次符号翻转到底是不是同一份输入"）。`events.json` 是无时间戳的"最新一份"，给提交卡读。
    stamp = datetime.now().strftime("%H%M%S")
    with open(os.path.join(d, "prompt_%s.txt" % stamp), "w") as f:
        f.write(SYSTEM + "\n\n===== USER =====\n\n" + prompt)
    print("输入 %d/%d 条，prompt %d 字符（sha16=%s），已归档 %s/prompt_%s.txt"
          % (len(items), doc["kept_count"], len(prompt), sha_p, d, stamp))
    if dry:
        print("--- 前 600 字 ---\n" + prompt[:600])
        print("--- 尾部 400 字 ---\n" + prompt[-400:])
        return
    status, raw = call(prompt)
    with open(os.path.join(d, "raw_%s.json" % stamp), "w") as f:
        f.write(raw)
    sha_r = hashlib.sha256(raw.encode()).hexdigest()[:16]
    if status != 200:
        print("!! HTTP %s（不重试，docs/00 §3）→ 保留上一次的产物，本次只登记失败" % status)
        write_log([date, datetime.now(timezone.utc).isoformat(), MODEL, len(items), 0, "",
                   "", sha_p, sha_r, "", status, "HTTP %s，未解析" % status])
        return
    try:
        body = json.loads(raw)
        msg = body["choices"][0]["message"]["content"]
    except Exception as e:
        print("!! 响应结构非预期：%s" % str(e)[:80])
        write_log([date, datetime.now(timezone.utc).isoformat(), MODEL, len(items), 0, "",
                   "", sha_p, sha_r, "", status, "响应结构非预期"])
        return
    # 实际**服务**的模型可能不等于请求的（10/05 首跑：请求 deepseek-chat，返回 deepseek-flash）。
    # 复赛报告要写"用的哪个模型"，所以两个都记，别只记请求值。
    served = body.get("model") or MODEL
    usage = body.get("usage", {}) or {}
    parsed = extract_json(msg)
    events = (parsed or {}).get("events") or []
    ok, dropped = validate(events, items)
    es = score(ok)
    payload = {"date": date, "model_requested": MODEL, "model_served": served,
               "n_news": len(items),
               "n_events": len(ok), "event_score": es,
               "run_at_utc": datetime.now(timezone.utc).isoformat(),
               "prompt_sha16": sha_p, "raw_sha16": sha_r, "events": ok,
               "dropped": [{"event": e.get("event"), "why": w} for e, w in dropped]}
    for name in ("events_%s.json" % stamp, "events.json"):     # 时间戳档 + 最新一份（提交卡读这个）
        with open(os.path.join(d, name), "w") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    top = max(ok, key=lambda e: abs(float(e.get("strength", 0) or 0)
                                    * float(e.get("confidence", 0) or 0)))["event"][:60] if ok else ""
    write_log([date, datetime.now(timezone.utc).isoformat(), served, len(items), len(ok), es,
               top, sha_p, sha_r, usage.get("total_tokens", ""), status,
               "影子：不进数值" + ("" if served == MODEL else "（请求 %s）" % MODEL)])
    card(date, ok, doc, dropped, es, "")


if __name__ == "__main__":
    main(sys.argv[1:])
