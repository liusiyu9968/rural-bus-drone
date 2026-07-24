#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
make_crossscale_table.py —— A 组跨规模汇总表 (规模 × 算法)。
读 data_{s30,m50,l100}/abgroup_result.json, 产出 Markdown + LaTeX 表,
承载 A-2(优于基线跨规模) + A-3(可扩展性)。M50 详解图(前沿叠加/箱线)另出,此处只汇总。
用法: python make_crossscale_table.py
"""
import io, sys, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

SCALES = [
    ("data_s30",  "S30",  "30",  "精确可解(2.1s)"),
    ("data_m50",  "M50",  "50",  "精确可解(28s)"),
    ("data_l100", "L100", "100", "精确崩溃(>590s)"),
]
# 展示名映射(内部名 -> 论文名), 顺序: 本文第一
ORDER = [("Ours-FixOpt", "MOEA/D-ALNS (本文)"),
         ("Pareto-ALNS", "Pareto-ALNS"),
         ("NSGA-III",    "NSGA-III"),
         ("SMS-EMOA",    "SMS-EMOA")]


def fmt(v, nd=1):
    if v is None:
        return "—"
    return ("%%.%df" % nd) % v


def cell(m, key, nd):
    d = m[key]
    mu, sd = d.get("mean"), d.get("std")
    if mu is None:
        return "—"
    return "%s±%s" % (fmt(mu, nd), fmt(sd, nd))


def load():
    data = {}
    for dirn, tag, ncust, note in SCALES:
        p = os.path.join(dirn, "abgroup_result.json")
        r = json.load(open(p, encoding="utf-8"))
        data[tag] = dict(ncust=ncust, note=note, seeds=len(r["seeds"]),
                         summary=r["summary"],
                         wil=r.get("stats", {}).get("wilcoxon_ours_vs", {}),
                         fried=r.get("stats", {}).get("friedman_hv", {}))
    return data


def md_table(data):
    L = []
    L.append("## A 组算法对比 — 跨规模汇总表 (各 11 种子 × 120s wall-clock)\n")
    L.append("| 规模 | 客户数 | 精确解 | 算法 | HV比% | IGD | 非支配点 | 时间(s) |")
    L.append("|---|---|---|---|---|---|---|---|")
    for _, tag, ncust, note in SCALES:
        d = data[tag]
        for i, (ik, disp) in enumerate(ORDER):
            m = d["summary"][ik]
            head = ("| **%s** | %s | %s " % (tag, ncust, note)) if i == 0 else "|  |  |  "
            bold = "**" if ik == "Ours-FixOpt" else ""
            L.append("%s| %s%s%s | %s | %s | %s | %s |" % (
                head, bold, disp, bold,
                cell(m, "hv_ratio_pct", 1), cell(m, "igd", 3),
                cell(m, "n_nd", 1), cell(m, "time_s", 0)))
    L.append("")
    L.append("**显著性检验(本文 vs 每个基线, HV, Wilcoxon signed-rank, n=11):**\n")
    for _, tag, _, _ in SCALES:
        d = data[tag]
        ps = ", ".join("vs %s p=%s" % (k, v.get("hv_p")) for k, v in d["wil"].items())
        fr = d["fried"]
        L.append("- %s: %s | Friedman p=%s" % (tag, ps, fr.get("p")))
    L.append("\n> 注: p=0.000977=1/1024 是 n=11 signed-rank 的最小可能值, 即本文在**每个种子上都胜出**。")
    L.append("> HV比% = 本文/基线前沿 HV 占参照前沿(S30/M50=Gurobi精确前沿, L100=本文fixopt前沿)的百分比; >100% 表示略超参照采样点。")
    return "\n".join(L)


def latex_table(data):
    L = []
    L.append(r"\begin{table}[htbp]")
    L.append(r"\centering")
    L.append(r"\caption{Cross-scale algorithm comparison (11 seeds $\times$ 120\,s wall-clock). "
             r"HV ratio is relative to the reference front (Gurobi exact for S30/M50, the proposed "
             r"matheuristic front for L100 where the exact solver fails).}")
    L.append(r"\label{tab:crossscale}")
    L.append(r"\begin{tabular}{llrrrr}")
    L.append(r"\hline")
    L.append(r"Instance & Algorithm & HV ratio (\%) & IGD & \#ND & Time (s) \\")
    L.append(r"\hline")
    for _, tag, ncust, _ in SCALES:
        d = data[tag]
        for i, (ik, disp) in enumerate(ORDER):
            m = d["summary"][ik]
            disp_l = disp.replace("(本文)", "(ours)").replace("MOEA/D-ALNS", r"MOEA/D-ALNS")
            name = (r"\textbf{%s}" % disp_l) if ik == "Ours-FixOpt" else disp_l
            inst = (r"%s ($n{=}%s$)" % (tag, ncust)) if i == 0 else ""
            def lc(key, nd):
                dd = m[key]; mu, sd = dd.get("mean"), dd.get("std")
                if mu is None: return "--"
                return "%s$\\pm$%s" % (fmt(mu, nd), fmt(sd, nd))
            L.append("%s & %s & %s & %s & %s & %s \\\\" % (
                inst, name, lc("hv_ratio_pct", 1), lc("igd", 3), lc("n_nd", 1), lc("time_s", 0)))
        L.append(r"\hline")
    L.append(r"\end{tabular}")
    L.append(r"\end{table}")
    return "\n".join(L)


if __name__ == "__main__":
    data = load()
    md = md_table(data)
    tex = latex_table(data)
    print(md)
    print("\n\n" + "=" * 60 + "\nLaTeX:\n" + "=" * 60 + "\n")
    print(tex)
    open("crossscale_table.md", "w", encoding="utf-8").write(md)
    open("crossscale_table.tex", "w", encoding="utf-8").write(tex)
    print("\n\n已写盘: crossscale_table.md / crossscale_table.tex")
