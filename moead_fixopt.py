#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
moead_fixopt.py —— ε-约束 + fix-and-optimize matheuristic (双目标 Pareto)。
对一组 f2 目标 ε: 用 fix-and-optimize(释放客户邻域,Gurobi联合精确选列+排无人机)
求 min f1 s.t. f2≤ε, 轮换邻域收敛。跨 ε 暖启动。产出逼近 Gurobi 的 Pareto 前沿。
用法: python moead_fixopt.py [data_m50] [ε点数] [每ε轮数] [邻域F]
"""
import io,sys,time,random,json,os
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
import algo_core

DIR    = sys.argv[1] if len(sys.argv)>1 else "data_m50"
NEPS   = int(sys.argv[2]) if len(sys.argv)>2 else 12   # ε 网格点数
ROUNDS = int(sys.argv[3]) if len(sys.argv)>3 else 50   # 每 ε 的 fix-opt 轮数
FSIZE  = int(sys.argv[4]) if len(sys.argv)>4 else 25   # 释放客户数(大邻域→逼近精确)
NEARK  = int(sys.argv[5]) if len(sys.argv)>5 and sys.argv[5]!="0" else None  # nearest-K候选剪枝(大规模用)
FSIZE_END = 28                                          # 端点用更大邻域
ROUNDS_END = 70                                         # 端点更多轮
SEED   = 20260701; random.seed(SEED)

eng=algo_core.Engine(DIR,tl_eval=20,verbose=True,nearK=NEARK)
for c in eng.COLS: c["_cset"]=frozenset(c["seq"])
eng.precompute_successors()
VILL=eng.VILL; COL=eng.COL

def lp_init(w):
    xstar=eng.lp_relax(w=w,tl=20)
    X=set(); cov=set()
    for c in sorted(eng.COLS,key=lambda c:-xstar.get(c["rid"],0.0)):
        if c["_cset"].isdisjoint(cov): X.add(c["rid"]); cov|=c["_cset"]
    return X

def cust_to_col(X):
    d={}
    for r in X:
        for i in COL[r]["seq"]: d[i]=r
    return d

def fixopt_improve(X0, eps, rounds, sf1=True, fsize=None):
    """从 X0 出发, 轮换邻域做 fix-and-optimize。
    sf1=True: min f1 s.t. f2≤eps; sf1=False: min f2(端点用)。返回(best_X,f1,f2)。
    若 X0 机队不可行(大规模常见), 回退到空解(全备用,永远可行)起步, 逐邻域build up。"""
    fsz=fsize if fsize is not None else FSIZE
    best_X=set(X0); best=eng.evaluate(best_X)
    if not best.get("feasible"):
        best_X=set(); best=eng.evaluate(best_X)   # 回退全备用
        if not best.get("feasible"): return None
    stall=0
    for rd in range(rounds):
        c2c_=cust_to_col(best_X)
        F=set(random.sample(VILL,min(fsz,len(VILL))))
        Fprime=set(F)
        for v in F:
            r=c2c_.get(v)
            if r: Fprime|=COL[r]["_cset"]
        fixed=[r for r in best_X if COL[r]["_cset"].isdisjoint(Fprime)]
        res=eng.solve_fixopt(fixed,Fprime,eps=eps,sf1=sf1,tl=15)
        if not res.get("feasible"):
            stall+=1
            if stall>=15: break
            continue
        accepted=False
        if sf1:
            cur_ok = best["f2"]<=eps+1e-6
            new_ok = res["f2"]<=eps+1e-6
            if new_ok and (not cur_ok or res["f1"]<best["f1"]-1e-6):
                best_X=res["newX"]; best=res; accepted=True
            elif (not cur_ok) and (not new_ok) and res["f2"]<best["f2"]-1e-6:
                best_X=res["newX"]; best=res; accepted=True
        else:   # min f2 端点
            if res["f2"]<best["f2"]-1e-6:
                best_X=res["newX"]; best=res; accepted=True
        stall = 0 if accepted else stall+1
        if stall>=20: break   # 连续20轮无改善提前终止
    return best_X,best["f1"],best["f2"]

t0=time.time()
# ---- 端点: min f1 / min f2 ----
X_c=lp_init((1.0,0.0))   # 偏成本
X_t=lp_init((0.0,1.0))   # 偏时效
resC=fixopt_improve(X_c, eps=1e18, rounds=ROUNDS_END, sf1=True, fsize=FSIZE_END)
resT=fixopt_improve(X_t, eps=1e18, rounds=ROUNDS_END, sf1=False, fsize=FSIZE_END)
f2_lo=resT[2]; f2_hi=resC[2]   # min-f2端 f2小, min-f1端 f2大
if f2_lo>f2_hi: f2_lo,f2_hi=f2_hi,f2_lo
print("端点: min-f1解 f1=%.1f f2=%.3f | min-f2解 f1=%.1f f2=%.3f"%(resC[1],resC[2],resT[1],resT[2]))
print("f2 范围 [%.3f, %.3f]"%(f2_lo,f2_hi))

# ---- ε-约束扫描 (暖启动) ----
archive=[(resC[1],resC[2],frozenset(resC[0])),(resT[1],resT[2],frozenset(resT[0]))]
warm=set(resC[0])   # 从省钱端暖启
print("\nε-约束扫描 (%d点, 每点%d轮 fix-opt)..."%(NEPS,ROUNDS))
for i in range(NEPS):
    eps=f2_hi-(f2_hi-f2_lo)*i/(NEPS-1)   # 从松到紧(f2大→小)
    res=fixopt_improve(warm, eps=eps, rounds=ROUNDS, sf1=True)
    if res and res[2]<=eps+1e-6:
        archive.append((res[1],res[2],frozenset(res[0])))
        warm=set(res[0])   # 暖启下一个更紧的ε
        print("  ε=%.3f → f1=%.1f f2=%.3f  耗时%.1fs"%(eps,res[1],res[2],time.time()-t0))

# ---- 整理 Pareto 前沿 ----
def dom(a,b): return b[0]<=a[0]+1e-9 and b[1]<=a[1]+1e-9 and (b[0]<a[0]-1e-9 or b[1]<a[1]-1e-9)
nd=[p for p in archive if not any(dom(p,q) for q in archive if q is not p)]
seen=set();front=[]
for f1,f2,_ in sorted(nd):
    k=(round(f1,1),round(f2,3))
    if k not in seen: seen.add(k); front.append(k)

print("\n=== ε-约束+fix-and-optimize Pareto 前沿 (%d点) ==="%len(front))
for f1,f2 in front: print("  f1=%.1f f2=%.3f"%(f1,f2))
mf1=min(f for f,_ in front); mf2=min(f for _,f in front)
# Gurobi 参考值(仅小规模可解): M50 已知精确解
GUROBI_REF={"data_m50":(1698.3,94.521)}
ref=GUROBI_REF.get(DIR)
if ref:
    print("\n[Gurobi %s] min_f1=%.1f min_f2=%.3f"%(DIR,ref[0],ref[1]))
    print("[本算法]     min_f1=%.1f (gap %.1f%%)  min_f2=%.3f (gap %.1f%%)  总耗时%.1fs"%(
        mf1,(mf1/ref[0]-1)*100,mf2,(mf2/ref[1]-1)*100,time.time()-t0))
    gap_f1=round((mf1/ref[0]-1)*100,2)
else:
    print("\n[本算法] min_f1=%.1f  min_f2=%.3f  前沿%d点  总耗时%.1fs"%(mf1,mf2,len(front),time.time()-t0))
    print("(Gurobi 在该规模无法求解,无精确参考)")
    gap_f1=None
json.dump({"instance":DIR,"n_pareto":len(front),"pareto":front,
           "min_f1":mf1,"min_f2":mf2,"gap_f1_pct":gap_f1,
           "R_enum":eng.n_enum,"R_feas":len(eng.RIDS),"time_s":round(time.time()-t0,1)},
          open(os.path.join(os.path.dirname(__file__),DIR,"moead_fixopt_result.json"),"w",encoding="utf-8"),
          ensure_ascii=False,indent=1)
print("结果存 %s/moead_fixopt_result.json"%DIR)
