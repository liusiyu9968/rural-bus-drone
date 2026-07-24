#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_ablation_dims.py —— M 组机制必要性的多维物理量图 (JORS §7.1, 主战场 M50)。
读 ablation_dims_result.json, 出三张投稿级图(沿用 plot_style):
  图1 fig_ablation_capability: 能力型机制去除后的"备用车依赖"主证据(双栏双子图)
      (a) 备用车成本 + 退备用客户数(双轴条形); (b) 机队构成堆叠条(K1/K2/K3+备用)。
      叙事: 去双向/反向/复用 -> 全退备用(50村,f1=3750); 去异质/异站 -> 备用成本升+机队坍缩。
  图2 fig_ablation_capacity_heat: 容量型机制的逐区段超载热力图(双栏双子图)
      (a) M-3 去搭载位 -> 搭载位利用率(峰值267%); (b) M-2 去货运容量 -> 货运利用率(峰值177%)。
      行=班次腿, 列=班次(时序), 颜色=利用率, >100%=物理超载(红)。
      叙事: 忽略容量约束成本几乎不变(0.7-3.2%)但方案落地即崩(严重超载)。
  图3 fig_ablation_reuse: M-9 去多轮复用的机队规模暴增(单栏)
      min-f2 端: 完整模型 12 架 vs 去复用 15 架, 说明复用直接省固定成本。
