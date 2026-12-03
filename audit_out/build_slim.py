# -*- coding: utf-8 -*-
"""第三阶段·独立精简版装配器。**不修改 build_report.py / report_facts.py 本体**。

做法：import build_report as br，monkeypatch 其模块级常量 SEC/OUT_DIR/FACTS 指向独立目录
`docs/报告/精简版/`，再调 br.build() 复用 substitute_facts/HTML/soffice/fit/style 全链。
facts.json 由 report_facts.build() 现算后写入精简版目录（**不写原件 facts.json**），保数字同源
且 facts_drift() 必 CLEAN（刚生成即比对）。figures 用符号链接指向原件真图，不复制不改动。

用法：
  python3 audit_out/build_slim.py --prepare        # 建骨架 + 逐字复制原件 sections 作基线 + 现算 facts + 链接 figures
  python3 audit_out/build_slim.py --build --no-docx # 仅 HTML（快速校验占位符/缺图/装配缺陷）
  python3 audit_out/build_slim.py --build           # 全链 HTML→DOCX→fit→style→TOC
基线建立后，在精简版 sections/ 内执行精简；原件 docs/报告/sections/ 全程零改动。
"""
import os, sys, json, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
ORIG_REPORT = os.path.join(ROOT, 'docs', '报告')
ORIG_SEC = os.path.join(ORIG_REPORT, 'sections')
ORIG_FIG = os.path.join(ORIG_REPORT, 'figures')
SLIM = os.path.join(ORIG_REPORT, '精简版')
SLIM_SEC = os.path.join(SLIM, 'sections')
SLIM_FIG = os.path.join(SLIM, 'figures')
SLIM_FACTS = os.path.join(SLIM, 'facts.json')

sys.path.insert(0, SCRIPTS)


def prepare():
    os.makedirs(SLIM_SEC, exist_ok=True)
    # figures 符号链接（指向原件真图；不复制、不改动并发会话文件）
    if not os.path.exists(SLIM_FIG):
        os.symlink(os.path.relpath(ORIG_FIG, SLIM), SLIM_FIG)   # ../figures
    # 逐字复制原件 sections 作基线（已有则不覆盖，保护已执行的精简）
    copied = 0
    for f in sorted(os.listdir(ORIG_SEC)):
        if not f.endswith('.md'):
            continue
        dst = os.path.join(SLIM_SEC, f)
        if not os.path.exists(dst):
            shutil.copyfile(os.path.join(ORIG_SEC, f), dst)
            copied += 1
    # 现算事实源写入精简版（不写原件）
    import report_facts as rf
    facts = rf.build()
    with open(SLIM_FACTS, 'w', encoding='utf-8') as fh:
        json.dump(facts, fh, ensure_ascii=False, indent=1)
    print('prepare：精简版目录 %s' % SLIM)
    print('  sections 基线复制 %d 支（已存在的保留不动）；figures → %s' % (copied, os.readlink(SLIM_FIG)))
    print('  facts.json 现算写入（py_files=%s, score_days=%s, 不写原件）'
          % (facts.get('code', {}).get('py_files'), facts.get('official', {}).get('score_days')))


def build(no_docx=False):
    import build_report as br
    br.SEC = SLIM_SEC
    br.OUT_DIR = SLIM
    br.FACTS = SLIM_FACTS
    sys.argv = ['build_slim.py'] + (['--no-docx'] if no_docx else [])
    print('build：SEC=%s\n      OUT_DIR=%s\n      FACTS=%s' % (br.SEC, br.OUT_DIR, br.FACTS))
    rc = br.build()
    print('build rc=%d' % rc)
    return rc


if __name__ == '__main__':
    args = sys.argv[1:]
    if '--prepare' in args:
        prepare()
    if '--build' in args or '--prepare' not in args:
        sys.exit(build(no_docx='--no-docx' in args))