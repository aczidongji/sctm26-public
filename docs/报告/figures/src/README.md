# 图表源文件与复现

现行图表统一使用 **Academic Blue** 视觉系统。共享配置位于：

`scripts/academic_blue_theme.py`

设计说明位于：

`docs/报告/记录/视觉设计哲学_学术蓝_20261112.md`

## 输出规则

- 所有图按报告最终插入宽度 **14.0 cm** 设计。
- 每张图同时输出：
  - SVG：`docs/报告/figures/src/<name>.svg`，正式可编辑交付件。
  - PNG：`docs/报告/figures/<name>.png`，300 DPI 预览与 DOCX 嵌入件。
- 图内文字最小为 9 pt；中文、英文、数字和数学符号使用统一字体栈：
  - 中文：Noto Sans CJK SC（思源黑体同源）。
  - 英文与数字：Liberation Sans（Arial 兼容替代）。
  - 数学符号：STIXGeneral（STIX 兼容替代）。
- 背景为不透明白色；颜色限定在 Academic Blue 单色系。
- `fig3-04` 至 `fig3-11` 不在图内放标题，标题只使用图下方居中的报告图注。

## 生成命令

```bash
# 主数据图
python3 scripts/make_figures.py --check

# 图 2-1、2-3，以及附录备用的数据图
python3 scripts/make_p0_figures.py

# 图 3-7、3-8，以及附录备用的比较图
python3 scripts/make_p1_figures.py

# 图 1-1、2-2、2-4、4-2；以及附录备用的流程图
python3 scripts/make_flow_figures.py

# 图 3-4、3-5、3-6、3-9、3-10、3-11
python3 scripts/make_review_figures_signal_cartography.py

# 图 4-1
python3 scripts/make_daily_loop.py
```

## 上下留白裁切

裁边参数统一保存在 `scripts/academic_blue_theme.py::VERTICAL_CROPS`。生成图时，
统一保存函数会同步裁切 PNG 并修改 SVG 的 `height/viewBox`。若只是对已恢复的终稿
PNG/SVG 执行裁边，不重新运行绘图脚本：

```bash
python3 scripts/crop_figure_vertical_margins.py \
  --figures-dir "docs/报告/figures"
```

该命令只删除已登记的上下纯白边，不缩放、不重采样、不横裁。PNG 使用无损编码，
裁边前后保留的像素逐点一致；脚本幂等，对已裁边文件会跳过。

**终稿保护规则：**图 3-6、3-7、3-10 的正式 PNG/SVG 是从终稿备份恢复后再裁边。
重跑绘图脚本只用于验证代码，不得在未核对终稿差异的情况下直接覆盖正式资产。

## 历史文件

重构前的 PNG 位于：

`docs/报告/figures/archive_pre_academic_blue_20261112/`

重构前的 SVG 位于：

`docs/报告/figures/src/archive_pre_academic_blue_20261112/`

旧版 `score_decoupling.png` 不在当前第 1–5 章使用，已随旧图一并保存在上述归档目录中。
