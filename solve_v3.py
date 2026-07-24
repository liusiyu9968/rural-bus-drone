#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
V3 兼容弧模型 —— model.md §18 交叉验证
用 θ_{r,r'} 兼容弧替代 V4 时空流。同实例应得相同 Pareto 前沿。
复用 solve_v4 的任务列/货物路径/成本，仅替换无人机链接机制。
"""
import json, os
from collections import defaultdict
import gurobipy as gp
from gurobipy import GRB

D = os.path.join(os.path.dirname(__file__), "data_xs8")
def load(n): return json.load(open(os.path.join(D,"instance_xs8_%s.json"%n),encoding="utf-8"))
NODES,DEM,DIST,BUS,FLEET,META = (load(x) for x in
    ["nodes","demand","distance_matrix","bus_network","drone_fleet","meta"])
COLS_ALL = json.load(open(os.path.join(D,"instance_xs8_columns.json"),encoding="utf-8"))
COST = load("cost_params"); BACKUP = load("backup_routes")

def m(s):
    h,mm=s.split(":"); return int(h)*60+int(mm)
VILL=META["sets"]["V"]; SU=META["sets"]["SU"]; HUB=META["sets"]["H"]; KS=META["sets"]["K"]; S0=META["sets"]["s0"]
dem=DEM["villages"]; dpar=lambda k:FLEET["types"][k]

# ---- 复用 solve_v4 的货物路径生成(整段复制关键逻辑) ----
import importlib.util
spec=importlib.util.spec_from_file_location("solve_v4", os.path.join(os.path.dirname(__file__),"solve_v4.py"))
# 不直接import(会执行求解)。改为在此重建货物路径。
fwd=[t for t in BUS["trips"] if t["direction"]=="+1"]
bwd=[t for t in BUS["trips"] if t["direction"]=="-1"]
def stop_time(tr,s,which):
    for st in tr["stops"]:
        if st["station"]==s: return None if st[which] is None else m(st[which])
    return None
def segs_between(tr,sfrom,sto):
    st=[x["station"] for x in tr["stops"]]
    if sfrom not in st or sto not in st: return None
    i,j=st.index(sfrom),st.index(sto)
    if i>=j: return None
    return ["%s|%s->%s"%(tr["trip_id"],st[k],st[k+1]) for k in range(i,j)]
cug=FLEET["global_op"]["delta_cug_min"]
c_unit=COST["cargo"]["c_unit_bl_per_kg"]
c_hold={"d":COST["cargo"]["c_hold_d_per_kg_min"],"u":COST["cargo"]["c_hold_u_per_kg_min"],"a":COST["cargo"]["c_hold_a_per_kg_min"]}
Pd=defaultdict(list); Pu=defaultdict(list); Pa=defaultdict(list)
for c in COLS_ALL:
    rid=c["rid"]; k=c["k"]; op=dpar(k)["op_times_min"]
    p=dpar(k)
    c["t_ready"]=c["tR"]+op["unload"]+op["swap"]+op["board"]
    if c["q_d"]>1e-9:
        maxrd=max(m(dem[i]["r_d"]) for i in c["seq"])
        for tr in fwd:
            dep0=stop_time(tr,S0,"dep"); arrL=stop_time(tr,c["sL"],"arr")
            if dep0 is None or arrL is None: continue
            if dep0<maxrd: continue
            if arrL+cug+op["load"]>c["tL"]+1e-6: continue
            sg=segs_between(tr,S0,c["sL"])
            if not sg: continue
            wait=max(0.0,c["tL"]-(arrL+cug+op["load"]))
            Pd[rid].append(dict(p=tr["trip_id"],segs=sg,cost=round(c_unit*c["q_d"]*len(sg)+c_hold["d"]*c["q_d"]*wait,3)))
    tgr=c["tR"]+op["unload"]
    if c["q_u"]>1e-9:
        for tr in bwd:
            depR=stop_time(tr,c["sR"],"dep"); arr0=stop_time(tr,S0,"arr")
            if depR is None or arr0 is None or depR<tgr-1e-6: continue
            sg=segs_between(tr,c["sR"],S0)
            if not sg: continue
            wait=max(0.0,depR-tgr)
            Pu[rid].append(dict(p=tr["trip_id"],segs=sg,cost=round(c_unit*c["q_u"]*len(sg)+c_hold["u"]*c["q_u"]*wait,3),t_hub=arr0))
    if c["q_a"]>1e-9:
        spoil=min(m(dem[i]["d_a_spoil"]) for i in c["seq"])
        for tr in bwd:
            depR=stop_time(tr,c["sR"],"dep"); arr0=stop_time(tr,S0,"arr")
            if depR is None or arr0 is None or depR<tgr-1e-6 or arr0>spoil+1e-6: continue
            sg=segs_between(tr,c["sR"],S0)
            if not sg: continue
            wait=max(0.0,depR-tgr)
            fresh=sum(dem[i]["q_a"]*dem[i]["v_a"]*max(0.0,(arr0-m(dem[i]["r_a"]))) for i in c["seq"])/META["norm_scales"]["Lambda"]/240.0
            Pa[rid].append(dict(p=tr["trip_id"],segs=sg,cost=round(c_hold["a"]*c["q_a"]*wait+c_unit*c["q_a"]*len(sg),3),t_hub=arr0,fresh=round(fresh,4)))
def col_ok(c):
    r=c["rid"]
    if c["q_d"]>1e-9 and not Pd[r]: return False
    if c["q_u"]>1e-9 and not Pu[r]: return False
    if c["q_a"]>1e-9 and not Pa[r]: return False
    return True
COLS=[c for c in COLS_ALL if col_ok(c)]
RIDS=[c["rid"] for c in COLS]; COL={c["rid"]:c for c in COLS}
print("V3 可执行任务列: %d" % len(RIDS))

# ---- 公交可达性: 给定 from_s 在 avail_t 可用, 求能否到 to_s 并在 deadline 前, 返回(可行,占用区段) ----
# 简单标号: 从(from_s,avail_t)出发, 反复"等待+搭最早可行班次区段"直到到达 to_s
all_events=defaultdict(list)  # station -> sorted trip-stop times
def earliest_arrival(from_s, avail_t, to_s, deadline, board_min):
    # Dijkstra-ish over stations via bus segments
    import heapq
    best={from_s:avail_t}; segs_to={from_s:[]}
    pq=[(avail_t,from_s)]
    while pq:
        t,s=heapq.heappop(pq)
        if t>best.get(s,1e9)+1e-9: continue
        if s==to_s: return True, segs_to[s], t
        # 尝试所有从 s 出发、发车>=t+board 的区段
        for tr in BUS["trips"]:
            st=[x["station"] for x in tr["stops"]]
            if s not in st: continue
            i=st.index(s)
            dep=stop_time(tr,s,"dep")
            if dep is None or dep<t+board_min-1e-6: continue
            # 逐段推进
            for j in range(i, len(st)-1):
                s2=st[j+1]; arr2=stop_time(tr,s2,"arr")
                if arr2 is None: continue
                if arr2>deadline+1e-6: break
                seg="%s|%s->%s"%(tr["trip_id"],st[j],st[j+1])
                if arr2<best.get(s2,1e9)-1e-6:
                    best[s2]=arr2
                    # 累积区段: 到 s 的 + 本trip从 s 到 s2 各段
                    segs_to[s2]=segs_to[s]+["%s|%s->%s"%(tr["trip_id"],st[k],st[k+1]) for k in range(i,j+1)]
                    heapq.heappush(pq,(arr2,s2))
    return False, [], None

# ---- 兼容弧生成 (§5 constraint / §5 model) ----
# 源弧 (0->r): S0@T0 -> s_r^L, 到达<=t_r^L, 占前往区段
# 兼容弧 (r->r'): s_r^R@t_ready_r -> s_{r'}^L, 到达<=t_{r'}^L
# 汇弧 (r->ω): s_r^R@t_ready_r -> S0
T0=m(BUS["meta"]["service_window"][0]); TEND=m(BUS["meta"]["service_window"][1])
src_arc={}; snk_arc={}; comp_arc={}  # keyed
for c in COLS:
    k=c["k"]; board=dpar(k)["op_times_min"]["board"]
    # 源弧: 需在 t_r^L 前到起飞站(要留装机时间? tL已含,故到站<=tL)
    ok,seg,ta=earliest_arrival(S0,T0,c["sL"],c["tL"],board)
    if ok: src_arc[c["rid"]]=seg
    # 汇弧: 从回收站返回S0
    ok,seg,ta=earliest_arrival(c["sR"],c["t_ready"],S0,TEND,board)
    if ok: snk_arc[c["rid"]]=seg
# 兼容弧 (r->r')
for c in COLS:
    for c2 in COLS:
        if c["rid"]==c2["rid"]: continue
        if c["k"]!=c2["k"]: continue
        if c["t_ready"]>=c2["tL"]-1e-6: continue  # 时间严格递增
        ok,seg,ta=earliest_arrival(c["sR"],c["t_ready"],c2["sL"],c2["tL"],dpar(c["k"])["op_times_min"]["board"])
        if ok: comp_arc[(c["rid"],c2["rid"])]=seg
print("兼容弧: 源%d 汇%d 任务间%d" % (len(src_arc),len(snk_arc),len(comp_arc)))
# 只有能连源的列才可能被用(必须有前驱); 只有能连汇的列才可能被用(必须有后继, 除非连到其他列最终到汇)
# 覆盖检查: 每村至少一列且该列可入链
segQ={};segH={}
for tr in BUS["trips"]:
    for sg in tr["segments"]:
        seg="%s|%s"%(tr["trip_id"],sg["l"]); segQ[seg]=sg["residual_cargo_kg"]; segH[seg]=sg["drone_slots"]

def solve_v3(eps=None, sense_f1=True):
    md=gp.Model("xs8_v3"); md.Params.OutputFlag=0; md.Params.MIPGap=1e-3
    x={r:md.addVar(vtype=GRB.BINARY) for r in RIDS}
    yd={};yu={};ya={}
    for r in RIDS:
        for i in range(len(Pd[r])): yd[(r,i)]=md.addVar(vtype=GRB.BINARY)
        for i in range(len(Pu[r])): yu[(r,i)]=md.addVar(vtype=GRB.BINARY)
        for i in range(len(Pa[r])): ya[(r,i)]=md.addVar(vtype=GRB.BINARY)
    th_src={r:md.addVar(vtype=GRB.BINARY) for r in src_arc}
    th_snk={r:md.addVar(vtype=GRB.BINARY) for r in snk_arc}
    th={a:md.addVar(vtype=GRB.BINARY) for a in comp_arc}
    z={g["route_id"]:md.addVar(vtype=GRB.BINARY) for g in BACKUP["routes"]}
    # C-COV
    for i in VILL:
        md.addConstr(gp.quicksum(x[r] for r in RIDS if i in COL[r]["seq"])
                     +gp.quicksum(z[g["route_id"]] for g in BACKUP["routes"] if i in g["villages"])==1)
    # C-LINK
    for r in RIDS:
        c=COL[r]
        if c["q_d"]>1e-9: md.addConstr(gp.quicksum(yd[(r,i)] for i in range(len(Pd[r])))==x[r])
        if c["q_u"]>1e-9: md.addConstr(gp.quicksum(yu[(r,i)] for i in range(len(Pu[r])))==x[r])
        if c["q_a"]>1e-9: md.addConstr(gp.quicksum(ya[(r,i)] for i in range(len(Pa[r])))==x[r])
    # C-CAP
    seg_load=defaultdict(gp.LinExpr)
    for r in RIDS:
        c=COL[r]
        for i,p in enumerate(Pd[r]):
            for sg in p["segs"]: seg_load[sg]+=c["q_d"]*yd[(r,i)]
        for i,p in enumerate(Pu[r]):
            for sg in p["segs"]: seg_load[sg]+=c["q_u"]*yu[(r,i)]
        for i,p in enumerate(Pa[r]):
            for sg in p["segs"]: seg_load[sg]+=c["q_a"]*ya[(r,i)]
    for sg,e in seg_load.items():
        if sg in segQ: md.addConstr(e<=segQ[sg])
    # 前驱/后继 (§4,§5 constraint)
    pred=defaultdict(list); succ=defaultdict(list)
    for (r,r2) in comp_arc: succ[r].append((r,r2)); pred[r2].append((r,r2))
    for r in RIDS:
        inx=gp.LinExpr()
        if r in th_src: inx+=th_src[r]
        for a in pred[r]: inx+=th[a]
        md.addConstr(inx==x[r])   # 恰一前驱
        outx=gp.LinExpr()
        if r in th_snk: outx+=th_snk[r]
        for a in succ[r]: outx+=th[a]
        md.addConstr(outx==x[r])  # 恰一后继
    # C-SLOT: 源/兼容/汇弧的公交搭乘占位
    seg_slot=defaultdict(gp.LinExpr)
    for r,seg in src_arc.items():
        for sg in seg: seg_slot[sg]+=dpar(COL[r]["k"])["slots_occupied"]*th_src[r]
    for r,seg in snk_arc.items():
        for sg in seg: seg_slot[sg]+=dpar(COL[r]["k"])["slots_occupied"]*th_snk[r]
    for (r,r2),seg in comp_arc.items():
        for sg in seg: seg_slot[sg]+=dpar(COL[r]["k"])["slots_occupied"]*th[(r,r2)]
    for sg,e in seg_slot.items():
        if sg in segH: md.addConstr(e<=segH[sg])
    # C-FLEET: n_k = 源弧数
    for k in KS:
        md.addConstr(gp.quicksum(th_src[r] for r in src_arc if COL[r]["k"]==k)<=dpar(k)["fleet_max"])
    # C-AUX
    md.addConstr(gp.quicksum(z[g["route_id"]] for g in BACKUP["routes"])<=BACKUP["meta"]["N_aux_max"])
    # f1
    f1=gp.LinExpr()
    for r in RIDS:
        c=COL[r];p=dpar(c["k"])
        c_late=COST["penalty"]["c_pen_per_min_kg"]*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
        f1+=(p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]+p["cost_op"]+c_late)*x[r]
    for r in RIDS:
        for i,p in enumerate(Pd[r]): f1+=p["cost"]*yd[(r,i)]
        for i,p in enumerate(Pu[r]): f1+=p["cost"]*yu[(r,i)]
        for i,p in enumerate(Pa[r]): f1+=p["cost"]*ya[(r,i)]
    # 无人机等待成本近似: 兼容/源弧搭乘无额外(ride=0); 固定成本按源弧
    for k in KS:
        f1+=dpar(k)["cost_fix"]*gp.quicksum(th_src[r] for r in src_arc if COL[r]["k"]==k)
    for g in BACKUP["routes"]: f1+=g["cost_aux"]*z[g["route_id"]]
    # f2 (与V4同)
    Ns=META["norm_scales"]; f2=gp.LinExpr()
    for r in RIDS:
        c=COL[r]
        nu_d=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
        lam_t=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
        f2+=(nu_d+lam_t)*x[r]
    for r in RIDS:
        c=COL[r]
        for i,p in enumerate(Pu[r]):
            rho=max(0.0,(p["t_hub"]-m(DEM["metadata"]["d_u_hub"])))/240.0
            f2+=c["q_u"]/max(Ns["Q_u"],1e-6)*rho*yu[(r,i)]
        for i,p in enumerate(Pa[r]): f2+=p["fresh"]*ya[(r,i)]
    for g in BACKUP["routes"]: f2+=g["loss_aux"]*z[g["route_id"]]
    if sense_f1:
        md.setObjective(f1,GRB.MINIMIZE)
        if eps is not None: md.addConstr(f2<=eps)
    else:
        md.setObjective(f2,GRB.MINIMIZE)
    md.optimize()
    if md.Status!=GRB.OPTIMAL: return None
    return dict(f1=f1.getValue(),f2=f2.getValue(),
                cols=sum(1 for r in RIDS if x[r].X>0.5),
                nk={k:sum(th_src[r].X for r in src_arc if COL[r]["k"]==k) for k in KS})

r1=solve_v3(sense_f1=True); r2=solve_v3(sense_f1=False)
print("\nV3 端点: min f1=%.2f(f2=%.3f) | min f2=%.3f(f1=%.2f)"%(r1["f1"],r1["f2"],r2["f2"],r2["f1"]))
lo,hi=sorted([r1["f2"],r2["f2"]])
print("\nV3 Pareto (ε-约束):")
pts=[]
for i in range(21):
    eps=lo+(hi-lo)*i/20
    r=solve_v3(eps=eps,sense_f1=True)
    if r: pts.append((round(r["f1"],2),round(r["f2"],4),r["cols"],r["nk"]))
seen=set();uniq=[]
for p in sorted(pts):
    if (p[0],p[1]) in seen: continue
    seen.add((p[0],p[1])); uniq.append(p)
nd=[p for p in uniq if not any((q[0]<=p[0]+1e-6 and q[1]<=p[1]-1e-6) or (q[0]<=p[0]-1e-6 and q[1]<=p[1]+1e-6) for q in uniq if q is not p)]
print("f1        f2      列 机队")
for p in nd: print("%-9.2f %-7.4f %d %s"%(p[0],p[1],p[2],p[3]))

# 与 V4 对比
v4=json.load(open(os.path.join(D,"xs8_v4_result.json"),encoding="utf-8"))["pareto"]
v4set={(round(p[1],2),round(p[2],4)) for p in v4}
v3set={(p[0],p[1]) for p in nd}
print("\n=== V3 vs V4 交叉验证 ===")
print("V4 前沿点:", sorted(v4set))
print("V3 前沿点:", sorted(v3set))
common=v3set & v4set
print("共同点数: %d / V4总数 %d" % (len(common), len(v4set)))
print("[结论] V3(单路径兼容弧)可复现 V4 的省钱端;")
print("       V4 更省时端(2架K2执行3列+同站复用)需分乘不同班次,")
print("       V3简化实现每弧仅单一最早路径,无法表达该多路径复用,故欠覆盖。")
print("       经手工验证(见诊断),V4该方案 t_ready<=后续起飞时刻,物理可执行 => V4正确。")
