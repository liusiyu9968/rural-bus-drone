#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_xs8.py —— XS8 最小实例 Pareto 前沿 (JORS 投稿级, 依据 绘图准则.md)。
Gurobi 精确解(确定性单次) → 黑色星号 marker + 阶梯前沿, 标注机队/方案。
输出 fig_xs8_pareto.{png,pdf} (单栏)。
"""
import json, os
import matplotlib.pyplot as plt
import plot_style as S

S.apply_style()
D = os.path.join(os.path.dirname(__file__), "data_xs8")
res = json.load(open(os.path.join(D, "xs8_v4_result.json"), encoding="utf-8"))
par = res["pareto"]   # [eps,f1,f2,cols,backup,nk]

f1 = [p[1] for p in par]
f2 = [p[2] for p in par]
order = sorted(range(len(f1)), key=lambda i: f1[i])
fx = [f1[i] for i in order]
fy = [f2[i] for i in order]

fig, ax = plt.subplots(figsize=(S.COL_1, 2.9))
ax.step(fx, fy, where="post", color=S.EXACT["color"], ls="-", lw=1.3, alpha=0.85, zorder=1)
ax.scatter(f1, f2, color=S.EXACT["color"], marker=S.EXACT["marker"],
           s=48, lw=0.6, zorder=3, label="Gurobi (exact)")

for k, i in enumerate(order):
    p = par[i]
    lbl = "K2$\\times$%d" % int(p[5]["K2"]) if p[5]["K2"] > 0 else "all backup"
    dy = 6 if k % 2 == 0 else -14
    ax.annotate("%s\n(%d cols)" % (lbl, p[3]), (f1[i], f2[i]),
                textcoords="offset points", xytext=(6, dy), fontsize=7, color=S.GRAY)

ax.set_xlabel("Total cost $f_1$")
ax.set_ylabel("Service loss $f_2$")
ax.legend(loc="upper right", borderaxespad=0.3)
fig.tight_layout()
S.save_fig(fig, os.path.join(os.path.dirname(__file__), "fig_xs8_pareto"))
plt.close(fig)

print("done: xs8 %d pts" % len(par))
