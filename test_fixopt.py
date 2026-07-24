#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
test_fixopt.py —— MIP-based LNS (fix-and-optimize) 单目标验证。
从初始可行解出发, 轮换客户邻域做局部精确重优化, 看能否把 M50 的 min-f1
从 ~2045 逼近 Gurobi 最优 1698.3。验证 fix-and-optimize 方法有效性。
用法: python test_fixopt.py [data_m50] [邻域大小F] [轮数]
"""
import io,sys,time,random
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
import algo_core

DIR   = sys.argv[1] if len(sys.argv)>1 else "data_m50"
FSIZE = int(sys.argv[2]) if len(sys.argv)>2 else 12   # 每次释放的客户数
ROUNDS= int(sys.argv[3]) if len(sys.argv)>3 else 30
SEED  = 20260701; random.seed(SEED)

eng=algo_core.Engine(DIR,tl_eval=20,verbose=True)
for c in eng.COLS: c["_cset"]=frozenset(c["seq"])
eng.precompute_successors()
VILL=eng.VILL; COL=eng.COL

# ---- 初始解: LP松弛引导(偏成本端 w=(1,0)) ----
xstar=eng.lp_relax(w=(1.0,0.0),tl=20)
X=set(); covered=set()
for c in sorted(eng.COLS,key=lambda c:-xstar.get(c["rid"],0.0)):
    if c["_cset"].isdisjoint(covered):
        X.add(c["rid"]); covered|=c["_cset"]
r0=eng.evaluate(X)
print("LP初始解: f1=%.1f f2=%.3f (Gurobi最优1698.3)"%(r0["f1"],r0["f2"]))

# ---- fix-and-optimize 主循环 (min f1) ----
best_f1=r0["f1"]; best_X=set(X)
t0=time.time()
# 客户→X中覆盖它的列
def cust_to_col(X):
    d={}
    for r in X:
        for i in COL[r]["seq"]: d[i]=r
    return d

for rd in range(ROUNDS):
    c2c=cust_to_col(best_X)
    # 随机选 FSIZE 个客户作为释放邻域 F
    F=set(random.sample(VILL,min(FSIZE,len(VILL))))
    # F 扩展: 把与F客户同列的其它客户也纳入(保证被拆列的客户都在F里)
    Fprime=set(F)
    for v in F:
        r=c2c.get(v)
        if r: Fprime|=COL[r]["_cset"]
    # 固定列 = best_X 中完全不涉及 Fprime 的列
    fixed=[r for r in best_X if COL[r]["_cset"].isdisjoint(Fprime)]
    res=eng.solve_fixopt(fixed,Fprime,sf1=True,tl=20)
    if res.get("feasible") and res["f1"]<best_f1-1e-6:
        best_f1=res["f1"]; best_X=res["newX"]
    if rd%5==0 or rd==ROUNDS-1:
        gap=(best_f1/1698.3-1)*100
        print("轮%2d 释放客户%d 固定列%d → best_f1=%.1f gap=%.1f%% 耗时%.1fs"%(
            rd,len(Fprime),len(fixed),best_f1,gap,time.time()-t0))

# 最终校验
rf=eng.evaluate(best_X)
print()
print("=== fix-and-optimize 最终 (min f1) ===")
print("初始 f1=%.1f → 最终 f1=%.1f  (Gurobi 1698.3)"%(r0["f1"],best_f1))
print("gap: %.1f%% → %.1f%%"%((r0["f1"]/1698.3-1)*100,(best_f1/1698.3-1)*100))
print("校验(evaluate): f1=%.1f f2=%.3f 机队%s"%(rf["f1"],rf["f2"],rf.get("nk")))
print("总耗时 %.1fs"%(time.time()-t0))
