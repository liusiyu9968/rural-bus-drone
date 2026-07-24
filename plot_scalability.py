#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_scalability.py —— A 组跨规模可扩展性图 (双子图并排, JORS 投稿级)。
读 data_{s30,m50,l100}/abgroup_result.json, 产出单张双栏双子图:
  (a) HV ratio (%)  线性轴   —— 越高越好, 精确前沿=100% 参照线
  (b) IGD           对数轴   —— 越低越好
横轴 = 实例规模 (n=30/50/100); 四算法各一条曲线, 颜色=算法(Okabe-Ito, 本文Blue)。
拆成两子图使每个指标独占纵轴, 本文算法 vs 基线的差距一眼可辨:
  (a) 本文贴 100% 顶线且平稳, 基线随规模下滑、L100 处崩到近 0;
  (b) 本文贴底(IGD≈0), 基线逐级抬高。
承载: A-2(优于基线跨规模) + A-3(可扩展性)。
用法: python plot_scalability.py
"""
import io, sys, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import plot_style as S

S.apply_style()

SCALES = [("data_s30", "S30\n(n=30)", 30),
          ("data_m50", "M50\n(n=50)", 50),
          ("data_l100", "L100\n(n=100)", 100)]
# 内部名 -> 准则展示名; 顺序本文第一
ALGOS = ["Ours-FixOpt", "Pareto-ALNS", "NSGA-III", "SMS-EMOA"]


def load():
    """返回 {算法展示名: {hv_mean/hv_std/igd_mean/igd_std: [3档]}}。"""
    d = {S.NAME_MAP.get(a, a): dict(hv=[], hvsd=[], igd=[], igdsd=[]) for a in ALGOS}
    for dirn, _, _ in SCALES:
        r = json.load(open(os.path.join(dirn, "abgroup_result.json"), encoding="utf-8"))
        sm = r["summary"]
        for a in ALGOS:
            disp = S.NAME_MAP.get(a, a)
            v = sm[a]
            d[disp]["hv"].append(v["hv_ratio_pct"]["mean"] if v["hv_ratio_pct"]["mean"] is not None else 0.0)
            d[disp]["hvsd"].append(v["hv_ratio_pct"]["std"] if v["hv_ratio_pct"]["std"] is not None else 0.0)
            d[disp]["igd"].append(v["igd"]["mean"] if v["igd"]["mean"] is not None else np.nan)
            d[disp]["igdsd"].append(v["igd"]["std"] if v["igd"]["std"] is not None else 0.0)
    return d


def _style_xaxis(ax):
    x = np.arange(len(SCALES))
    ax.set_xlabel("Instance size")
    ax.set_xticks(x)
    ax.set_xticklabels([s[1] for s in SCALES])
    ax.set_xlim(-0.25, len(SCALES) - 0.75)
    ax.grid(axis="y", visible=True)
    ax.grid(axis="x", visible=False)


def main():
    data = load()
    x = np.arange(len(SCALES))

    fig, (axHV, axIGD) = plt.subplots(1, 2, figsize=(S.COL_2, 3.3))

    for name in S.ORDER:                       # 本文第一
        st = S.ALGO[name]
        is_ours = (name == "Proposed matheuristic")
        c = st["color"]
        lw = 1.7 if is_ours else 1.3
        ms = 6.0 if is_ours else 4.5
        z = 6 if is_ours else 4
        # (a) HV ratio %
        axHV.errorbar(x, data[name]["hv"], yerr=data[name]["hvsd"],
                      color=c, ls=st["ls"], lw=lw, marker=st["marker"],
                      ms=ms, mfc=c, mec=c, capsize=2.5, elinewidth=0.8, zorder=z)
        # (b) IGD (log)
        axIGD.errorbar(x, data[name]["igd"], yerr=data[name]["igdsd"],
                       color=c, ls=st["ls"], lw=lw, marker=st["marker"],
                       ms=ms, mfc=c, mec=c, capsize=2.5, elinewidth=0.8, zorder=z)

    # ---- (a) HV ratio (%) ----
    axHV.set_ylabel("HV ratio (%)")
    axHV.set_ylim(0, 108)
    axHV.set_yticks([0, 20, 40, 60, 80, 100])
    axHV.axhline(100, color=S.GRAY, lw=0.6, ls=(0, (2, 2)), zorder=1)  # 精确前沿参照
    axHV.text(len(SCALES) - 0.78, 100, "exact front", color=S.GRAY,
              fontsize=6.5, va="bottom", ha="right")
    _style_xaxis(axHV)
    axHV.set_title("(a) Hypervolume ratio", fontsize=8.5)

    # ---- (b) IGD (log) ----
    axIGD.set_ylabel("IGD")
    axIGD.set_yscale("log")
    axIGD.set_ylim(1e-3, 3.0)
    _style_xaxis(axIGD)
    axIGD.set_title("(b) IGD", fontsize=8.5)

    # ---- 共用算法图例 (顶部横排 4 列) ----
    algo_handles = [Line2D([0], [0], color=S.ALGO[n]["color"], ls=S.ALGO[n]["ls"],
                           marker=S.ALGO[n]["marker"], mfc=S.ALGO[n]["color"],
                           mec=S.ALGO[n]["color"], ms=5, lw=1.5,
                           label=S.ALGO[n]["label"]) for n in S.ORDER]
    fig.legend(handles=algo_handles, loc="upper center",
               bbox_to_anchor=(0.5, 1.0), ncol=4,
               handlelength=2.0, columnspacing=1.6, borderaxespad=0.0,
               fontsize=8, framealpha=0)

    fig.tight_layout(rect=(0, 0, 1, 0.93))
    S.save_fig(fig, "fig_abgroup_scalability")
    plt.close(fig)


if __name__ == "__main__":
    main()
