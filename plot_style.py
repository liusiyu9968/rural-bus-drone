#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_style.py —— JORS 投稿级统一制图风格 (依据 绘图准则.md)。
提供:
  apply_style()         : 设置 rcParams(Arial / 字号 / 线宽 / 网格)
  ALGO / EXACT          : 各算法的颜色·线型·marker (色盲友好 Okabe-Ito)
  ORDER                 : 图例顺序(本文算法 MOEA/D-ALNS 第一位)
  save_fig(fig, path)   : 同时输出 600dpi PNG + 矢量 PDF
  cm2in / mm2in / COL_1 / COL_2 : 尺寸helpers(单栏3.35in / 双栏6.70in)
所有文字英文, 无大标题(图题由 caption 提供), 无多余边框/阴影/装饰。
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# ---- 尺寸 (inches) ----
COL_1 = 3.35   # 单栏 85 mm
COL_2 = 6.70   # 双栏 170 mm
def mm2in(mm): return mm / 25.4

# ---- Okabe-Ito 色盲友好配色 ----
BLUE      = "#0072B2"
VERMILION = "#D55E00"
GREEN     = "#009779"   # rgba(0,121,89) 系, 实心可辨
ORANGE    = "#E69F00"
PURPLE    = "#CC79A7"
SKYBLUE   = "#56B4E9"
YELLOW    = "#F0E442"
BLACK     = "#000000"
GRAY      = "#666666"
GRID      = "#E5E5E5"

# ---- 各算法固定样式 (准则 §7.3) ----
# 本文算法展示名统一为 Proposed matheuristic
ALGO = {
    "Proposed matheuristic": dict(color=BLUE,      ls="-",   marker="o", label="Proposed matheuristic"),
    "NSGA-III":              dict(color=VERMILION, ls="--",  marker="s", label="NSGA-III"),
    "Pareto-ALNS":           dict(color=GREEN,     ls="-.",  marker="^", label="Pareto-ALNS"),
    "SMS-EMOA":              dict(color=PURPLE,    ls=(0, (3, 1.5)), marker="D", label="SMS-EMOA"),
}
EXACT = dict(color=BLACK, ls=(0, (1, 1)), marker="*", label="Gurobi (exact)")

# 结果文件里的内部名 -> 展示名
NAME_MAP = {"Ours-FixOpt": "Proposed matheuristic", "MOEA/D-ALNS": "Proposed matheuristic",
            "NSGA-III": "NSGA-III", "Pareto-ALNS": "Pareto-ALNS", "SMS-EMOA": "SMS-EMOA"}
# 图例顺序: 本文算法第一位
ORDER = ["Proposed matheuristic", "Pareto-ALNS", "NSGA-III", "SMS-EMOA"]


def apply_style():
    plt.rcParams.update({
        "font.family": "Arial",
        "font.size": 8,
        "axes.labelsize": 9,
        "axes.titlesize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.linewidth": 0.8,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "lines.linewidth": 1.4,
        "lines.markersize": 4.5,
        "grid.color": GRID,
        "grid.linewidth": 0.4,
        "axes.grid": True,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "figure.dpi": 150,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
        "pdf.fonttype": 42,   # 字体可编辑/嵌入 (TrueType)
        "ps.fonttype": 42,
        "mathtext.default": "regular",
    })


def save_fig(fig, base_path):
    """base_path 不含扩展名; 输出 <base>.png(600dpi) + <base>.pdf。"""
    png = base_path + ".png"
    pdf = base_path + ".pdf"
    fig.savefig(png, dpi=600)
    fig.savefig(pdf)
    print("saved:", png)
    print("saved:", pdf)
    return png, pdf
