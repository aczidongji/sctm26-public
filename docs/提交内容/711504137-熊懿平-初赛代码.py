#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""初赛代码.py —— 复赛交付包的冷启动复现入口（独立交付工程师编写，非原生产脚本）。

它做什么：在不修改任何原始脚本的前提下，把生产链模块（daily/anchor/pitlib/
backtest_sweep/scorer/parse_settlement 等）复制到运行时兼容目录，并把数据包指向
DataPack 的 final_data，然后提供四个子命令：

  --selftest    环境/数据/模块自检 + 单日试算（退出码 0=通过）
  --reproduce   重放 2026-10-12–2026-11-06 全部 20 个记分日，逐日输出
                date/anchor/pred/label/position 到 _coldrun/reproduced_submissions.csv，
                并与 submissions_log.csv 的卡面/实交逐行比对
  --metrics     用 parse_settlement.selfscore 同一套公式重算 MAE/RMSE/累计收益/最大回撤
  --tests       逐个运行 scripts/test_*.py 回归测试（独立子进程，记录退出码）

复现口径（与报告 3.5/4.2 一致）：
  * 锚点、当日冻结参数 cfg 取自 data/runs/<锚点日>/submission.json（当日最后一次运行留痕）；
  * 电子盘输入 a/asian 取自 data/shadow_variants.csv 当日记录，喂给**原版的**
    daily.apply_asian_rule（通过模块常量 ASIAN_SHADOW 注入当日建议文件，该常量本就为测试预留）；
  * 模型链、迟滞输入（上一交易日 model_position）、w_fix 全部调用原版 daily.predict /
    daily.prev_position / daily.w_fix，不重写任何规则；
  * 因此 --reproduce 验证的是"规则链 + 当日冻结输入 ⇒ 卡面"，不是重新抓数。
    重新抓数需要网络与密钥，不在冷启动范围内。

用法（冷启动目录内，先解压 DataPack.zip 与 其他支撑材料.zip）：
  python3 初赛代码.py --selftest
  python3 初赛代码.py --reproduce
  python3 初赛代码.py --metrics
  python3 初赛代码.py --tests
