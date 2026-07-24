#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
容量保真机制 plan-then-validate 验证 (M-1/M-2/M-3)
思路: 用松弛/粗化模型求 min-f1 计划 → 拿真实逐区段容量核验 → 量化超载区段数+最大超载+成本低估%。
M-1 日总容量 / M-2 去货物容量  用 data_cargo_tight (Q̄=25紧,H̄松)
M-3 去搭载位                   用 data_slot_tight (H̄=1紧,Q̄松)
输出 plan_validate_result.json + 中文摘要。
"""
import json, os, io, sys
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding='utf-8')
import solve_core

def validate(res):
    """核验计划在真实逐区段容量下的超载情况"""
    rc=res["real_cargo"]; rs=res["real_slot"]; segQ=res["segQ"]; segH=res["segH"]
    cargo_viol=[]; slot_viol=[]
    for sg,load in rc.items():
        cap=segQ.get(sg,1e18)
        if load>cap+1e-6: cargo_viol.append((sg,round(load,1),cap,round(load-cap,1)))
    for sg,use in rs.items():
        cap=segH.get(sg,1e18)
        if use>cap+1e-6: slot_viol.append((sg,round(use,1),cap,round(use-cap,1)))
    return cargo_viol, slot_viol

def run_pv(dirname, abl, label):
    a=dict(abl); a["plan_detail"]=True
    res=solve_core.run(dirname, a, verbose=False, tl=150)
    if not res.get("feasible"):
        return dict(label=label, feasible=False)
    cv,sv=validate(res)
    return dict(label=label, feasible=True, min_f1=res["min_f1"], min_f2=res["min_f2"],
                cols=res["cols"], nk=res["nk"], cargo_viol=cv, slot_viol=sv,
                n_cargo_viol=len(cv), n_slot_viol=len(sv),
                max_cargo_over=max([v[3] for v in cv],default=0.0),
                max_slot_over=max([v[3] for v in sv],default=0.0))

OUT={}
# ---- cargo_tight: 完整(逐区段) vs M-1(日总) vs M-2(去容量) ----
print("=== cargo_tight (Q̄=25紧): 完整逐区段 vs M-1日总 vs M-2去容量 ===")
base_c=run_pv("data_cargo_tight", {}, "完整模型(逐区段容量)")
m1=run_pv("data_cargo_tight", {"cap_mode":"daily"}, "M-1 日总容量替代逐区段")
m2=run_pv("data_cargo_tight", {"cap_mode":"none"},  "M-2 去逐区段货物容量")
OUT["cargo_tight"]={"baseline":base_c,"M1_daily":m1,"M2_nocap":m2}
base_cost=base_c["min_f1"] if base_c["feasible"] else None
for tag,r in [("完整",base_c),("M-1日总",m1),("M-2去容量",m2)]:
    if not r["feasible"]: print("  %-10s 不可行"%tag); continue
    under = (base_cost-r["min_f1"])/base_cost*100 if base_cost else 0
    print("  %-10s min_f1=%.1f(乐观,低估真实成本%.1f%%) 超载区段=%d 最大超载=%.1fkg"%(
        tag, r["min_f1"], under, r["n_cargo_viol"], r["max_cargo_over"]))

# ---- slot_tight: 完整(有搭载位) vs M-3(去搭载位) ----
print("\n=== slot_tight (H̄=1紧): 完整有搭载位 vs M-3去搭载位 ===")
base_s=run_pv("data_slot_tight", {}, "完整模型(有搭载位)")
m3=run_pv("data_slot_tight", {"no_slot":True}, "M-3 去搭载位")
OUT["slot_tight"]={"baseline":base_s,"M3_noslot":m3}
base_scost=base_s["min_f1"] if base_s["feasible"] else None
for tag,r in [("完整",base_s),("M-3去搭载位",m3)]:
    if not r["feasible"]: print("  %-12s 不可行"%tag); continue
    under = (base_scost-r["min_f1"])/base_scost*100 if base_scost else 0
    print("  %-12s min_f1=%.1f(低估真实成本%.1f%%) 搭载位超限区段=%d 最大超限=%.1f位"%(
        tag, r["min_f1"], under, r["n_slot_viol"], r["max_slot_over"]))

json.dump(OUT, open(os.path.join(os.path.dirname(__file__),"data_cargo_tight","plan_validate_result.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("\n结果已存 data_cargo_tight/plan_validate_result.json")
print("\n=== 管理启示解读 ===")
if m1["feasible"] and m1["n_cargo_viol"]>0:
    print("M-1: 按日总容量排产 → %d个区段超载(最大%.1fkg),成本被低估%.1f%% → 必须逐班次建模容量"%(
        m1["n_cargo_viol"],m1["max_cargo_over"],(base_cost-m1["min_f1"])/base_cost*100 if base_cost else 0))
if m2["feasible"] and m2["n_cargo_viol"]>0:
    print("M-2: 完全忽略货运容量 → %d个区段超载(最大%.1fkg) → 货运容量是真实瓶颈"%(m2["n_cargo_viol"],m2["max_cargo_over"]))
if m3["feasible"] and m3["n_slot_viol"]>0:
    print("M-3: 忽略搭载位 → %d个区段搭载位超限(最大%.1f位) → 搭载位是独立于货运容量的第二瓶颈"%(m3["n_slot_viol"],m3["max_slot_over"]))
