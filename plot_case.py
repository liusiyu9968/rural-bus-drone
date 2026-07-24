#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
plot_case.py —— 沭阳花木 Case Pareto 前沿 (JORS 投稿级, 依据 绘图准则.md)。
Gurobi 精确解(确定性单次) → 黑色星号 marker + 阶梯前沿, 标注机队构成。
输出 fig_case_pareto.{png,pdf} (单栏)。
"""
import json, os
import matplotlib.pyplot as plt
import plot_style as S

S.apply_style()
D = os.path.join(os.path.dirname(__file__), "data_case")
res = json.load(open(os.path.join(D, "case_v4_result.json"), encoding="utf-8"))
par = res["pareto"]   # [f1,f2,cols,nk,dv,backup]
m = res["meta"]

f1 = [p[0] for p in par]
f2 = [p[1] for p in par]
order = sorted(range(len(f1)), key=lambda i: f1[i])
fx = [f1[i] for i in order]
fy = [f2[i] for i in order]

fig, ax = plt.subplots(figsize=(S.COL_1, 2.9))
ax.step(fx, fy, where="post", color=S.EXACT["color"], ls="-", lw=1.3, alpha=0.85, zorder=1)
ax.scatter(f1, f2, color=S.EXACT["color"], marker=S.EXACT["marker"],
           s=42, lw=0.6, zorder=3, label="Gurobi (exact)")

# 机队构成标注(K2/K3), 交错放置避免重叠
for k, i in enumerate(order):
    p = par[i]
    lbl = "K2$\\times$%d K3$\\times$%d" % (int(p[3]["K2"]), int(p[3]["K3"]))
    dy = 6 if k % 2 == 0 else -12
    ax.annotate(lbl, (f1[i], f2[i]), textcoords="offset points",
                xytext=(6, dy), fontsize=7, color=S.GRAY)

ax.set_xlabel("Total cost $f_1$")
ax.set_ylabel("Service loss $f_2$")
ax.legend(loc="upper right", borderaxespad=0.3)
fig.tight_layout()
S.save_fig(fig, os.path.join(os.path.dirname(__file__), "fig_case_pareto"))
plt.close(fig)

print("done: case %d pts | customers %d | stations %d | R_feasible %d | NST %d"
      % (len(par), m["customers"], m["stations"], m["R_feasible"], m["NST"]))
print("K1 usage:", set(int(p[3]["K1"]) for p in par), "(all 0 = long-endurance light not activated)")
