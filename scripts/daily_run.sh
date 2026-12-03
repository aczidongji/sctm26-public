#!/bin/bash
# daily_run.sh —— **不依赖 Qoder 会话**的每日流水线（08:00 与 11:40 各跑一次即可）。
#
# 为什么需要它：Qoder 的 cron 只在"本会话开着且正好空闲"时才会触发。10/13 实测：
# 进程 11:31 才起来 ⇒ 08:00 那一刷根本没跑；11:40 因我占用整轮也没落台账。
# 这个脚本只做确定性的那部分（抓锚点→读电子盘→出卡→记影子），产物写进
# data/daily_run.log 与台账，**不做任何需要判断的事**（不改参数、不偏离卡面）。
#
# 用法（crontab，北京时间；机器时区若非 CST 请用 CRON_TZ=Asia/Shanghai）：
#   CRON_TZ=Asia/Shanghai
#   0  9  * * 1-5  <REPO_ROOT>/scripts/daily_run.sh morning   # 全量抓取 + 出卡
#   40 10 * * 1-5  <REPO_ROOT>/scripts/daily_run.sh final     # 终版（10:30–11:00 交完）
#   40 11 * * 1-5  <REPO_ROOT>/scripts/daily_run.sh audit     # 兜底：只在 |a| 跨 ±2% 才改交
# 10/14 排班改早的依据（480 天重放，docs/03 §37）：早交两小时 MAE 无可测代价（−0.009±0.013），
# 而踩着 11:55 交赌的是"漏交"——资格线只允许再漏 2 天。
cd "$(dirname "$0")/.." || exit 1
# 10/22：流水线里任一步失败要能被看见（旧写法 `cmd | tail` 的退出码永远取 tail 的 0）
set -o pipefail
WHEN="${1:-manual}"
# 10/15 拍板：正式档改为 aggr（cap 0.40 / 迟滞关 / 地板 8%）。
# 要退回加注前口径：PROFILE=price bash scripts/daily_run.sh（A 块两档逐字相同 ⇒ 价格不受影响）。
# 10/15 起 daily.py 的默认档就是 aggr，这里只是把"在用档"写死在流水线里，
# 免得哪天改了默认又忘了这边；回滚仍可用 PROFILE=price bash scripts/daily_run.sh
PROFILE="${PROFILE:-aggr}"
# 10/28：Yahoo 直连被 403（本机 TUN 未生效时 Python 不读 GNOME 系统代理，只会直连）。
# 7897 端口活着就显式走代理；端口不通则维持直连。不改任何提交数值。
if [ -z "${HTTPS_PROXY:-}${HTTP_PROXY:-}" ] && (exec 3<>/dev/tcp/127.0.0.1/7897) 2>/dev/null; then
  export HTTP_PROXY=http://127.0.0.1:7897 HTTPS_PROXY=http://127.0.0.1:7897
  PROXY_NOTE="代理 127.0.0.1:7897 可用 ⇒ 本次流水线走代理"
else
  PROXY_NOTE="未启用自动代理（7897 不通或外部已显式设置代理）"
