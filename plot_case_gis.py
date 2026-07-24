#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_case_gis.py —— 沭阳花木案例 三代表方案 调度结构图 (JORS 投稿级, 横排+简洁地图底)。

设计取向:
  - 三面板【横排】(经济端 min-f1 / 拐点 balanced / 时效端 min-f2)。
  - 底图: 满铺淡土地色 + 经纬网格 + 两条浅色乡村道路(示意, 非真实水系/瓦片)。
  - 航线: 直线段, 细(lw≈1.0)、半透明; sortie 着色 + 机型线型(K2实线/K3虚线); 终点单箭头。
  - 节点灰阶(站点黑/无人机客户深灰●/备用客户灰×), 仅标 5 个站点; 指北针保留。
  - 图例紧贴三面板正下方(间隔约 0.2 cm)。
  真实 WGS84 坐标下花木核心区节点挤成一团, 故用【示意布局】(碰撞消解保方位、不追精确距离),
  标注 not to scale。

读 data_case/case_plans_gis.json, 出 fig_case_gis.{png,pdf}。
用法: python plot_case_gis.py
"""
import json, os, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.patches import FancyArrow
from matplotlib.lines import Line2D
import plot_style as S

S.apply_style()

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data_case")
G = json.load(open(os.path.join(D, "case_plans_gis.json"), encoding="utf-8"))

C_LAND = "#F3F1E9"
C_GRAT = "#E3E0D5"
C_ROAD = "#E7DFCF"

C_STATION = "#111111"
C_DRONE   = "#3A3A3A"
C_BACKUP  = "#9A9A9A"
C_BUS     = "#AEB4BB"

SORTIE_PALETTE = [
    "#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00",
    "#56B4E9", "#7B3294", "#1B9E77", "#A6761D", "#666FD5",
]
K_STYLE = {"K1": (0, (1, 1)), "K2": "-", "K3": (0, (5, 2))}
STA_LABEL = {"S0": "Depot", "F001": "Hub", "V001": "Niantou",
             "V002": "Fenshui", "V005": "Tongxi"}

TRUE = {}
for s in G["stations"]: TRUE[s["id"]] = (s["lon"], s["lat"])
for c in G["customers"]: TRUE[c["id"]] = (c["lon"], c["lat"])

BOX_W, BOX_H = 1.0, 1.42
FIG_H_IN = 4.05


def schematic_layout(true_coords, min_sep=0.20, iters=1600):
    ids = list(true_coords)
    xs = [true_coords[i][0] for i in ids]; ys = [true_coords[i][1] for i in ids]
    x0, x1 = min(xs), max(xs); y0, y1 = min(ys), max(ys)
    span = max(x1 - x0, y1 - y0) or 1.0
    pos = {i: [(true_coords[i][0] - x0) / span, (true_coords[i][1] - y0) / span] for i in ids}
    seen = {}
    for i in ids:
        key = (round(pos[i][0], 4), round(pos[i][1], 4))
        if key in seen:
            pos[i][0] += 0.002 * seen[key]; pos[i][1] += 0.0013 * seen[key]; seen[key] += 1
        else:
            seen[key] = 1
    n = len(ids)
    for _ in range(iters):
        moved = False
        for a in range(n):
            for b in range(a + 1, n):
                ia, ib = ids[a], ids[b]
                dx = pos[ib][0] - pos[ia][0]; dy = pos[ib][1] - pos[ia][1]
                d = math.hypot(dx, dy)
                if 1e-12 < d < min_sep:
                    push = (min_sep - d) / 2.0
                    ux, uy = dx / d, dy / d
                    pos[ia][0] -= ux * push; pos[ia][1] -= uy * push
                    pos[ib][0] += ux * push; pos[ib][1] += uy * push
                    moved = True
        if not moved:
            break
    xs2 = [p[0] for p in pos.values()]; ys2 = [p[1] for p in pos.values()]
    rx = (max(xs2) - min(xs2)) or 1.0; ry = (max(ys2) - min(ys2)) or 1.0
    mnx, mny = min(xs2), min(ys2)
    for i in ids:
        pos[i][0] = (pos[i][0] - mnx) / rx * BOX_W
        pos[i][1] = (pos[i][1] - mny) / ry * BOX_H
    return pos


POS = schematic_layout(TRUE)
PADX, PADY = 0.20, 0.16
HEADER = 0.30
XLIM = (-PADX, BOX_W + PADX)
YLIM = (-PADY, BOX_H + PADY + HEADER)
MAP_X0, MAP_X1 = XLIM[0], XLIM[1]
MAP_Y0, MAP_Y1 = YLIM[0], YLIM[1]

HALO = [pe.withStroke(linewidth=2.0, foreground="white")]


def draw_basemap(ax):
    ax.add_patch(plt.Rectangle((MAP_X0, MAP_Y0), MAP_X1 - MAP_X0, MAP_Y1 - MAP_Y0,
                               facecolor=C_LAND, edgecolor="none", zorder=0))
    for gx in np.linspace(0, BOX_W, 5):
        ax.plot([gx, gx], [MAP_Y0, BOX_H + PADY], color=C_GRAT, lw=0.5, zorder=0.4)
    for gy in np.linspace(0, BOX_H, 6):
        ax.plot([MAP_X0, MAP_X1], [gy, gy], color=C_GRAT, lw=0.5, zorder=0.4)
    for road in [[(MAP_X0, 0.22), (0.35, 0.34), (0.72, 0.30), (MAP_X1, 0.44)],
                 [(0.12, MAP_Y0), (0.28, 0.55), (0.55, 0.95), (0.78, 1.28)]]:
        rx = [p[0] for p in road]; ry = [p[1] for p in road]
        ax.plot(rx, ry, color=C_ROAD, lw=2.4, alpha=0.9, solid_capstyle="round", zorder=0.45)


def draw_north_arrow(ax):
    x0 = XLIM[1] - 0.12; y0 = YLIM[1] - 0.32
    ax.add_patch(FancyArrow(x0, y0, 0, 0.15, width=0.005, head_width=0.028,
                            head_length=0.045, length_includes_head=True,
                            color="#444444", zorder=12))
    ax.text(x0, y0 + 0.21, "N", ha="center", va="bottom", fontsize=7.3,
            fontweight="bold", color="#444444", zorder=12)


def draw_content(ax, plan):
    for b in G["bus_lines"]:
        pts = [POS[s] for s in b["stations"] if s in POS]
        ax.plot([p[0] for p in pts], [p[1] for p in pts],
                color=C_BUS, lw=2.6, alpha=0.85, solid_capstyle="round", zorder=1)

    for ci, col in enumerate(plan["cols"]):
        color = SORTIE_PALETTE[ci % len(SORTIE_PALETTE)]
        style = K_STYLE.get(col["k"], "-")
        seq_ids = [col["sL"]] + list(col["seq"]) + [col["sR"]]
        pts = [POS[i] for i in seq_ids]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=color, lw=1.0, ls=style, alpha=0.85,
                solid_capstyle="round", zorder=4)
        ax.annotate("", xy=(xs[-1], ys[-1]), xytext=(xs[-2], ys[-2]),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=1.0,
                                    alpha=0.85, shrinkA=4, shrinkB=5), zorder=4.1)

    dset = set(plan["drone_vills"])
    for c in G["customers"]:
        x, y = POS[c["id"]]
        if c["id"] in dset:
            ax.scatter(x, y, s=30, marker="o", facecolor=C_DRONE, edgecolor="white",
                       linewidth=0.6, zorder=6)
        else:
            ax.scatter(x, y, s=42, marker="X", facecolor=C_BACKUP, edgecolor="white",
                       linewidth=0.5, zorder=6)

    for s in G["stations"]:
        x, y = POS[s["id"]]
        if s["id"] == "S0":
            ax.scatter(x, y, s=185, marker="*", facecolor=C_STATION, edgecolor="white",
                       linewidth=0.8, zorder=9)
        elif s["id"] == "F001":
            ax.scatter(x, y, s=112, marker="D", facecolor=C_STATION, edgecolor="white",
                       linewidth=0.8, zorder=9)
        else:
            ax.scatter(x, y, s=62, marker="s", facecolor=C_STATION, edgecolor="white",
                       linewidth=0.7, zorder=8)

    for sid, lab in STA_LABEL.items():
        if sid not in POS:
            continue
        x, y = POS[sid]
        up = sid != "S0"
        ax.annotate(lab, (x, y), xytext=(0, 9 if up else -11),
                    textcoords="offset points", ha="center",
                    va="bottom" if up else "top",
                    fontsize=6.6, fontweight="bold", color="#111111",
                    zorder=11, path_effects=HALO)


def draw_panel(ax, plan, tag):
    draw_basemap(ax)
    draw_content(ax, plan)
    draw_north_arrow(ax)
    ax.set_xlim(*XLIM); ax.set_ylim(*YLIM)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(True); sp.set_linewidth(1.0); sp.set_edgecolor("#8C97A3")

    nk = plan["nk"]
    fleet = " ".join("%s$\\times$%d" % (k, int(nk.get(k, 0)))
                     for k in ("K1", "K2", "K3") if nk.get(k, 0) > 0)
    n_cross = sum(1 for c in plan["cols"] if c["sL"] != c["sR"])
    ax.text(0.03, 0.985, "%s %s" % (tag, plan["title_en"]),
            transform=ax.transAxes, fontsize=8.5, fontweight="bold",
            ha="left", va="top", zorder=12)
    ax.text(0.03, 0.930, "$f_1$=%.0f   $f_2$=%.2f   fleet %s" % (plan["f1"], plan["f2"], fleet),
            transform=ax.transAxes, fontsize=6.9, ha="left", va="top",
            color="#333333", zorder=12)
    ax.text(0.03, 0.888, "%d sorties, %d cross-station recoveries" % (len(plan["cols"]), n_cross),
            transform=ax.transAxes, fontsize=6.9, ha="left", va="top",
            color="#333333", zorder=12)
    y_rule = (BOX_H + PADY + 0.03 - YLIM[0]) / (YLIM[1] - YLIM[0])
    ax.axhline(y_rule, color="#C7CED6", lw=0.6, zorder=2)


fig, axes = plt.subplots(1, 3, figsize=(S.COL_2, FIG_H_IN))
for ax, plan, tag in zip(axes, G["plans"], ["(a)", "(b)", "(c)"]):
    draw_panel(ax, plan, tag)

handles = [
    Line2D([0], [0], color=C_BUS, lw=2.6, alpha=0.85, label="Bus trunk line (102 / 310)"),
    Line2D([0], [0], marker="*", color="none", markerfacecolor=C_STATION,
           markeredgecolor="white", markersize=15, label="Depot / CDC ($S_0$)"),
    Line2D([0], [0], marker="D", color="none", markerfacecolor=C_STATION,
           markeredgecolor="white", markersize=8.5, label="Transfer hub (F001)"),
    Line2D([0], [0], marker="s", color="none", markerfacecolor=C_STATION,
           markeredgecolor="white", markersize=7.5, label="Launch / recovery station"),
    Line2D([0], [0], marker="o", color="none", markerfacecolor=C_DRONE,
           markeredgecolor="white", markersize=6.8, label="Drone-served customer"),
    Line2D([0], [0], marker="X", color="none", markerfacecolor=C_BACKUP,
           markeredgecolor="white", markersize=8, label="Auxiliary-vehicle customer"),
    Line2D([0], [0], color="#555555", lw=1.2, ls="-", label="K2 sortie (solid)"),
    Line2D([0], [0], color="#555555", lw=1.2, ls=(0, (5, 2)), label="K3 sortie (dashed)"),
]
# 收紧子图后, 把图例顶边贴到子图底边下方恰好 0.2 cm
fig.tight_layout(rect=(0, 0.10, 1, 1.0))
GAP_FRAC = (0.2 / 2.54) / FIG_H_IN
ax_bottom = min(a.get_position().y0 for a in axes)
fig.legend(handles=handles, loc="upper center",
           bbox_to_anchor=(0.5, ax_bottom - GAP_FRAC),
           ncol=4, handlelength=1.9, columnspacing=1.5, borderaxespad=0.0, fontsize=7.4)

S.save_fig(fig, os.path.join(D, "fig_case_gis"))
plt.close(fig)
print("done: fig_case_gis (horizontal, soft basemap, straight thin sorties)")