论文体现机制: 能力型 M-6/M-8/M-9/M-4a/M-7; 容量型 M-1/M-2/M-3。(M-4b 不体现)
用法: python plot_ablation_dims.py
"""
import io, sys, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
import plot_style as S

S.apply_style()

# 本图局部配色(仅本脚本, 不改全局 plot_style): 降低橘色饱和度, 两张图统一。
# 暖色 = 告警/退备用/超载; 冷色 = 正常/容量内。
WARM = "#C57B54"   # 柔和陶土色, 替代过饱和的 S.VERMILION(#D55E00)
COOL = "#4C72B0"   # 柔和蓝, 与暖色平衡(替代 fig2 内的 S.BLUE)

R = json.load(open(os.path.join(os.path.dirname(__file__), "ablation_dims_result.json"),
                   encoding="utf-8"))
CR = R["capability"]["rows"]
FD = R["fidelity"]

# 能力型展示顺序(论文体现的5个 + 基准), 英文标签
CAP_SHOW = [
    ("baseline",   "Full model"),
    ("M4a_onlyK2", "No heterogeneity"),
    ("M7_samest",  "No cross-station"),
    ("M9_noreuse", "No reuse"),
    ("M6_nobidir", "No bidirectional"),
    ("M8_norev",   "No reverse trip"),
]
FLEET_COLORS = {"K1": S.SKYBLUE, "K2": S.BLUE, "K3": S.GREEN, "backup": S.VERMILION}


def _minf1(key):
    v = CR[key]
    if not v.get("feasible", True):
        return None
    return v["minf1"]


def fig1_capability():
    labs = [lab for _, lab in CAP_SHOW]
    backup_cost = []; n_bk = []; fleet = []
    for key, _ in CAP_SHOW:
        e = _minf1(key)
        if e is None:   # 理论上 baseline 之外都 feasible(全备用也 feasible)
            backup_cost.append(0); n_bk.append(0); fleet.append({}); continue
        backup_cost.append(e["f1_comp"]["backup"])
        n_bk.append(e["n_backup"])
        fleet.append(e["ops"]["nk"])

    # 单图: 备用车成本(柱,左轴) + 退备用客户数(点,右轴)。机队构成并入表格,不再画堆叠柱。
    fig, axa = plt.subplots(figsize=(S.COL_1 * 1.35, 3.1))
    x = np.arange(len(labs))
    axa.bar(x, backup_cost, width=0.6, color=WARM, edgecolor="white", zorder=3,
            label="Backup cost")
    axa.set_ylabel("Backup vehicle cost", color=WARM)
    axa.tick_params(axis="y", colors=WARM)
    axa.set_xticks(x); axa.set_xticklabels(labs, rotation=30, ha="right", fontsize=7.0)
    axa.set_title("Backup dependence when a mechanism is removed", fontsize=8.5)
    axa.grid(True, axis="y"); axa.set_axisbelow(True)
    ax2 = axa.twinx()
    ax2.plot(x, n_bk, ls="none", marker="D", ms=6.5, mfc=S.BLACK, mec="white", mew=0.8, zorder=5)
    ax2.set_ylabel("Customers served by backup", color=S.BLACK)
    ax2.set_ylim(0, max(n_bk) * 1.25 + 1)
    for xi, n in zip(x, n_bk):
        ax2.text(xi, n + max(n_bk) * 0.04, str(n), ha="center", va="bottom",
                 fontsize=6.6, color=S.BLACK)
    # 图例说明双量含义
    handles = [Patch(fc=WARM, ec="white", label="Backup cost (left)"),
               Line2D([0], [0], ls="none", marker="D", ms=6, mfc=S.BLACK, mec="white",
                      label="Customers to backup (right)")]
    axa.legend(handles=handles, loc="upper left", fontsize=6.6, framealpha=0,
               handlelength=1.2, borderaxespad=0.3)

    fig.tight_layout()
    S.save_fig(fig, "fig_ablation_capability")
    plt.close(fig)


def fleet_table():
    """机队构成 + 备用依赖表格(min-f1端), 输出 Markdown + LaTeX 供论文正文/附录。"""
    rows = []
    for key, lab in CAP_SHOW:
        e = _minf1(key)
        if e is None:
            rows.append((lab, 0, 0, 0, 0, 0, 0)); continue
        nk = e["ops"]["nk"]
        k1, k2, k3 = nk.get("K1", 0), nk.get("K2", 0), nk.get("K3", 0)
        tot = k1 + k2 + k3
        rows.append((lab, k1, k2, k3, tot, e["n_backup"], e["f1_comp"]["backup"]))
    # Markdown
    md = ["| Scenario | K1 | K2 | K3 | Drones | Backup veh. | Backup cost |",
          "|---|---|---|---|---|---|---|"]
    for lab, k1, k2, k3, tot, nb, bc in rows:
        c = lambda v: "–" if v == 0 else str(int(v))
        md.append("| %s | %s | %s | %s | %s | %d | %.0f |" %
                  (lab, c(k1), c(k2), c(k3), c(tot), nb, bc))
    md_txt = "\n".join(md)
    # LaTeX
    tex = [r"\begin{tabular}{lcccccc}", r"\hline",
           r"Scenario & $K_1$ & $K_2$ & $K_3$ & Drones & Backup veh. & Backup cost \\", r"\hline"]
    for lab, k1, k2, k3, tot, nb, bc in rows:
        c = lambda v: "--" if v == 0 else str(int(v))
        tex.append("%s & %s & %s & %s & %s & %d & %.0f \\\\" %
                   (lab, c(k1), c(k2), c(k3), c(tot), nb, bc))
    tex += [r"\hline", r"\end{tabular}"]
    tex_txt = "\n".join(tex)
    with open("fleet_table.md", "w", encoding="utf-8") as f:
        f.write(md_txt + "\n")
    with open("fleet_table.tex", "w", encoding="utf-8") as f:
        f.write(tex_txt + "\n")
    print("\n机队构成表 (min-f1 端):\n"); print(md_txt)
    print("\n已保存 fleet_table.md / fleet_table.tex")


def fig2_capacity_bars():
    """容量型: 散点图，横轴=区段排名，纵轴=利用率，超载红色实心/正常蓝色空心。
    证"忽略约束→物理不可执行的超载"。"""
    su = [v for v in FD["M3_noslot"]["ablated_util"]["slot_util"].values() if v > 1e-9]
    cu = [v for v in FD["M2_nocap"]["ablated_util"]["cargo_util"].values() if v > 1e-9]
    su.sort(reverse=True); cu.sort(reverse=True)

    fig, (axa, axb) = plt.subplots(1, 2, figsize=(S.COL_2, 3.0))

    def draw(ax, vals, title, ymax):
        n = len(vals)
        ranks = np.arange(1, n + 1)          # 1-based rank
        util  = [v * 100 for v in vals]
        over  = [v > 1.0 + 1e-6 for v in vals]
        n_over = sum(over)

        # 超载点：暖色实心；正常点：冷色空心
        ax.scatter([r for r, o in zip(ranks, over) if not o],
                   [u for u, o in zip(util,  over) if not o],
                   s=22, color=COOL, edgecolors=COOL,
                   linewidths=0.6, zorder=3, label="within capacity")
        ax.scatter([r for r, o in zip(ranks, over) if o],
                   [u for u, o in zip(util,  over) if o],
                   s=28, color=WARM, edgecolors=WARM,
                   linewidths=0.6, zorder=4, label="overloaded (>100%)")

        ax.axhline(100, color=S.BLACK, ls="--", lw=1.0, zorder=2,
                   label="100% capacity")
        ax.set_xlim(0, n + 1)
        ax.set_ylim(0, ymax)
        ax.set_xlabel("Segment rank (1 = most loaded)")
        ax.set_ylabel("Utilization (%)")
        ax.set_title(title, fontsize=8.5)
        ax.grid(True, axis="y", alpha=0.4); ax.set_axisbelow(True)
        # x 刻度：每5个一个
        step = 5
        ticks = list(range(1, n + 1, step))
        if n not in ticks:
            ticks.append(n)
        ax.set_xticks(ticks)
        # 标注摘要
        ax.text(0.97, 0.97, "%d/%d overloaded\npeak %.0f%%" %
                (n_over, n, vals[0] * 100),
                transform=ax.transAxes, ha="right", va="top", fontsize=6.6,
                bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=S.GRAY, lw=0.5, alpha=0.9))

    draw(axa, su, "(a) No drone slots (slot capacity)", 300)
    draw(axb, cu, "(b) No cargo capacity", 200)

    from matplotlib.lines import Line2D
    handles = [
        Line2D([0], [0], ls="none", marker="o", ms=5, color=WARM,
               label="overloaded (>100%)"),
        Line2D([0], [0], ls="none", marker="o", ms=5, color=COOL,
               label="within capacity"),
        Line2D([0], [0], color=S.BLACK, ls="--", lw=1.0, label="100% capacity"),
    ]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 1.0),
               ncol=3, fontsize=6.8, framealpha=0, borderaxespad=0.0)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    S.save_fig(fig, "fig_ablation_capacity_heat")
    plt.close(fig)


def fig3_reuse():
    # min-f2 端(min-f1 去复用全备用, 用 f2 端展示机队暴增)
    base = CR["baseline"]["minf2"]["ops"]["nk"]
    m9 = CR["M9_noreuse"]["minf2"]["ops"]["nk"]
    labs = ["Full model\n(with reuse)", "No reuse"]
    data = [base, m9]
    fig, ax = plt.subplots(figsize=(S.COL_1, 2.9))
    x = np.arange(2)
    for i, nk in enumerate(data):
        bottom = 0
        for kt in ["K1", "K2", "K3"]:
            h = nk.get(kt, 0)
            if h > 0:
                ax.bar(i, h, bottom=bottom, width=0.5, color=FLEET_COLORS[kt],
                       edgecolor="white", zorder=3)
                bottom += h
        ax.text(i, bottom + 0.3, "%d drones" % int(round(bottom)), ha="center",
                va="bottom", fontsize=7.5, fontweight="bold")
    ax.set_xticks(x); ax.set_xticklabels(labs, fontsize=8)
    ax.set_ylabel("Drone fleet size (min-$f_2$)")
    ax.set_title("Multi-trip reuse value", fontsize=8.5)
    ax.grid(True, axis="y"); ax.set_axisbelow(True)
    ax.set_ylim(0, max(sum(d.values()) for d in data) * 1.2)
    handles = [Patch(fc=FLEET_COLORS[k], ec="white", label=k) for k in ["K1", "K2", "K3"]]
    ax.legend(handles=handles, loc="upper left", fontsize=7, framealpha=0, handlelength=1.2)
    fig.tight_layout()
    S.save_fig(fig, "fig_ablation_reuse")
    plt.close(fig)


def main():
    fig1_capability()
    fleet_table()
    fig2_capacity_bars()
    fig3_reuse()


if __name__ == "__main__":
    main()
