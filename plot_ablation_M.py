#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_ablation_M.py —— M 组 9 项机制消融可视化 (JORS §7.1 投稿级)。
两类机制两种指标, 一张双栏双子图:
  (a) 能力型 (Case, 统一 HV 参考点): 关掉机制后 HV 下降% 横条。
      读 data_case/ablation_M_result.json。颜色分级:
        红实心=支柱(HV降>=50%) / 红斜纹=结构性前提(R_feas=0 全备用) / 橙=边际。
  (b) 容量保真型 (隔离变体, plan-then-validate): 双轴横条。
      左/下轴=成本低估%(条), 右/上轴=真实逐区段超载段数(◆)。
      M-2 读 data_cargo_tight, M-3 读 data_slot_tight; M-1(cargo_ms) 无独立
      结果文件, 按 ABLATION_M_SUMMARY.md 核实值 (1.6%,1 段) 写入。
叙事: 双向/反向=结构性前提(去掉即全备用); 异质/复用=支柱(HV降57-90%);
      货容量/搭载位=保真机制(忽略致31%成本低估+区段超载)。
用法: python plot_ablation_M.py
"""
import io, sys, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
import plot_style as S

S.apply_style()

# ---- (a) 能力型: 展示哪些 key + 英文标签 + 结构性前提标记 ----
CAP_ORDER = [                       # 自上而下 = HV 降序
    ("M6_nobidir", "M-6  Bidirectional"),
    ("M8_norev",   "M-8  Reverse trip"),
    ("M4_onlyK2",  "M-4a Heterogeneity"),
    ("M9_noreuse", "M-9  Multi-trip reuse"),
    ("M7_samest",  "M-7  Cross-station"),
    ("M4_onlyK3",  "M-4b K3-only"),
]
PREREQ = {"M6_nobidir", "M8_norev"}   # R_feas=0 全备用 (来自 ABLATION_M_SUMMARY.md)
PILLAR_TH = 50.0                       # HV 降 >= 50% 记为支柱

# ---- (b) 容量保真型 ----
FID_ORDER = [                          # 自上而下 = 低估% 降序
    ("M3", "M-3  Drone slots"),
    ("M2", "M-2  Cargo capacity"),
    ("M1", "M-1  Daily vs per-seg."),
]


def load_capability():
    d = json.load(open(os.path.join("data_case", "ablation_M_result.json"),
                       encoding="utf-8"))
    rows = {r["key"]: r for r in d["rows"]}
    out = []
    for key, lab in CAP_ORDER:
        out.append((lab, rows[key]["hv_drop_pct"], key in PREREQ))
    return out


def _underest_and_viol(path, inst, key):
    """从 plan_validate 结果算 (成本低估%, 超载段数)。"""
    v = json.load(open(path, encoding="utf-8"))[inst]
    base = v["baseline"]["min_f1"]
    r = v[key]
    under = (base - r["min_f1"]) / base * 100.0
    nviol = max(r.get("n_cargo_viol", 0), r.get("n_slot_viol", 0))
    return under, nviol


def load_fidelity():
    vals = {}
    vals["M2"] = _underest_and_viol(
        os.path.join("data_cargo_tight", "plan_validate_result.json"),
        "cargo_tight", "M2_nocap")
    vals["M3"] = _underest_and_viol(   # cargo_tight 与 slot_tight 同存此文件
        os.path.join("data_cargo_tight", "plan_validate_result.json"),
        "slot_tight", "M3_noslot")
    # M-1(cargo_ms) 无独立结果文件, 用 ABLATION_M_SUMMARY.md 核实值
    vals["M1"] = (1.6, 1)
    out = []
    for key, lab in FID_ORDER:
        u, n = vals[key]
        out.append((lab, u, n))
    return out


def main():
    cap = load_capability()
    fid = load_fidelity()

    fig, (axa, axb) = plt.subplots(1, 2, figsize=(S.COL_2, 3.0))

    # ===== (a) 能力型 HV-drop 横条 =====
    labs = [c[0] for c in cap]
    drops = [c[1] for c in cap]
    ypos = np.arange(len(cap))[::-1]        # 第一项在最上
    for y, (lab, drop, prereq) in zip(ypos, cap):
        is_pillar = drop >= PILLAR_TH
        color = S.VERMILION if is_pillar else S.ORANGE
        hatch = "///" if prereq else None
        axa.barh(y, drop, height=0.66, color=color, edgecolor="white",
                 hatch=hatch, zorder=3)
        axa.text(drop - 1.5, y, f"{drop:.1f}", va="center", ha="right",
                 fontsize=6.6, color="white", fontweight="bold", zorder=4)
    axa.set_yticks(ypos)
    axa.set_yticklabels(labs, fontsize=7.0)
    axa.set_xlim(0, 100)
    axa.set_xlabel("HV drop when removed (%)")
    axa.set_title("(a) Capability mechanisms", fontsize=8.5)
    axa.grid(True, axis="x")
    axa.set_axisbelow(True)

    leg_a = [
        Patch(fc=S.VERMILION, ec="white", label="Pillar (HV drop ≥50%)"),
        Patch(fc=S.VERMILION, ec="white", hatch="///",
              label="Structural prereq. (all-backup)"),
        Patch(fc=S.ORANGE, ec="white", label="Marginal"),
    ]
    axa.legend(handles=leg_a, loc="lower right", fontsize=6.0,
               framealpha=0, handlelength=1.4, borderaxespad=0.3)

    # ===== (b) 容量保真型: 双轴横条 (下轴=低估%, 上轴=超载段◆) =====
    labs_b = [f[0] for f in fid]
    unders = [f[1] for f in fid]
    segs = [f[2] for f in fid]
    yb = np.arange(len(fid))[::-1]

    axb.barh(yb, unders, height=0.5, color=S.BLUE, edgecolor="white", zorder=3)
    for y, u in zip(yb, unders):
        axb.text(u + 0.8, y, f"{u:.1f}%", va="center", ha="left",
                 fontsize=6.6, color=S.BLUE, zorder=4)
    axb.set_yticks(yb)
    axb.set_yticklabels(labs_b, fontsize=7.0)
    axb.set_xlim(0, 40)
    axb.set_xlabel("Cost underestimation (%)", color=S.BLUE)
    axb.tick_params(axis="x", colors=S.BLUE)
    axb.set_title("(b) Capacity-fidelity mechanisms", fontsize=8.5)
    axb.grid(True, axis="x")
    axb.set_axisbelow(True)

    # 上轴: 超载区段数, 用菱形标记
    axb2 = axb.twiny()
    axb2.set_xlim(0, 50)
    axb2.plot(segs, yb, ls="none", marker="D", ms=6.5, mfc=S.VERMILION,
              mec="white", mew=0.8, zorder=5)
    for y, n in zip(yb, segs):
        axb2.text(n + 1.6, y + 0.28, f"{n}", va="center", ha="left",
                  fontsize=6.6, color=S.VERMILION, fontweight="bold", zorder=6)
    axb2.set_xlabel("Overloaded segments (♦)", color=S.VERMILION)
    axb2.tick_params(axis="x", colors=S.VERMILION)

    axa.set_ylim(-0.6, len(cap) - 0.4)
    axb.set_ylim(-0.6, len(fid) - 0.4)

    fig.tight_layout()
    S.save_fig(fig, "fig_ablation_M")
    plt.close(fig)


if __name__ == "__main__":
    main()
