#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_fronts_byscale.py —— A 组"前沿质量随规模"三面板对比图 (JORS 投稿级)。
读 data_{s30,m50,l100}/abgroup_result.json 的 fronts_seed1
 + data_{s30,m50}/compare_exact_result.json 的 eps_exact(Gurobi 精确前沿)。
产出一行三子图 (a)S30 (b)M50 (c)L100, 目标空间 (f1 成本, f2 时效损失):
  - 四算法各画一条 step 阶梯 Pareto 前沿(plot_style 固定配色, 本文蓝色最粗最前);
  - (a)(b) 叠加 Gurobi 精确前沿(黑色星号+虚线 step);
  - (c) L100 无精确前沿, 标注 "Gurobi crashed";
  - 每子图右上角列各算法可行前沿点数(基线在 L100 崩溃 -> 0/0/1)。
叙事: 小规模逼近精确 -> 中规模仍贴合、基线退化 -> 大规模基线崩溃、本文唯一可用。
用法: python plot_fronts_byscale.py
"""
import io, sys, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import plot_style as S

S.apply_style()

# Gurobi 精确前沿本图局部降灰: 纯黑存在感过强, 改中深灰使其退居参考背景但仍清晰可辨,
# 不盖过四条算法前沿(共享 plot_style.EXACT 不变, 仅本图覆盖)。
EXACT_COLOR = "#595959"

SCALES = [("data_s30", "(a) S30  (n=30)", True),
          ("data_m50", "(b) M50  (n=50)", True),
          ("data_l100", "(c) L100  (n=100)", False)]  # 第3项: 是否有精确前沿
ALGOS = ["Ours-FixOpt", "Pareto-ALNS", "NSGA-III", "SMS-EMOA"]


def _step_front(pts):
    """去 nadir 坏点 + 按 f1 升序 + 取非支配, 返回 (xs, ys) 供 step 画。"""
    if not pts:
        return [], [], 0
    n_feas = len(pts)
    pts = sorted((float(a), float(b)) for a, b in pts)
    # 非支配筛(f1 升序时, 保留 f2 严格递减者)
    nd, best = [], float("inf")
    for f1, f2 in pts:
        if f2 < best - 1e-9:
            nd.append((f1, f2)); best = f2
    xs = [p[0] for p in nd]; ys = [p[1] for p in nd]
    return xs, ys, n_feas


def load():
    data = {}
    for dirn, _, has_exact in SCALES:
        r = json.load(open(os.path.join(dirn, "abgroup_result.json"), encoding="utf-8"))
        entry = {"fronts": r["fronts_seed1"], "anchors": r["anchors"], "exact": None}
        if has_exact:
            ce = json.load(open(os.path.join(dirn, "compare_exact_result.json"), encoding="utf-8"))
            # eps_exact: [(eps, f1, f2), ...] -> (f1, f2)
            ex = [(f1, f2) for _, f1, f2 in ce["eps_exact"] if f1 is not None]
            entry["exact"] = ex
        data[dirn] = entry
    return data


def _compute_series(ent, has_exact):
    """预计算一个面板的所有前沿曲线 + 数据范围 + 各算法点数。"""
    series = []                 # (kind, name, xs, ys)
    allx, ally = [], []
    if has_exact and ent["exact"]:
        ex, ey, _ = _step_front(ent["exact"])
        series.append(("exact", None, ex, ey)); allx += ex; ally += ey
    n_feas = {}
    for name in reversed(S.ORDER):            # 反序: 本文最后画=最上层
        internal = "Ours-FixOpt" if name == "Proposed matheuristic" else name
        xs, ys, nf = _step_front(ent["fronts"].get(internal, []))
        n_feas[name] = nf
        if xs:
            series.append(("algo", name, xs, ys)); allx += xs; ally += ys
    return series, allx, ally, n_feas


def _draw_series(ax, series):
    """把一组前沿曲线画到 ax 上(Gurobi 精确前沿 zorder 最高)。"""
    for kind, name, xs, ys in series:
        if kind == "exact":
            ax.step(xs, ys, where="post", color=EXACT_COLOR,
                    ls=(0, (5, 2)), lw=1.3, zorder=3)
            ax.plot(xs, ys, ls="none", marker=S.EXACT["marker"],
                    ms=9.5, mfc="none", mec=EXACT_COLOR, mew=1.3, zorder=3)
        else:
            st = S.ALGO[name]; is_ours = (name == "Proposed matheuristic")
            ax.step(xs, ys, where="post", color=st["color"], ls=st["ls"],
                    lw=1.8 if is_ours else 1.2, zorder=6 if is_ours else 4)
            ax.plot(xs, ys, ls="none", marker=st["marker"],
                    ms=5.0 if is_ours else 3.6, mfc=st["color"], mec=st["color"],
                    zorder=6 if is_ours else 4)


def main():
    data = load()
    fig = plt.figure(figsize=(S.COL_2, 3.0))
    gs = fig.add_gridspec(1, 3, left=0.075, right=0.985, top=0.84, bottom=0.145,
                          wspace=0.34)
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    # (c) L100: 断裂 y 轴 -> 上段罩基线簇(高 f2), 下段罩本文前沿(低 f2)。
    # 下段给足高度, 使本文前沿铺满而非挤在角落。
    gs_c = gs[0, 2].subgridspec(2, 1, height_ratios=[1.0, 2.5], hspace=0.06)
    ax_ct = fig.add_subplot(gs_c[0])
    ax_cb = fig.add_subplot(gs_c[1])

    # ---- (a) S30 / (b) M50: 常规单轴, 自适应坐标 + 8% 边距 ----
    for ax, (dirn, title, has_exact) in zip([ax_a, ax_b], SCALES[:2]):
        ent = data[dirn]
        series, allx, ally, n_feas = _compute_series(ent, has_exact)
        _draw_series(ax, series)
        xmin, xmax = min(allx), max(allx); ymin, ymax = min(ally), max(ally)
        mx = (xmax - xmin) * 0.08 or 1.0; my = (ymax - ymin) * 0.08 or 1.0
        ax.set_xlim(xmin - mx, xmax + mx)
        ax.set_ylim(ymin - my, ymax + my)
        ax.set_xlabel(r"$f_1$  economic cost")
        ax.set_title(title, fontsize=8.5)
        ax.grid(True)
        # 点数标注(右上角被支配空区)
        y0 = 0.97
        for nm in S.ORDER:
            nf = n_feas.get(nm, 0)
            ax.text(0.97, y0, f"{S.ALGO[nm]['label']}: {nf} pt" + ("s" if nf != 1 else ""),
                    transform=ax.transAxes, ha="right", va="top",
                    fontsize=6.3, color=S.ALGO[nm]["color"])
            y0 -= 0.072

    # ---- (c) L100: 断裂 y 轴 ----
    dirn, title, has_exact = SCALES[2]
    ent = data[dirn]
    series, allx, ally, n_feas = _compute_series(ent, has_exact)
    _draw_series(ax_ct, series)
    _draw_series(ax_cb, series)

    # x 轴两段共用(同一目标空间), 8% 边距
    xmin, xmax = min(allx), max(allx)
    mx = (xmax - xmin) * 0.08 or 1.0
    for ax in (ax_ct, ax_cb):
        ax.set_xlim(xmin - mx, xmax + mx)
        ax.grid(True)

    # 分段 y 范围: 下段=本文前沿(留 12% 边距铺满), 上段=基线簇(15% 边距)
    ours_ys = [y for kind, nm, xs, ys in series if nm == "Proposed matheuristic" for y in ys]
    base_ys = [y for kind, nm, xs, ys in series
               if kind == "algo" and nm != "Proposed matheuristic" for y in ys]
    obot, otop = min(ours_ys), max(ours_ys)
    bbot, btop = min(base_ys), max(base_ys)
    om = (otop - obot) * 0.12 or 1.0
    bm = (btop - bbot) * 0.15 or 1.0
    ax_cb.set_ylim(obot - om, otop + om)
    ax_ct.set_ylim(bbot - bm, btop + bm)

    # 断裂标记 + 隐藏上段底边/底刻度
    ax_ct.spines["bottom"].set_visible(False)
    ax_ct.tick_params(labelbottom=False, bottom=False)
    d = 0.6
    km = dict(marker=[(-1, -d), (1, d)], markersize=7, linestyle="none",
              color=S.GRAY, mec=S.GRAY, mew=0.8, clip_on=False)
    ax_ct.plot([0, 1], [0, 0], transform=ax_ct.transAxes, **km)
    ax_cb.plot([0, 1], [1, 1], transform=ax_cb.transAxes, **km)

    ax_ct.set_title(title, fontsize=8.5)
    ax_cb.set_xlabel(r"$f_1$  economic cost")

    # 点数标注放下段右侧(本文前沿 f1<=5851, 右侧约40%为空白)
    y0 = 0.96
    for nm in S.ORDER:
        nf = n_feas.get(nm, 0)
        ax_cb.text(0.98, y0, f"{S.ALGO[nm]['label']}: {nf} pt" + ("s" if nf != 1 else ""),
                   transform=ax_cb.transAxes, ha="right", va="top",
                   fontsize=6.3, color=S.ALGO[nm]["color"])
        y0 -= 0.075

    ax_a.set_ylabel(r"$f_2$  service loss")

    # ---- 顶部共用图例: 4 算法 + Gurobi 精确 ----
    handles = [Line2D([0], [0], color=S.ALGO[n]["color"], ls=S.ALGO[n]["ls"],
                      marker=S.ALGO[n]["marker"], mfc=S.ALGO[n]["color"],
                      mec=S.ALGO[n]["color"], ms=5, lw=1.5,
                      label=S.ALGO[n]["label"]) for n in S.ORDER]
    handles.append(Line2D([0], [0], color=EXACT_COLOR, ls=(0, (5, 2)),
                          marker=S.EXACT["marker"], mfc="none",
                          mec=EXACT_COLOR, mew=1.3, ms=8, lw=1.3,
                          label=S.EXACT["label"]))
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.99),
               ncol=5, handlelength=2.0, columnspacing=1.3, borderaxespad=0.0,
               fontsize=7.5, framealpha=0)

    # gridspec 已设边距, 不用 tight_layout(会打乱断裂轴对齐)
    S.save_fig(fig, "fig_abgroup_fronts_byscale")
    plt.close(fig)


if __name__ == "__main__":
    main()
