#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
M组 系统机制消融 driver —— 基准(完整模型) + 9项消融,统一HV参考点,出HV下降表。
在 Case 上跑。结果存 data_case/ablation_M_result.json,中文摘要写 ablation_M_summary.md。
"""
import json, os, io, sys
import solve_core

# 9项消融配置(M-4拆K2/K3两子实验)
ABLATIONS = [
  ("baseline", "完整模型(基准)", {}),
  ("M1_daily", "M-1 日总容量替代逐区段", {"cap_mode":"daily"}),
  ("M2_nocap", "M-2 去逐区段货物容量", {"cap_mode":"none"}),
  ("M3_noslot","M-3 去无人机搭载位", {"no_slot":True}),
  ("M4_onlyK2","M-4a 只留K2(去异质)", {"only_type":"K2"}),
  ("M4_onlyK3","M-4b 只留K3(去异质)", {"only_type":"K3"}),
  ("M5_static","M-5 去动态载荷(峰值恒定)", {"static_load":True}),
  ("M6_nobidir","M-6 去双向任务整合", {"no_bidir":True}),
  ("M7_samest","M-7 去异站回收(强制原站)", {"same_station":True}),
  ("M8_norev", "M-8 去反向班次利用", {"no_reverse":True}),
  ("M9_noreuse","M-9 去多轮无人机复用", {"no_reuse":True}),
]

def hv2d(front, rf1, rf2):
    """2D最小化超体积: 参考点(rf1,rf2),前沿点按f1升序逐矩形累加"""
    pts=sorted([(p[0],p[1]) for p in front if p[0]<=rf1 and p[1]<=rf2])
    if not pts: return 0.0
    hv=0.0; prev_f1=rf1
    # 从最大f1(最小f2)向左扫: 标准做法按f2升序
    pts=sorted(pts, key=lambda z:z[1])  # f2升序
    prev_f2=rf2
    # 用阶梯: 按f1升序,维护当前最优f2下界
    pts2=sorted(pts)  # f1升序
    best_f2=rf2; x_prev=rf1
    for f1,f2 in sorted(pts2, key=lambda z:-z[0]):  # f1降序
        if f2<best_f2:
            hv += (x_prev-f1)*(rf2-f2) if False else 0
    # 简洁正确法: 非支配点按f1升序,矩形宽=(下一点f1 - 本点f1)... 用参考点法
    nd=sorted(pts2)
    hv=0.0; last_f1=rf1
    for f1,f2 in sorted(nd, key=lambda z:z[1]):   # f2升序遍历
        if f1<last_f1:
            hv += (last_f1-f1)*(rf2-f2)
            last_f1=f1
    return hv

DATA="data_case"
runs={}
print("=== M组消融: 逐项求解 ===")
for key,label,abl in ABLATIONS:
    r=solve_core.run(DATA, abl, npts=9, verbose=False, tl=120)
    runs[key]=dict(label=label, abl=abl, res=r)
    if r.get("feasible"):
        print("  %-12s R_feas=%d 前沿%d min_f1=%.1f min_f2=%.3f" % (
            key, r["R_feasible"], len(r["pareto"]), r["min_f1"], r["min_f2"]))
    else:
        print("  %-12s 不可行/无解 R_feas=%d" % (key, r.get("R_feasible",-1)))

# 统一HV参考点: 全局 f1_max/f2_max ×1.05
allpts=[p for k,v in runs.items() if v["res"].get("feasible") for p in v["res"]["pareto"]]
rf1=max(p[0] for p in allpts)*1.05; rf2=max(p[1] for p in allpts)*1.05
base_hv=hv2d(runs["baseline"]["res"]["pareto"], rf1, rf2)

# 汇总
rows=[]
for key,label,abl in ABLATIONS:
    r=runs[key]["res"]
    if not r.get("feasible"):
        rows.append((key,label,None,None,None,None,None)); continue
    hv=hv2d(r["pareto"], rf1, rf2)
    drop=(base_hv-hv)/base_hv*100 if base_hv>0 else 0.0
    nk=r.get("nk_minf1",{})
    rows.append((key,label,hv,drop,r["min_f1"],r["min_f2"],
                 "K1=%d K2=%d K3=%d"%(int(nk.get("K1",0)),int(nk.get("K2",0)),int(nk.get("K3",0)))))

print("\n=== HV下降表 (参考点 rf1=%.1f rf2=%.3f, base_HV=%.1f) ==="%(rf1,rf2,base_hv))
print("%-12s %-24s %10s %8s %9s %9s"%("key","机制","HV","HV降%","min_f1","min_f2"))
for key,label,hv,drop,mf1,mf2,nk in rows:
    if hv is None: print("%-12s %-24s %10s"%(key,label,"不可行")); continue
    print("%-12s %-24s %10.1f %7.1f%% %9.1f %9.3f"%(key,label,hv,drop,mf1,mf2))

json.dump({"ref_point":[rf1,rf2],"base_hv":base_hv,
           "rows":[{"key":k,"label":l,"hv":hv,"hv_drop_pct":d,"min_f1":mf1,"min_f2":mf2,"nk_minf1":nk} for k,l,hv,d,mf1,mf2,nk in rows]},
          open(os.path.join(os.path.dirname(__file__),DATA,"ablation_M_result.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("\n结果已存 data_case/ablation_M_result.json")
