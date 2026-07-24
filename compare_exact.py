#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
compare_exact.py —— 启发式 Pareto 前沿 vs Gurobi 精确前沿 (逐 ε 对比 + HV/IGD)。
读 moead_fixopt 结果, 取其 f2 值作 ε 网格, 用 Gurobi 逐 ε 精确求 min-f1,
逐点对比 gap, 并算 HV/IGD。证明整条前沿(非仅端点)逼近精确解。
用法: python compare_exact.py [data_m50]
"""
import io,sys,json,os,time
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
import solve_core

DIR=sys.argv[1] if len(sys.argv)>1 else "data_m50"
res=json.load(open(os.path.join(DIR,"moead_fixopt_result.json"),encoding="utf-8"))
heur=res["pareto"]   # [[f1,f2],...]
_gap=res.get("gap_f1_pct")
print("启发式前沿 %d 点 (min_f1=%.1f gap %s)"%(len(heur),res["min_f1"],
      ("%.1f%%"%_gap) if _gap is not None else "N/A(生成时无Gurobi参考)"))

# 取启发式各点的 f2 作为 ε 网格, Gurobi 逐 ε 精确求 min-f1
eps_grid=sorted(set(round(f2,3) for _,f2 in heur))
print("在 %d 个 ε 值上跑 Gurobi 精确求解..."%len(eps_grid))
t0=time.time()
out=solve_core.run(DIR, {"eps_grid":eps_grid}, verbose=False, tl=180)
exact=out["eps_exact"]   # [(eps,f1,f2),...]
print("Gurobi 精确求解完成 %.1fs\n"%(time.time()-t0))

# 逐 ε 对比: 同一 ε 下 启发式f1 vs 精确f1
# 启发式点按 f2 索引
heur_by_f2={round(f2,3):f1 for f1,f2 in heur}
print("%-10s %-12s %-12s %-8s"%("ε(f2≤)","Gurobi_f1","启发式_f1","gap%"))
print("-"*46)
gaps=[]
for eps,ef1,ef2 in sorted(exact):
    # 找启发式在该 ε 下满足 f2≤eps 的最小 f1
    hf1=min((f1 for f1,f2 in heur if f2<=eps+1e-6), default=None)
    if hf1 is None or ef1 is None:
        print("%-10.3f %-12s %-12s --"%(eps, "%.1f"%ef1 if ef1 else "N/A", "N/A"))
        continue
    g=(hf1/ef1-1)*100
    gaps.append(g)
    print("%-10.3f %-12.1f %-12.1f %+.1f%%"%(eps,ef1,hf1,g))

if gaps:
    print("\n逐ε gap: 均值%.1f%% 最大%.1f%% 最小%.1f%%"%(sum(gaps)/len(gaps),max(gaps),min(gaps)))

# ---- HV / IGD ----
def hv2d(front, rf1, rf2):
    pts=sorted([(f1,f2) for f1,f2 in front if f1<=rf1 and f2<=rf2])
    if not pts: return 0.0
    hv=0.0; last=rf1
    for f1,f2 in sorted(pts,key=lambda z:z[1]):
        if f1<last: hv+=(last-f1)*(rf2-f2); last=f1
    return hv
def igd(approx, ref):
    # ref 每点到 approx 最近点的平均距离(归一化)
    import math
    if not approx or not ref: return -1
    f1s=[p[0] for p in ref]+[p[0] for p in approx]; f2s=[p[1] for p in ref]+[p[1] for p in approx]
    r1=(max(f1s)-min(f1s)) or 1; r2=(max(f2s)-min(f2s)) or 1
    tot=0.0
    for rf1,rf2 in ref:
        d=min(math.hypot((rf1-a1)/r1,(rf2-a2)/r2) for a1,a2 in approx)
        tot+=d
    return tot/len(ref)

exact_front=[(f1,f2) for _,f1,f2 in exact if f1 is not None]
heur_front=[(f1,f2) for f1,f2 in heur]
allp=exact_front+heur_front
rf1=max(p[0] for p in allp)*1.05; rf2=max(p[1] for p in allp)*1.05
hv_ex=hv2d(exact_front,rf1,rf2); hv_he=hv2d(heur_front,rf1,rf2)
print("\n=== HV / IGD (参考点 rf1=%.1f rf2=%.3f) ==="%(rf1,rf2))
print("Gurobi精确前沿 HV = %.1f"%hv_ex)
print("启发式前沿     HV = %.1f  (HV比 = %.1f%%)"%(hv_he, hv_he/hv_ex*100 if hv_ex else 0))
print("IGD(启发式→精确) = %.4f  (越小越好, <0.05为优)"%igd(heur_front,exact_front))

json.dump({"instance":DIR,"eps_exact":exact,"heur":heur,
           "R_enum":out.get("R_enum"),"R_feasible":out.get("R_feasible"),
           "hv_exact":round(hv_ex,1),"hv_heur":round(hv_he,1),
           "hv_ratio_pct":round(hv_he/hv_ex*100,1) if hv_ex else 0,
           "igd":round(igd(heur_front,exact_front),4),
           "perpoint_gap_mean":round(sum(gaps)/len(gaps),2) if gaps else None,
           "perpoint_gap_max":round(max(gaps),2) if gaps else None},
          open(os.path.join(DIR,"compare_exact_result.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("\n结果存 %s/compare_exact_result.json"%DIR)