fi
LOG=data/daily_run.log
{
  echo "===== $(date '+%F %T %Z') [$WHEN profile=$PROFILE] ====="
  echo "$PROXY_NOTE"
  # 结算价若已落地，先给影子队列打分（预注册门槛看这里）
  python3 scripts/shadow_track.py --score 2>&1 | tail -12
  python3 scripts/fetch_yahoo.py --range=5d 2>&1 | tail -3
  # 10/23 接线（用户点名"接进流水线"）：第二价源 CNBC 每天跟一次。
  # 合规不变：每次运行 ≤2 请求、无重试、429/403 直接放弃并保留旧文件。
  # **必须排在出卡之前**——旁证核对读的是本地 CSV，抓晚了今天照样报"日历不齐"。
  # 它接进来改变不了提交值：CNBC 在 anchor.WITNESS 里只做旁证，Yahoo 两条 host 都挂掉时才当应急锚（且强制 REVIEW）。
  python3 scripts/fetch_cnbc.py 2>&1 | tail -6
  # 官方现货旁证：整表是 3.4MB 全历史 .xls + 本机 LibreOffice 转换 ⇒ 不每天拉，用 mtime 门控
  # （缺文件 或 超过 6 天才补一次；EIA 自身有 1–3 天发布延迟）。只在 morning 分支跑。
  # 它喂的是期货 vs 官方现货的 1 日收益差报警器：越 6pp 红线 ⇒ cap×0.5（敞口减半、价格链不动）。
  # 这是 10/17 已拍板的**真降级**，参数一个没动，变的只是"这条护栏有没有通电"。
  # 而且 daily.py:774 那道**现货新鲜度守卫**照旧生效：重叠末日 ≠ 锚点日 ⇒ 收益差核对跳过 ⇒ 接上 ≠ 天天砍敞口。
  if [ "$WHEN" = "morning" ] && [ -z "$(find data/raw/eia_official_spot_daily.csv -mmin -$((6*24*60)) 2>/dev/null)" ]; then
    echo "--- EIA 现货旁证超过 6 天 ⇒ 本次补拉（单请求 + sleep≥3s，403 即放弃）---"
    python3 scripts/fetch_eia_bulk.py --only spot_daily 2>&1 | tail -9
  fi
  # 这里原本有一行裸 `python3 scripts/anchor.py`：10/23 复看 anchor.py:472 —— **无参数只打印帮助**，
  # 不抓取、不落台账，留着会让人以为锚点是在这一步取的。真正的"抓取 + 仲裁 + 降级"在下面的
  # `daily.py --today` 里（daily.py:764 调 anchor.arbitrate）⇒ 删除此行，网络请求数不变。
  # 10/20 起：官方读数的本地自评（锚点抓完才有昨天的真值可算）。官方排名表隔 3–4 天才发，
  # 等表回来规则就过了能改的日子；10/20 实证过本地重算与官方逐位相同（docs/03 §59①）。
  # tail 从 20 放宽到 30（10/31）：自评现在多打「记分真值取自官方 ICE 日报（合约解析）」那几行，
  # 而它是换月日**唯一**能看出真值走的是哪个合约的地方；n 还在涨（17 个记分日 ⇒ 输出 25 行左右），
  # 20 行会把这几行连同表头一起截掉 ⇒ 日志里只剩一堆看不出来源的数字。
  python3 scripts/parse_settlement.py --selfscore 2>&1 | tail -30
  # 10/20 起：事件层回到流水线。它 10/16 之后停摆（data/news、data/events、event_log 全停在
  # 10-16 10:09），而两个尾部损失日 10/12(+0.81)、10/16(+0.395) 的事件分都喊多、我们的仓位都做空
  # 且都亏了——**但它同向喊多的 10/13(+1.34)、10/15(+1.165) 我们做空却赢了**，n=6 不足以改数，
  # 所以只补"每日出卡"这一件事：不接进数值（§18 影子定位），先把分歧日的样本攒起来。
  # 单次请求、无重试；DeepSeek 挂了只是这张卡缺失，daily.py 的卡面与两个提交数不受影响。
  python3 scripts/fetch_news.py 2>&1 | tail -3
  python3 scripts/event_agent.py 2>&1 | tail -12
  # 11/5 接线（队长"补洞脚本写出来"→"把站得住的修了"）：官方日报能补的洞由 **daily.py 自己补**
  #   （`daily._ice_fill()`，位置在"refresh 整文件重写之后、读序列算信号之前"——只有那个位置够得着，
  #    而且手工直跑 `daily.py --today` 也照样受保护）。这里**不再事前补一次**：抢在 daily.py 之前补，
  #    卡面 note 里那句"官方补洞：主序列缺 N 根"就被吃掉（daily.py 再跑就是 0 根），留痕断了。
  #   脚本只读本地 `settle_long.csv`、不打网络；合约走 §4.10 唯一口径；Close 取官方 **settle** 列
  #   （不是 close：11/03 两列差 0.67）；已有行绝不覆盖。回归见 `test_fill_series.py`（23 条）。
  # 来历：Yahoo `BZ=F` 今早 11/04 整根缺失而两条 host 都活着 ⇒ 既有告警全比"最后一天"，洞落在
  #   动量窗**中间**时卡面全绿、s/σ̂ 静悄悄偏（今天补上实测 s +0.118→−0.219，差 0.337）。
  # 11/2 才是跨合约卡（官方细则：10/30 目标仓仍用旧合约 Dec26 结算）：默认空 ⇒ 行为与旧版完全相同。
  # Jan27 的 10/30 结算已从官方日报 B_2026_10_30.pdf 入库 = **113.43**（Dec26 同日 117.64）。
  # 跨合约日用：ASIAN_ARGS="--symbol @LCO.2 --anchor-date 2026-10-30 --anchor 113.43" \
  #   bash scripts/daily_run.sh morning
  # 前提：先用 `anchor.py --manual 2026-10-30 113.43 "ICE 10/30 Jan27 结算（B_2026_10_30.pdf）"`
  #   让 daily.py 的模型锚点也切过去。
  # ⚠ 这条 manual 只影响**卡片锚点**：10/31 起记分真值改由 parse_settlement.contract_settle()
  #   从 settle_long.csv 按「当日卡的锚点值反查合约」取（10/30 ⇒ Dec26 117.64），不再读 anchor_log 的
  #   used 列 ⇒ 写 113.43 不会把 10/30 的记分真值改错。改之前会（一列装两个语义，差 −3.6%）。
  # 【11/2 实测】上面"先 manual"的前提改窄过：判据是**先照常跑、看守卫怎么说**（docs/04 0.6）。
  #   实跑落的是 `!!` 那一支——Yahoo query1 今早自己翻回 117.64 = Dec26 且**旗标 OK**（11/1 22:30
  #   演练的"自动源给 113.43"没复现 ⇒ vendor 的"切没切"不幂等），守卫点名 Dec26、污染卡 116.28
  #   被拦在屏幕 ⇒ 照 0.6 补带来源说明的 --manual 再重跑，卡面 ✓。正文 docs/03 §72⑧。
  # 【11/2 另一条过期】**@LCO.2 已不是 Jan27**：Dec26 到期后 CNBC 合约阶梯整体后移，@LCO.2 实测
  #   已是 Feb'27（前结算 109.56），被 asian_check"前结算 ≠ 锚点"拒掉、退回 Yahoo 小时线（合约
  #   核对通过 ⇒ fail-closed 自愈）。⇒ **11/3 起别再照抄这行 ASIAN_ARGS，常规跑即可**；合约身份
  #   一律以响应里的合约名字段为准，不拿符号名猜。正文 docs/03 §72⑨。
  python3 scripts/asian_check.py ${ASIAN_ARGS:-} 2>&1 | tail -4
  python3 scripts/daily.py --today --asian-live --profile "$PROFILE" 2>&1 | tail -30
  # 【事后核对，不能省】上面那步内部可能把主序列**重写**（`daily.py:701` 见 `last < 已结算日`
  # 就调 `fetch_yahoo --range=max`，那是 `open(path,"w")` 整文件重写）⇒ 若最新那个已结算日既没有
  # Yahoo bar、日报也还没进来（例如 11/06 早上 11:16 之前，队长那份 PDF 通常 11:10–11:20 才到），
  # 本次 refresh 会把**已经补好的 11/04 一起抹掉**，而卡已经算完了、告警也不会响
  # （refresh 只比最后一天，洞落在中间就是全绿）。所以出卡后必须再查一次补洞状态。
  # 判据是脚本打印的那句「补 0 根」——这句已被 test_fill_series 第 ⑩ 项钉住（改文案必然红）。
  FILL_POST=$(python3 scripts/fill_series_from_ice.py --check 2>&1)
  echo "$FILL_POST" | tail -4
  if ! echo "$FILL_POST" | grep -q "补 0 根"; then
    echo "!! 上面那张卡是在**缺 bar 的主序列**上算出来的（refresh 把补的根抹掉了）⇒" \
         "现在重新补洞并重出一张，别照上面那张交"
    python3 scripts/fill_series_from_ice.py 2>&1 | tail -4
    python3 scripts/daily.py --today --asian-live --profile "$PROFILE" 2>&1 | tail -30
  fi
  # 10/22（P1-1）：顺手把报告的事实源刷一次。零成本、只读台账与官方表、不碰任何提交数值；
  # 不刷的话下次 build_report.py 会在体检栏报「facts.json 与现算不一致」。
  python3 scripts/report_facts.py 2>&1 | tail -8
  # 11/07（docs/03 §85）：**给留痕表装一个读者**。上面几步里 fetch_yahoo／fetch_cnbc／fetch_eia_bulk／
  # fetch_news 都要往 data/source_log.md 的"已获取"表登记一行。五周里那三支用的是同一句
  # 「replace 那个小节标题、把新行接在它前面」，marker 的前导换行被当成上一行的行尾吃掉 ⇒ 表末行
  # 与标题之间没有空行时（这张表就是这版式）新行**焊在上一行屁股后面**。真正让它活了五周的不是那三行
  # 代码，是**这张表从来没有读者**：写坏了没人喊。现在写入统一走 scripts/srclib.py，这里每天跑完做
  # 一次只读体检（列数守恒 + 锚点小节前正好一个空行）。坏行不改任何数据、不影响提交数值，但审计
  # 留痕不能带病归档 ⇒ 只喊不拦。判据是退出码，这条已被 test_srclib 第 ⑯ 项钉住。
  SRCLOG_CHECK=$(python3 scripts/srclib.py --check 2>&1)
  SRCLOG_RC=$?
  echo "$SRCLOG_CHECK" | tail -6
  if [ "$SRCLOG_RC" -ne 0 ]; then
    echo "!! 留痕表 data/source_log.md 有坏行 ⇒ 那一行登记等于没登记。跑 python3 scripts/srclib.py" \
         "看第几行、哪一类缺陷，照 srclib.append_row 的写法拆开再归档（不影响本次卡面数值）"
  fi
} >>"$LOG" 2>&1
tail -20 "$LOG"
