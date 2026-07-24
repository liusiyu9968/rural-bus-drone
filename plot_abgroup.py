#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_abgroup.py —— A 组算法对比可视化 (JORS 投稿级, 依据 绘图准则.md)。
读 data_<dir>/abgroup_result.json, 产出:
  fig_abgroup_pareto.{png,pdf}  : 四算法 Pareto 前沿叠加(seed1) + Gurobi 精确前沿  (单栏)
  fig_abgroup_box.{png,pdf}     : HV / IGD 跨种子箱线图 (a)(b)               (双栏)
用法: python plot_abgroup.py [data_m50]

Pareto 图 caption 建议(供论文引用):
  "Pareto fronts on instance M50 (seed 1). MOEA/D-ALNS recovers 39 non-dominated
   solutions closely tracking the exact front, whereas the real-coded EA baselines
   (SMS-EMOA, NSGA-III) converge to only 5-7 non-dominated points under the same
   wall-clock budget: they evaluate 300+ distinct feasible solutions but the
   priority-key decoding collapses most of them into a dominated cluster."
"""
import json, os, sys
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, AutoMinorLocator
import plot_style as S

S.apply_style()

DIR = sys.argv[1] if len(sys.argv) > 1 else "data_m50"
D = os.path.join(os.path.dirname(__file__), DIR)
res = json.load(open(os.path.join(D, "abgroup_result.json"), encoding="utf-8"))

fronts_raw = res["fronts_seed1"]
# 内部名 -> 展示名
fronts = {S.NAME_MAP.get(k, k): v for k, v in fronts_raw.items()}
raw = {S.NAME_MAP.get(k, k): v for k, v in res["raw"].items()}

# ================= fig1: Pareto 前沿叠加 (单栏) =================
fig, ax = plt.subplots(figsize=(S.COL_1, 2.7))

# 精确前沿
anc = res["anchors"]
if anc.get("exact_front_pts", 0):
    ce = json.load(open(os.path.join(D, "compare_exact_result.json"), encoding="utf-8"))
    exf = sorted([(f1, f2) for _, f1, f2 in ce["eps_exact"] if f1 is not None])
    ax.step([p[0] for p in exf], [p[1] for p in exf], where="post",
            color=S.EXACT["color"], ls=S.EXACT["ls"], lw=1.0, alpha=0.9,
            label=S.EXACT["label"], zorder=1)
    ax.scatter([p[0] for p in exf], [p[1] for p in exf], color=S.EXACT["color"],
               marker=S.EXACT["marker"], s=26, lw=0.6, zorder=2)

# 各算法前沿 (图例顺序: 本文算法第一位)
for name in S.ORDER:
    fr = sorted(fronts.get(name, []))
    if not fr:
        continue
    st = S.ALGO[name]
    is_ours = (name == "MOEA/D-ALNS")
    ax.step([p[0] for p in fr], [p[1] for p in fr], where="post",
            color=st["color"], ls=st["ls"], lw=1.5 if is_ours else 1.2,
            alpha=0.85, zorder=4 if is_ours else 3)
    ax.scatter([p[0] for p in fr], [p[1] for p in fr], color=st["color"],
               marker=st["marker"], s=22 if is_ours else 18,
               edgecolor="white", linewidth=0.3, zorder=5 if is_ours else 3,
               label=st["label"])

ax.set_xlabel("Total cost $f_1$")
ax.set_ylabel("Service loss $f_2$")
# 刻度: 主刻度加密(默认自动只给 2~3 条), 并加副刻度提升可读性
ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
ax.yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
ax.xaxis.set_minor_locator(AutoMinorLocator(2))
ax.yaxis.set_minor_locator(AutoMinorLocator(2))
ax.tick_params(which="minor", length=2.0, width=0.5)
ax.tick_params(which="major", length=3.5)
# 图例放图外底部(横排), 不遮挡数据
handles, labels = ax.get_legend_handles_labels()
# 让 MOEA/D-ALNS 在最前, Gurobi 在最后
pref = S.ORDER + ["Gurobi (exact)"]
idx = sorted(range(len(labels)), key=lambda i: pref.index(labels[i]) if labels[i] in pref else 99)
ax.legend([handles[i] for i in idx], [labels[i] for i in idx],
          loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=3,
          handlelength=2.0, columnspacing=1.2, borderaxespad=0.0)
fig.tight_layout()
S.save_fig(fig, os.path.join(D, "fig_abgroup_pareto"))
plt.close(fig)

# ================= fig2: HV / IGD 箱线 (双栏, 2 子图) =================
fig, axes = plt.subplots(1, 2, figsize=(S.COL_2, 3.0))
box_order = S.ORDER   # 本文算法第一
box_colors = [S.ALGO[n]["color"] for n in box_order]

for ax, key, ylab, panel in [(axes[0], "hv", "Hypervolume (HV)", "(a)"),
                             (axes[1], "igd", "IGD", "(b)")]:
    data = [[r[key] for r in raw[n] if r[key] is not None] for n in box_order]
    bp = ax.boxplot(data, patch_artist=True, widths=0.6,
                    medianprops=dict(color=S.BLACK, linewidth=1.0),
                    whiskerprops=dict(linewidth=0.8),
                    capprops=dict(linewidth=0.8),
                    flierprops=dict(marker="o", markersize=3,
                                    markerfacecolor=S.GRAY, markeredgecolor="none", alpha=0.6))
    for patch, c in zip(bp["boxes"], box_colors):
        patch.set_facecolor(c); patch.set_alpha(0.55); patch.set_edgecolor(c); patch.set_linewidth(0.8)
    ax.set_xticks(range(1, len(box_order) + 1))
    ax.set_xticklabels(box_order, rotation=20, ha="right")
    ax.set_ylabel(ylab)
    ax.grid(axis="x", visible=False)
    ax.text(-0.16, 1.02, panel, transform=ax.transAxes,
            fontsize=10, fontweight="bold", va="bottom", ha="left")

fig.tight_layout()
S.save_fig(fig, os.path.join(D, "fig_abgroup_box"))
plt.close(fig)

print("done: %s (%d seeds, %.0fs budget)" % (DIR, len(res["seeds"]), res["budget_s"]))
