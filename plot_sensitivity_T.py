#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
T组 阈值敏感性作图 —— 论证四个关键参数取值的【合理性】。
读 data_case/sensitivity_T_result.json,出 2x2 双栏图(JORS风格)。
每面板: x=参数档位; 左轴柱=无人机服务村数(结构可行性); 右轴线=最优时效 min f2(解质量);
        基准档标星+竖虚线; 面板内附合理性判词。
说明: HV 对 alpha/backup 会误导(低需求/低成本使前沿左移,非设计更优),故不作主曲线,仅存于结果JSON备表。
输出: Fig_sensitivity_T.pdf / .png(600dpi) —— 论文 §7.2。
"""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE = os.path.dirname(os.path.abspath(__file__))
RES = json.load(open(os.path.join(HERE, "data_case", "sensitivity_T_result.json"), encoding="utf-8"))

# ---------- JORS 风格 ----------
plt.rcParams.update({
    "font.family": "Arial",
    "font.size": 8,
    "axes.linewidth": 0.8,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
    "pdf.fonttype": 42, "ps.fonttype": 42,   # 字体可编辑嵌入
})
BLUE   = "#0072B2"   # 无人机服务村数(柱)
VERM   = "#C57B54"   # 目标指标(柱) —— 柔和陶土色, 与 §5.2 消融图统一(原 #D55E00 饱和度过高)
GRAY   = "#666666"
GRID   = "#E5E5E5"
STAR   = "#000000"

N_CUST = 18  # 总客户数

# 面板顺序 + 合理性判词(基于实证结果)
# mode: "range" = 左柱取前沿最大无人机服务村数(可达范围)+右线取min f2(a/b/c,论证设计取值落在拐点);
#       "econ"  = 左柱取经济端(min-f1点)无人机服务村数+右线取经济端成本min f1(d,论证对外生备用车价的盈亏平衡)。
PANELS = [
    ("alpha",  "(a)", r"Drone share of flower agri-output $\alpha$",
     "Freight peaks at 0.25 with\nfull coverage; above it,\nloads exceed K3 -> collapse", "num",
     (0.965, 0.60, "right", "top"), "range"),
    ("Hbar",   "(b)", r"Drone slots per segment $\bar{H}$",
     "K3 needs 3 slots: load\njumps 0->max at 3, flat\nabove -> minimal-sufficient", "int",
     (0.035, 0.60, "left", "top"), "range"),
    ("K3pay",  "(c)", "K3 payload capacity (kg)",
     "Full load at 30 kg; <30\nstarves sources, >30 no\ngain -> knee, matches UAV", "int",
     (0.035, 0.60, "left", "top"), "range"),
    ("backup", "(d)", r"Backup-vehicle cost multiplier",
     "Drones span frontier for\ncost >= baseline; <0.75x\nvans take min-cost end", "mult",
     (0.035, 0.965, "left", "top"), "econ"),
]

def fmt_level(v, kind):
    if kind == "int":  return "%d" % v
    if kind == "mult": return u"%g×" % v
    return "%g" % v

fig, axes = plt.subplots(2, 2, figsize=(6.70, 4.9))
axes = axes.ravel()

def econ_end(L):
    """经济端(min-f1)那一点: pareto 已按 f1 升序,第0点即 min-f1;取其无人机村数与 f1"""
    if not L["feasible"] or not L["pareto"]:
        return 0, None
    f1s = [p[0] for p in L["pareto"]]
    i0 = f1s.index(min(f1s))
    return L["n_drone_vill"][i0], L["pareto"][i0][0]

for ax, (pkey, tag, xlabel, verdict, kind, vpos, mode) in zip(axes, PANELS):
    P = RES["params"][pkey]
    levels = P["levels"]
    base = P["base"]
    xs = list(range(len(levels)))
    xticklab = [fmt_level(L["level"], kind) for L in levels]
    base_idx = next(i for i, L in enumerate(levels) if L["level"] == base)

    if mode == "econ":
        # (d) 备用车成本: 外生市场价,非设计变量 → 论盈亏平衡而非"取值最优"
        # 左轴柱 = 经济端(min-f1)无人机村数(显示廉价备用车对无人机的挤出)
        # 右轴线 = 经济端成本 min f1(随备用价上升)
        dcov = [econ_end(L)[0] for L in levels]
        rline = [econ_end(L)[1] for L in levels]
        left_lab = "Drone villages, min-cost end"
        right_lab = r"Min-cost-end $f_1$"
    else:
        # (a)(b)(c) 设计变量: 论基准落在拐点/平台起点
        # 左轴柱 = 服务端无人机服务村数(可达范围); 右轴线 = 服务端无人机实际承运货量(kg)
        #   —— 承运量在基准处取峰值(a)/达平台(b,c),与柱协同,且不产生"更低更好"假信号
        dcov = [L.get("n_drone_srv", 0) if L["feasible"] else 0 for L in levels]
        rline = [L.get("load_srv", 0.0) if L["feasible"] else None for L in levels]
        left_lab = "Drone-served villages"
        right_lab = "Drone-delivered load (kg)"

    # 基准竖虚线
    ax.axvline(base_idx, color=GRAY, lw=0.8, ls=(0, (4, 3)), zorder=1)

    # 左轴: 右轴指标(柱) —— 承运货量/经济端成本
    rvals = [y if y is not None else 0.0 for y in rline]
    ax.bar(xs, rvals, width=0.62, color=VERM, alpha=0.80, zorder=2,
           edgecolor="white", linewidth=0.4)
    yf = [y for y in rline if y is not None]
    ax.set_ylim(0, max(yf) * 1.18 + 1)
    ax.set_ylabel(right_lab, color=VERM)
    ax.tick_params(axis="y", colors=VERM)
    ax.set_xticks(xs); ax.set_xticklabels(xticklab)
    ax.set_xlabel(xlabel)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color=GRID, lw=0.4)

    # 右轴: 无人机服务村数(折线)
    ax2 = ax.twinx()
    ax2.plot(xs, dcov, color=BLUE, lw=1.5, marker="o", ms=4.5, zorder=3,
             markerfacecolor=BLUE, markeredgecolor="white", markeredgewidth=0.5)
    ax2.set_ylabel(left_lab, color=BLUE)
    ax2.tick_params(axis="y", colors=BLUE)
    ax2.set_ylim(0, N_CUST + 1)
    ax2.set_yticks([0, 6, 12, 18])

    # 基准档标星(村数折线上)
    ax2.plot(base_idx, dcov[base_idx], marker="*", ms=13, color=STAR,
             markerfacecolor="none", markeredgewidth=1.2, zorder=5)

    # 面板编号(合理性判词已移至论文 caption,不在图内标注以免遮挡数据)
    ax.text(-0.02, 1.06, tag, transform=ax.transAxes, fontsize=10,
            fontweight="bold", va="bottom", ha="left")

# 统一图例(图外上方)
handles = [
    Patch(facecolor=VERM, alpha=0.80, label="Objective metric (left bars, see label)"),
    Line2D([0], [0], color=BLUE, lw=1.5, marker="o", ms=4.5,
           label="Drone-served villages (right axis)"),
    Line2D([0], [0], color=STAR, lw=0, marker="*", ms=13, markerfacecolor="none",
           markeredgewidth=1.2, label="Baseline (adopted value)"),
]
fig.legend(handles=handles, loc="upper center", ncol=3, frameon=False,
           bbox_to_anchor=(0.5, 1.005), handletextpad=0.4, columnspacing=1.3)

fig.tight_layout(rect=(0, 0, 1, 0.95))
fig.subplots_adjust(hspace=0.42, wspace=0.42)

for ext, dpi in (("pdf", None), ("png", 600)):
    fig.savefig(os.path.join(HERE, "Fig_sensitivity_T.%s" % ext),
                dpi=dpi, bbox_inches="tight")
print("已输出 Fig_sensitivity_T.pdf / .png")
