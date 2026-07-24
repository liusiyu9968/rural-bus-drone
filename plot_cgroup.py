#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_cgroup.py —— C 组算法组件消融可视化 (JORS 投稿级, 依据 绘图准则.md)。
读 data_<dir>/cgroup_result.json, 产出:
  fig_cgroup_pareto.{png,pdf} : 四配置 Pareto 前沿叠加(seed1) + Gurobi 精确前沿 (单栏)
  fig_cgroup_box.{png,pdf}    : HV / IGD 跨种子箱线图 (a)(b)                    (双栏)
用法: python plot_cgroup.py [data_m50]

设计: 论证本文算法【三个组件各自的贡献】。
  - Full(全组件)=本文蓝, 贴精确前沿;
  - C1-NoMILP(去MILP修复)=朱红, 前沿塌成极少点(杀手锏);
  - C2-SmallF(去大邻域F→4)=橙, HV/前沿显著降(看不到多列合并省无人机);
  - C3-NoWarm(去ε暖启动)=紫, 前沿密度降。
"""
import json, os, sys
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, AutoMinorLocator
import plot_style as S

S.apply_style()

DIR = sys.argv[1] if len(sys.argv) > 1 else "data_m50"
D = os.path.join(os.path.dirname(__file__), DIR)
res = json.load(open(os.path.join(D, "cgroup_result.json"), encoding="utf-8"))

# 配置固定样式(本文 Full 蓝色第一位; C1 朱红突出塌陷; C2/C3 边际)
CFG = {
    "Full":        dict(color=S.BLUE,      ls="-",           marker="o", label="Full (all components)"),
    "C1-NoMILP":   dict(color=S.VERMILION, ls="--",          marker="s", label="No MILP repair"),
    "C2-SmallF":   dict(color=S.ORANGE,    ls="-.",          marker="^", label="Small neighborhood ($F$=4)"),
    "C3-NoWarm":   dict(color=S.PURPLE,    ls=(0, (3, 1.5)), marker="D", label="No $\\varepsilon$ warm-start"),
}
ORDER = ["Full", "C1-NoMILP", "C2-SmallF", "C3-NoWarm"]

fronts = res["fronts_seed1"]
raw = res["raw"]

# ================= fig1: Pareto 前沿叠加 (单栏) =================
fig, ax = plt.subplots(figsize=(S.COL_1, 2.7))

# 精确前沿(仅小/中规模有 compare_exact_result.json; L100+ Gurobi 崩溃无精确解)
anc = res.get("anchors", {})
_ce_path = os.path.join(D, "compare_exact_result.json")
if anc.get("exact_front_pts", 0) and os.path.exists(_ce_path):
    ce = json.load(open(_ce_path, encoding="utf-8"))
    exf = sorted([(f1, f2) for _, f1, f2 in ce["eps_exact"] if f1 is not None])
    ax.step([p[0] for p in exf], [p[1] for p in exf], where="post",
            color=S.EXACT["color"], ls=S.EXACT["ls"], lw=1.0, alpha=0.9,
            label=S.EXACT["label"], zorder=1)
    ax.scatter([p[0] for p in exf], [p[1] for p in exf], color=S.EXACT["color"],
               marker=S.EXACT["marker"], s=26, lw=0.6, zorder=2)

# 各配置前沿(本文 Full 第一位)
for name in ORDER:
    fr = sorted(fronts.get(name, []))
    if not fr:
        continue
    st = CFG[name]
    is_full = (name == "Full")
    ax.step([p[0] for p in fr], [p[1] for p in fr], where="post",
            color=st["color"], ls=st["ls"], lw=1.5 if is_full else 1.2,
            alpha=0.85, zorder=4 if is_full else 3)
    ax.scatter([p[0] for p in fr], [p[1] for p in fr], color=st["color"],
               marker=st["marker"], s=22 if is_full else 18,
               edgecolor="white", linewidth=0.3, zorder=5 if is_full else 3,
               label=st["label"])

ax.set_xlabel("Total cost $f_1$")
ax.set_ylabel("Service loss $f_2$")
ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
ax.yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
ax.xaxis.set_minor_locator(AutoMinorLocator(2))
ax.yaxis.set_minor_locator(AutoMinorLocator(2))
ax.tick_params(which="minor", length=2.0, width=0.5)
ax.tick_params(which="major", length=3.5)
handles, labels = ax.get_legend_handles_labels()
pref = [CFG[n]["label"] for n in ORDER] + [S.EXACT["label"]]
idx = sorted(range(len(labels)), key=lambda i: pref.index(labels[i]) if labels[i] in pref else 99)
ax.legend([handles[i] for i in idx], [labels[i] for i in idx],
          loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=2,
          handlelength=2.0, columnspacing=1.2, borderaxespad=0.0)
fig.tight_layout()
S.save_fig(fig, os.path.join(D, "fig_cgroup_pareto"))
plt.close(fig)

# ================= fig2: HV / IGD / 前沿基数 箱线 (双栏, 3 子图) =================
# 三指标各凸显一个机制的必要性: HV/IGD 突出 C1(塌陷)+C2(去大邻域); n_nd 突出 C3(去暖启动→前沿变稀)
fig, axes = plt.subplots(1, 3, figsize=(S.COL_2, 2.9))
box_colors = [CFG[n]["color"] for n in ORDER]

for ax, key, ylab, panel in [(axes[0], "hv", "Hypervolume (HV)", "(a)"),
                             (axes[1], "igd", "IGD", "(b)"),
                             (axes[2], "n_nd", "Non-dominated points", "(c)")]:
    data = [[r[key] for r in raw[n] if r.get(key) is not None] for n in ORDER]
    # showfliers=False: 不单独标离群点; 改为下方叠加【全部种子散点】(小样本更透明,视觉统一)
    bp = ax.boxplot(data, patch_artist=True, widths=0.6, showfliers=False,
                    medianprops=dict(color=S.BLACK, linewidth=1.0),
                    whiskerprops=dict(linewidth=0.8),
                    capprops=dict(linewidth=0.8))
    for patch, c in zip(bp["boxes"], box_colors):
        patch.set_facecolor(c); patch.set_alpha(0.45); patch.set_edgecolor(c); patch.set_linewidth(0.8)
    # 叠加每个种子的点(确定性水平抖动: 按点序在 ±0.16 内均匀展开, 无随机)
    for xi, (vals, c) in enumerate(zip(data, box_colors), start=1):
        m = len(vals)
        offs = [0.0] if m <= 1 else [(-0.16 + 0.32 * j / (m - 1)) for j in range(m)]
        ax.scatter([xi + o for o in offs], vals, s=9, facecolor=c, edgecolor="white",
                   linewidth=0.3, alpha=0.9, zorder=5)
    ax.set_xticks(range(1, len(ORDER) + 1))
    # 统一横轴标签
    XLAB_MAP = {"Full": "Full", "C1-NoMILP": "Greedy", "C2-SmallF": "Small-F", "C3-NoWarm": "Cold-start"}
    xlabs = [XLAB_MAP[n] for n in ORDER]
    ax.set_xticklabels(xlabs, rotation=20, ha="right")
    ax.set_ylabel(ylab)
    ax.grid(axis="x", visible=False)
    ax.text(-0.16, 1.02, panel, transform=ax.transAxes,
            fontsize=10, fontweight="bold", va="bottom", ha="left")

fig.tight_layout()
S.save_fig(fig, os.path.join(D, "fig_cgroup_box"))
plt.close(fig)

print("done: %s (%d seeds, %.0fs budget)" % (DIR, len(res["seeds"]), res["budget_s"]))