可用 --data-dir / --code-dir / --work-dir 显式指定路径（默认按相对位置自动探测）。
"""
import argparse
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ANON = [  # 与附录 A.4 相同的匿名化替换（只作用于运行时副本，原件不动）
    ('ID711504137', 'IDxxxxxx'), ('熊懿平', '***'), ('西南财经大学', '***大学'),
]
SCORE_A, SCORE_B = '2026-10-12', '2026-11-06'
# 复现链路与自评所需的最小模块集；--tests 会复制全部脚本
CORE_MODULES = ['daily.py', 'anchor.py', 'pitlib.py', 'backtest_sweep.py',
                'scorer.py', 'parse_settlement.py']
TARGETS = {'mae': 2.3865, 'rmse': 3.2841, 'cum': 0.020758, 'maxdd': 0.004143}


def find_dir(explicit, candidates, what):
    if explicit:
        p = os.path.abspath(explicit)
        if os.path.isdir(p):
            return p
        sys.exit('!! %s 目录不存在：%s' % (what, p))
    for c in candidates:
        p = os.path.abspath(c)
        if os.path.isdir(p):
            return p
    sys.exit('!! 找不到%s。试过：%s\n   请先解压 DataPack 与'
             '其他支撑材料（得到 final_data/ 与 scripts/），或用 --%s-dir 指定。'
             % (what, '、'.join(candidates), what))


def anonymize(text):
    for a, b in ANON:
        text = text.replace(a, b)
    return text


def build_runtime(code_dir, data_dir, work_dir, full=False):
    """兼容目录：runtime/scripts=模块副本（匿名化），runtime/data=相对符号链接。

    原 scripts 的 ROOT 均由 __file__ 推导 ⇒ 副本落在 runtime/scripts 后，
    ROOT/data 自动指向 runtime/data → final_data。原始仓库一字不动。
    """
    rt = os.path.join(work_dir, 'runtime')
    scr = os.path.join(rt, 'scripts')
    os.makedirs(scr, exist_ok=True)
    names = sorted(os.listdir(code_dir)) if full else CORE_MODULES
    changed = []
    for n in names:
        if not (n.endswith('.py') or n.endswith('.sh')):
            continue
        src = os.path.join(code_dir, n)
        if not os.path.isfile(src):
            continue
        text = open(src, encoding='utf-8', errors='ignore').read()
        new = anonymize(text)
        if new != text:
            changed.append(n)
        with open(os.path.join(scr, n), 'w', encoding='utf-8') as f:
            f.write(new)
    link = os.path.join(rt, 'data')
    if os.path.islink(link) or os.path.exists(link):
        if os.path.islink(link):
            os.unlink(link)
        else:
            shutil.rmtree(link)
    os.symlink(os.path.relpath(data_dir, rt), link)
    return rt, changed


def load_modules(rt):
    sys.path.insert(0, os.path.join(rt, 'scripts'))
    import daily
    import parse_settlement as ps
    return daily, ps


def scoring_rows(data_dir, ps):
    rows = list(csv.DictReader(open(os.path.join(data_dir, 'submissions_log.csv'),
                                    encoding='utf-8')))
    mine = ps.pick_submitted_rows(rows)
    out = []
    for ad, r in sorted(mine.items()):
        day = (r.get('beijing_day') or '').strip()
        if not day:  # 老行从 run_at 换算（与 ps._bj_day 同口径）
            day = ps._bj_day(r)
        if SCORE_A <= day <= SCORE_B and (r.get('sub_price') or '').strip():
            out.append((day, ad, r))
    return out


def cmd_selftest(rt, data_dir, daily, ps):
    ok = True
    def check(name, cond, detail=''):
        nonlocal ok
        print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                              ('：' + detail) if detail else ''))
        ok = ok and cond
    print('== selftest ==')
    check('Python ≥ 3.10', sys.version_info >= (3, 10), sys.version.split()[0])
    for n in CORE_MODULES:
        check('模块副本 ' + n, os.path.exists(os.path.join(rt, 'scripts', n)))
    for rel in ['raw/BZ_F_daily_max.csv', 'submissions_log.csv', 'anchor_log.csv',
                'shadow_variants.csv', 'raw/ice/settle_long.csv', 'measured.json']:
        check('数据文件 ' + rel, os.path.exists(os.path.join(data_dir, rel)))
    days = scoring_rows(data_dir, ps)
    check('记分日行数 = 20', len(days) == 20, '实际 %d' % len(days))
    n_cfg = sum(os.path.exists(os.path.join(data_dir, 'runs', ad, 'submission.json'))
                for _, ad, _ in days)
    check('runs/<锚点日>/submission.json 齐全', n_cfg == len(days), '%d/%d' % (n_cfg, len(days)))
    sh = list(csv.DictReader(open(os.path.join(data_dir, 'shadow_variants.csv'),
                                  encoding='utf-8')))
    check('影子台账 = 20 行', len(sh) == 20, '实际 %d' % len(sh))
    try:
        D = daily.pitlib.load()
        check('pitlib.load()', D.fut.n > 4000, '期货轴 n=%d' % D.fut.n)
    except Exception as e:
        check('pitlib.load()', False, str(e)[:80])
        D = None
    if D is not None and days:
        day, ad, r = days[0]
        pred, label, pos, _ = reproduce_day(data_dir, rt, daily, D, day, ad, r)
        same = abs(pred - float(r['pred_price'])) < 0.005
        check('首日全链路试算 = 台账卡面', same,
              '试算 %.4f vs 台账 %.4f' % (pred, float(r['pred_price'])))
    print('== selftest %s ==' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


def reproduce_day(data_dir, rt, daily, D, day, ad, r):
    """单日复现：原版 predict → 原版 apply_asian_rule（注入当日影子输入）→ 原版 w_fix。"""
    cfg = json.load(open(os.path.join(data_dir, 'runs', ad, 'submission.json')))['cfg']
    anchor_val = float(r['anchor'])
    flag = r.get('flag', 'OK')
    cap_mult = float(r.get('cap_mult') or 1.0)
    notes = []
    if flag in ('STALE', 'BLOCK'):
        pred, chg, label, pos, _ = daily.fallback(cfg, D, ad, anchor_val)
        pos *= cap_mult
        notes.append('降级路径')
    else:
        pred, chg, label, pos, sv, sigma, _ = daily.predict(
            D, cfg, anchor_val, ad, prev_pos=daily.prev_position(ad))
        pos *= cap_mult
    # 注意：runs/<ad>/submission.json 是当日**最后一次**运行（可能是截止后诊断重跑，
    # 未带 --asian-live，如 10/23 13:42）⇒ cfg 的 asian_live 不可信；是否走电子盘层
    # 以影子台账当日记录为准（20 个记分日逐日有记录，生产链当日全部 --asian-live）。
    if flag not in ('STALE', 'BLOCK'):
        sh = list(csv.DictReader(open(os.path.join(data_dir, 'shadow_variants.csv'),
                                      encoding='utf-8')))
        hit = [x for x in sh if x['anchor_date'] == ad]
        if hit:
            x = hit[0]
            # ASIAN_SHADOW 是 daily.py 预留的测试注入点；utc_day 写今天使 freshness 检查通过
            p = os.path.join(rt, 'asian_shadow_inject.json')
            with open(p, 'w', encoding='utf-8') as f:
                json.dump({'utc_day': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d'),
                           'anchor_date': ad, 'a': float(x['a']), 'asian': float(x['asian']),
                           'verdict': 'reproduce', 'sug_pred': None, 'sug_pos': None}, f)
            old = daily.ASIAN_SHADOW
            daily.ASIAN_SHADOW = p
            try:
                pred, pos, msg = daily.apply_asian_rule(cfg, anchor_val, pred, pos, ad)
            finally:
                daily.ASIAN_SHADOW = old
            chg = pred / anchor_val - 1
            label = 1 if chg > cfg['eps'] else (-1 if chg < -cfg['eps'] else 0)
            notes.append(msg)
        else:
            notes.append('!! 影子台账无当日记录 ⇒ 保留模型值')
    pred, pos, wmsg = daily.w_fix(pred, pos, anchor_val, cfg['cap'], cfg['minpos'])
    if wmsg:
        chg = pred / anchor_val - 1
        label = 1 if chg > cfg['eps'] else (-1 if chg < -cfg['eps'] else 0)
        notes.append(wmsg)
    return pred, label, pos, notes


def cmd_reproduce(rt, data_dir, work_dir, daily, ps, out_path):
    print('== reproduce %s..%s ==' % (SCORE_A, SCORE_B))
    D = daily.pitlib.load()
    days = scoring_rows(data_dir, ps)
    if len(days) != 20:
        print('!! 记分日 %d ≠ 20，中止' % len(days))
        return 1
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    n_card_diff = n_sub_diff = 0
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['date', 'anchor_date', 'anchor', 'pred', 'label', 'position',
                    'ledger_card_pred', 'ledger_card_label', 'ledger_card_pos',
                    'card_diff', 'sub_price', 'sub_pos', 'sub_diff', 'note'])
        for day, ad, r in days:
            pred, label, pos, notes = reproduce_day(data_dir, rt, daily, D, day, ad, r)
            cp, cl = float(r['pred_price']), int(r['label'])
            cpos = float(r['position'])
            card_ok = (abs(pred - cp) < 0.005 and label == cl and abs(pos - cpos) < 1e-6)
            sp = float(r['sub_price'])
            spos = float(r['sub_pos'] or r['position'])
            sub_ok = (abs(pred - sp) < 0.005 and abs(pos - spos) < 1e-6)
            n_card_diff += not card_ok
            n_sub_diff += not sub_ok
            if not sub_ok:
                notes.append('实交偏离复现卡面：Δ价 %+.4f Δ仓 %+.4f（台账 changed=%s, sub_src=%s）'
                             % (sp - pred, spos - pos, r.get('changed', ''), r.get('sub_src', '')))
            w.writerow([day, ad, '%.4f' % float(r['anchor']), '%.4f' % pred, label,
                        '%.4f' % pos, '%.4f' % cp, cl, '%.4f' % cpos,
                        'OK' if card_ok else 'DIFF', '%.4f' % sp, '%.4f' % spos,
                        'OK' if sub_ok else 'DIFF', ' | '.join(notes)])
            print('  %s 锚 %.2f → 复现 %.4f/%+d/%+.4f  卡面%s 实交%s'
                  % (day, float(r['anchor']), pred, label, pos,
                     '✓' if card_ok else '✗', '✓' if sub_ok else '✗(已留痕)'))
    print('卡面比对：20 天中 %d 天不一致；实交比对：%d 天偏离（偏离原因逐行写入 CSV note）'
          % (n_card_diff, n_sub_diff))
    print('输出：%s' % out_path)
    return 0 if n_card_diff == 0 else 1


def cmd_metrics(rt, data_dir, daily, ps):
    print('== metrics（parse_settlement.selfscore 同一公式，真值=ICE 合约解析结算）==')
    ss = ps.selfscore(show=False)
    if not ss:
        print('!! selfscore 返回 None ⇒ 阻塞')
        return 1
    eq, peak, mdd = 1.0, 1.0, 0.0
    for x in ss['days']:
        eq *= 1 + x[7]
        peak = max(peak, eq)
        mdd = max(mdd, (peak - eq) / peak)
    got = {'mae': ss['mae'], 'rmse': ss['rmse'], 'cum': ss['cum'], 'maxdd': mdd}
    ok = True
    for k, t in TARGETS.items():
        good = abs(got[k] - t) < (5e-5 if k != 'rmse' else 5e-4)
        ok = ok and good
        print('  [%s] %-6s 重算 %.6f  目标 %.6f（官方收官表口径）'
              % ('PASS' if good else 'FAIL', k, got[k], t))
    print('  n=%d 天；MAE改进率 %+.2f%% / RMSE改进率 %+.2f%%（分母=守锚基线）'
          % (ss['n'], ss['imp_mae'] * 100, ss['imp_rmse'] * 100))
    print('  已知限制：Z 分/名次/总分依赖官方逐轮结算表（不随包分发），冷启动不可重算；')
    print('  本命令只重算不依赖官方表的四个绝对指标。')
    print('== metrics %s ==' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


def cmd_tests(rt, work_dir):
    print('== tests（逐个运行 test_*.py，子进程隔离）==')
    scr = os.path.join(rt, 'scripts')
    tests = sorted(n for n in os.listdir(scr) if n.startswith('test_') and n.endswith('.py'))
    log = os.path.join(work_dir, 'tests.log')
    n_pass = n_fail = n_skip = 0
    # 官方逐轮结算表按竞赛材料规则不随包分发 ⇒ 依赖它的测试在冷启动中无法执行，
    # 仅当失败输出明确指向该缺失目录时记 SKIP（附原因），其余失败一律记 FAIL。
    official_dir = os.path.join(rt, 'docs', '每日结算与指标排名')
    with open(log, 'w', encoding='utf-8') as lf:
        for n in tests:
            try:
                p = subprocess.run([sys.executable, os.path.join(scr, n)],
                                   capture_output=True, text=True, timeout=600, cwd=rt)
                rc, out, err = p.returncode, p.stdout, p.stderr
            except subprocess.TimeoutExpired:
                rc, out, err = -1, '', 'TIMEOUT 600s'
            lf.write('### %s exit=%d\n%s\n%s\n' % (n, rc, out, err))
            tail = (out or err).strip().splitlines()
            msg = tail[-1][:90] if tail else ''
            if rc != 0 and not os.path.isdir(official_dir) and \
                    '每日结算与指标排名' in (out + err):
                n_skip += 1
                print('  [SKIP] %s：依赖官方逐轮结算表（不随包分发），冷启动不可执行' % n)
                continue
            print('  [%s] %s exit=%d %s' % ('PASS' if rc == 0 else 'FAIL', n, rc, msg))
            n_pass += rc == 0
            n_fail += rc != 0
    print('== tests：%d PASS / %d FAIL / %d SKIP（全文日志 %s）==' % (n_pass, n_fail, n_skip, log))
    return 0 if n_fail == 0 else 1


def main():
    ap = argparse.ArgumentParser(description='复赛冷启动复现入口（--selftest/--reproduce/--metrics/--tests）')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--reproduce', action='store_true')
    ap.add_argument('--metrics', action='store_true')
    ap.add_argument('--tests', action='store_true')
    ap.add_argument('--data-dir', help='DataPack 的 final_data 目录')
    ap.add_argument('--code-dir', help='脚本目录（代码/ 或 scripts/）')
    ap.add_argument('--work-dir', default='_coldrun', help='运行时与输出目录（默认 ./_coldrun）')
    ap.add_argument('--out', help='--reproduce 的 CSV 输出路径')
    args = ap.parse_args()
    if not any([args.selftest, args.reproduce, args.metrics, args.tests]):
        ap.print_help()
        return 2
    cwd = os.getcwd()
    data_dir = find_dir(args.data_dir,
                        [os.path.join(cwd, 'final_data'),
                         os.path.join(cwd, 'data', 'final_data'),
                         os.path.join(cwd, 'data'),
                         os.path.join(HERE, 'final_data'),
                         os.path.join(HERE, 'data', 'final_data')], 'data')
    code_dir = find_dir(args.code_dir,
                        [os.path.join(cwd, '代码'), os.path.join(cwd, 'scripts'),
                         os.path.join(HERE, '代码'), os.path.join(HERE, 'scripts')], 'code')
    work_dir = os.path.abspath(args.work_dir)
    os.makedirs(work_dir, exist_ok=True)
    print('数据目录：%s\n代码目录：%s\n工作目录：%s' % (data_dir, code_dir, work_dir))
    rt, changed = build_runtime(code_dir, data_dir, work_dir, full=args.tests)
    if changed:
        print('运行时副本匿名化改写：%s（原件未动）' % '、'.join(changed))
    daily, ps = load_modules(rt)
    rc = 0
    if args.selftest:
        rc |= cmd_selftest(rt, data_dir, daily, ps)
    if args.reproduce:
        out = args.out or os.path.join(work_dir, 'reproduced_submissions.csv')
        rc |= cmd_reproduce(rt, data_dir, work_dir, daily, ps, os.path.abspath(out))
    if args.metrics:
        rc |= cmd_metrics(rt, data_dir, daily, ps)
    if args.tests:
        rc |= cmd_tests(rt, work_dir)
    return rc


if __name__ == '__main__':
    sys.exit(main())
