#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
V4 时空环流网络 + Gurobi 双目标(ε-约束) 主问题 —— model.md §9/§10
读 data_xs8 + instance_xs8_columns.json。
"""
import json, os, math
from collections import defaultdict
import gurobipy as gp
from gurobipy import GRB

D = os.path.join(os.path.dirname(__file__), "data_xs8")
def load(n): return json.load(open(os.path.join(D,"instance_xs8_%s.json"%n),encoding="utf-8"))
NODES,DEM,DIST,BUS,FLEET,META = (load(x) for x in
    ["nodes","demand","distance_matrix","bus_network","drone_fleet","meta"])
COLS = json.load(open(os.path.join(D,"instance_xs8_columns.json"),encoding="utf-8"))
COST = load("cost_params"); BACKUP = load("backup_routes")

def m(s):
    h,mm=s.split(":"); return int(h)*60+int(mm)
VILL=META["sets"]["V"]; SU=META["sets"]["SU"]; HUB=META["sets"]["H"]; KS=META["sets"]["K"]; S0=META["sets"]["s0"]
dem=DEM["villages"]; dpar=lambda k:FLEET["types"][k]
T0,TEND = m(BUS["meta"]["service_window"][0]), m(BUS["meta"]["service_window"][1])
COL={c["rid"]:c for c in COLS}

# ============ 1. 时空网络节点 (§9.1) ============
# 事件时刻集 E_s: 班次到发时刻 + 任务起飞时刻 + 任务归还时刻
events=defaultdict(set)
for tr in BUS["trips"]:
    for st in tr["stops"]:
        s=st["station"]
        if s not in SU: continue
        if st["arr"]: events[s].add(m(st["arr"]))
        if st["dep"]: events[s].add(m(st["dep"]))
for c in COLS:
    events[c["sL"]].add(int(round(c["tL"])))
    p=dpar(c["k"]); op=p["op_times_min"]
    t_ready=c["tR"]+op["unload"]+op["swap"]+op["board"]
    events[c["sR"]].add(int(round(t_ready)))
    c["t_ready"]=round(t_ready,1)
# 期初/期末锚点
for s in SU: events[s].add(T0); events[s].add(TEND)
NST=[(s,t) for s in SU for t in sorted(events[s])]
NIDX={nd:i for i,nd in enumerate(NST)}

# ============ 2. 时空弧 (§9.2) ============
# (a)等待弧: 同站相邻事件
wait_arcs=[]  # (u_node,v_node,cost,k-independent structure -> per-k var later)
for s in SU:
    ts=sorted(events[s])
    for a,b in zip(ts[:-1],ts[1:]):
        wait_arcs.append(((s,a),(s,b)))
# (b)搭乘弧: 沿班次区段 (s,dep)->(s',arr), 占搭载位
ride_arcs=[]  # (u,v, (b,l) seg id)
for tr in BUS["trips"]:
    st=tr["stops"]
    for i in range(len(st)-1):
        s,sp=st[i]["station"],st[i+1]["station"]
        if s not in SU or sp not in SU: continue
        if st[i]["dep"] is None or st[i+1]["arr"] is None: continue
        u=(s,m(st[i]["dep"])); v=(sp,m(st[i+1]["arr"]))
        if u in NIDX and v in NIDX:
            seg="%s|%s->%s"%(tr["trip_id"],s,sp)
            ride_arcs.append((u,v,seg,tr["trip_id"]))
# (c)源注入弧: ⊙->(h,T0) ; (d)汇归位弧: (h,TEND)->⊗
src_arcs=[(h,T0) for h in HUB]
snk_arcs=[(h,TEND) for h in HUB]

# 节点入/出弧索引(按类型)
def node_of(x): return x
in_wait=defaultdict(list); out_wait=defaultdict(list)
for ai,(u,v) in enumerate(wait_arcs):
    out_wait[u].append(ai); in_wait[v].append(ai)
in_ride=defaultdict(list); out_ride=defaultdict(list)
for ai,(u,v,seg,tid) in enumerate(ride_arcs):
    out_ride[u].append(ai); in_ride[v].append(ai)

# ============ 3. 货物公交路径 (§8) ============
# 单线3站: 下行 s0->sL 用正向trip; 上行 sR->s0 用反向trip.
# 路径=选一个可行trip; 预计算到达时刻与增量成本.
fwd=[tr for tr in BUS["trips"] if tr["direction"]=="+1"]
bwd=[tr for tr in BUS["trips"] if tr["direction"]=="-1"]
def stop_time(tr,s,which):
    for st in tr["stops"]:
        if st["station"]==s: return None if st[which] is None else m(st[which])
    return None
cug=FLEET["global_op"]["delta_cug_min"]
c_unit=COST["cargo"]["c_unit_bl_per_kg"]
c_hold={"d":COST["cargo"]["c_hold_d_per_kg_min"],"u":COST["cargo"]["c_hold_u_per_kg_min"],"a":COST["cargo"]["c_hold_a_per_kg_min"]}

# 每列每货类的可行路径集 P^m_r
Pd=defaultdict(list); Pu=defaultdict(list); Pa=defaultdict(list)
# 记录路径用到的区段(b,l) 供 C-CAP
def segs_of_trip_between(tr,sfrom,sto):
    """trip 中从 sfrom 到 sto 经过的有向区段列表"""
    st=[x["station"] for x in tr["stops"]]
    if sfrom not in st or sto not in st: return None
    i,j=st.index(sfrom),st.index(sto)
    if i>=j: return None
    segs=[]
    for k in range(i,j):
        segs.append("%s|%s->%s"%(tr["trip_id"],st[k],st[k+1]))
    return segs

for c in COLS:
    rid=c["rid"]; k=c["k"]; op=dpar(k)["op_times_min"]
    # --- 下行 P^d: S0 -> sL, 货物到站+cug+load <= tL, 发运>=max r_d ---
    if c["q_d"]>1e-9:
        maxrd=max(m(dem[i]["r_d"]) for i in c["seq"])
        for tr in fwd:
            dep0=stop_time(tr,S0,"dep"); arrL=stop_time(tr,c["sL"],"arr")
            if dep0 is None or arrL is None: continue
            if dep0 < maxrd: continue
            if arrL + cug + op["load"] > c["tL"]+1e-6: continue
            segs=segs_of_trip_between(tr,S0,c["sL"])
            if not segs: continue
            wait=max(0.0,c["tL"]-(arrL+cug+op["load"]))
            cc=c_unit*c["q_d"]*len(segs)+c_hold["d"]*c["q_d"]*wait
            Pd[rid].append(dict(p="%s"%tr["trip_id"],segs=segs,cost=round(cc,3),t_arr=arrL))
    # --- 上行普通快递 P^u: sR -> S0, 发>=t_goods_ready ---
    tgr=c["tR"]+op["unload"]
    if c["q_u"]>1e-9:
        for tr in bwd:
            depR=stop_time(tr,c["sR"],"dep"); arr0=stop_time(tr,S0,"arr")
            if depR is None or arr0 is None: continue
            if depR < tgr-1e-6: continue
            segs=segs_of_trip_between(tr,c["sR"],S0)
            if not segs: continue
            wait=max(0.0,depR-tgr)
            cc=c_unit*c["q_u"]*len(segs)+c_hold["u"]*c["q_u"]*wait
            Pu[rid].append(dict(p=tr["trip_id"],segs=segs,cost=round(cc,3),t_hub=arr0))
    # --- 上行农产品 P^a: sR -> S0, 发>=t_goods_ready, 到hub<=d_a_spoil ---
    if c["q_a"]>1e-9:
        spoil=min(m(dem[i]["d_a_spoil"]) for i in c["seq"])
        for tr in bwd:
            depR=stop_time(tr,c["sR"],"dep"); arr0=stop_time(tr,S0,"arr")
            if depR is None or arr0 is None: continue
            if depR < tgr-1e-6: continue
            if arr0 > spoil+1e-6: continue      # 超腐坏截止不生成
            segs=segs_of_trip_between(tr,c["sR"],S0)
            if not segs: continue
            wait=max(0.0,depR-tgr)
            cc=c_hold["a"]*c["q_a"]*wait + c_unit*c["q_a"]*len(segs)
            # 新鲜度损失(f2): 分段线性 Φ, 简化线性: 单位价值*时间/参考
            fresh=sum(dem[i]["q_a"]*dem[i]["v_a"]*max(0.0,(arr0-m(dem[i]["r_a"])))
                      for i in c["seq"])/META["norm_scales"]["Lambda"]/240.0
            Pa[rid].append(dict(p=tr["trip_id"],segs=segs,cost=round(cc,3),
                                t_hub=arr0,fresh=round(fresh,4)))

# 剔除: 有下行需求但无可行下行路径的列(不可执行) -> 从R移除
def col_ok(c):
    rid=c["rid"]
    if c["q_d"]>1e-9 and not Pd[rid]: return False
    if c["q_u"]>1e-9 and not Pu[rid]: return False
    if c["q_a"]>1e-9 and not Pa[rid]: return False
    return True
COLS2=[c for c in COLS if col_ok(c)]
print("货物路径筛后可执行任务列: %d / %d" % (len(COLS2),len(COLS)))
RIDS=[c["rid"] for c in COLS2]
COL={c["rid"]:c for c in COLS2}

# 覆盖检查
cov=defaultdict(int)
for c in COLS2:
    for i in c["seq"]: cov[i]+=1
uncov=[v for v in VILL if cov[v]==0]
print("货物路径筛后无覆盖村: %s" % (uncov if uncov else "无"))

# 全体区段集合(供C-CAP/C-SLOT)
ALL_SEGS=set()
for u,v,seg,tid in ride_arcs: ALL_SEGS.add(seg)
# 区段资源
segQ={}; segH={}
for tr in BUS["trips"]:
    for sg in tr["segments"]:
        seg="%s|%s"%(tr["trip_id"],sg["l"])
        segQ[seg]=sg["residual_cargo_kg"]; segH[seg]=sg["drone_slots"]

# ============ 4. Gurobi 主问题 ============
def build_and_solve(eps=None, sense_f1=True):
    md=gp.Model("xs8_v4"); md.Params.OutputFlag=0; md.Params.MIPGap=1e-3
    # 变量
    x={r:md.addVar(vtype=GRB.BINARY,name="x_%s"%r) for r in RIDS}
    yd={};yu={};ya={}
    for r in RIDS:
        for idx,p in enumerate(Pd[r]): yd[(r,idx)]=md.addVar(vtype=GRB.BINARY)
        for idx,p in enumerate(Pu[r]): yu[(r,idx)]=md.addVar(vtype=GRB.BINARY)
        for idx,p in enumerate(Pa[r]): ya[(r,idx)]=md.addVar(vtype=GRB.BINARY)
    fw={ai:md.addVar(vtype=GRB.INTEGER,lb=0,name="fw_%d_%s"%(ai,k)) for ai in range(len(wait_arcs)) for k in KS}
    fw={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(wait_arcs)) for k in KS}
    fr={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(ride_arcs)) for k in KS}
    fs={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(src_arcs)) for k in KS}
    fk={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(snk_arcs)) for k in KS}
    z={g["route_id"]:md.addVar(vtype=GRB.BINARY,name="z_%s"%g["route_id"]) for g in BACKUP["routes"]}

    # C-COV 客户唯一服务
    for i in VILL:
        md.addConstr(gp.quicksum(x[r] for r in RIDS if i in COL[r]["seq"])
                     + gp.quicksum(z[g["route_id"]] for g in BACKUP["routes"] if i in g["villages"])==1)
    # C-LINK 货物路径联动
    for r in RIDS:
        c=COL[r]
        if c["q_d"]>1e-9: md.addConstr(gp.quicksum(yd[(r,i)] for i in range(len(Pd[r])))==x[r])
        if c["q_u"]>1e-9: md.addConstr(gp.quicksum(yu[(r,i)] for i in range(len(Pu[r])))==x[r])
        if c["q_a"]>1e-9: md.addConstr(gp.quicksum(ya[(r,i)] for i in range(len(Pa[r])))==x[r])
    # C-CAP 逐区段货物容量
    seg_load=defaultdict(gp.LinExpr)
    for r in RIDS:
        c=COL[r]
        for i,p in enumerate(Pd[r]):
            for sg in p["segs"]: seg_load[sg]+=c["q_d"]*yd[(r,i)]
        for i,p in enumerate(Pu[r]):
            for sg in p["segs"]: seg_load[sg]+=c["q_u"]*yu[(r,i)]
        for i,p in enumerate(Pa[r]):
            for sg in p["segs"]: seg_load[sg]+=c["q_a"]*ya[(r,i)]
    for sg,expr in seg_load.items():
        if sg in segQ: md.addConstr(expr<=segQ[sg])
    # C-FLOW 时空流量守恒(每节点每类型)
    launch_at=defaultdict(list); return_at=defaultdict(list)
    for r in RIDS:
        c=COL[r]
        launch_at[((c["sL"],int(round(c["tL"]))),c["k"])].append(r)
        return_at[((c["sR"],int(round(c["t_ready"]))),c["k"])].append(r)
    for nd in NST:
        for k in KS:
            inflow=gp.quicksum(fw[(ai,k)] for ai in in_wait[nd])+gp.quicksum(fr[(ai,k)] for ai in in_ride[nd])
            outflow=gp.quicksum(fw[(ai,k)] for ai in out_wait[nd])+gp.quicksum(fr[(ai,k)] for ai in out_ride[nd])
            # 源/汇
            for hi,h in enumerate(src_arcs):
                if h==nd: inflow+=fs[(hi,k)]
            for hi,h in enumerate(snk_arcs):
                if h==nd: outflow+=fk[(hi,k)]
            rel=gp.quicksum(x[r] for r in return_at[(nd,k)])
            con=gp.quicksum(x[r] for r in launch_at[(nd,k)])
            md.addConstr(inflow+rel==outflow+con)
    # 总源汇平衡
    for k in KS:
        md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src_arcs)))
                     ==gp.quicksum(fk[(hi,k)] for hi in range(len(snk_arcs))))
    # C-SLOT 逐区段搭载位
    seg_slot=defaultdict(gp.LinExpr)
    for ai,(u,v,seg,tid) in enumerate(ride_arcs):
        for k in KS: seg_slot[seg]+=dpar(k)["slots_occupied"]*fr[(ai,k)]
    for sg,expr in seg_slot.items():
        if sg in segH: md.addConstr(expr<=segH[sg])
    # C-FLEET 机队上界
    for k in KS:
        md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src_arcs)))<=dpar(k)["fleet_max"])
    # C-AUX 备用车数量
    md.addConstr(gp.quicksum(z[g["route_id"]] for g in BACKUP["routes"])<=BACKUP["meta"]["N_aux_max"])

    # ---- 目标 f1 (成本) ----
    f1=gp.LinExpr()
    for r in RIDS:
        c=COL[r]; p=dpar(c["k"])
        c_fly=p["cost_fly_km"]*c["D"]; c_e=p["cost_energy_wh"]*c["E"]; c_h=p["cost_op"]
        c_late=COST["penalty"]["c_pen_per_min_kg"]*sum(
            c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
        f1+=(c_fly+c_e+c_h+c_late)*x[r]
    for r in RIDS:
        for i,p in enumerate(Pd[r]): f1+=p["cost"]*yd[(r,i)]
        for i,p in enumerate(Pu[r]): f1+=p["cost"]*yu[(r,i)]
        for i,p in enumerate(Pa[r]): f1+=p["cost"]*ya[(r,i)]
    for ai,(u,v) in enumerate(wait_arcs):
        dt=v[1]-u[1]
        for k in KS: f1+=dpar(k)["cost_wait_min"]*dt*fw[(ai,k)]
    for k in KS:
        f1+=dpar(k)["cost_fix"]*gp.quicksum(fs[(hi,k)] for hi in range(len(src_arcs)))
    for g in BACKUP["routes"]: f1+=g["cost_aux"]*z[g["route_id"]]

    # ---- 目标 f2 (无量纲服务损失) ----
    f2=gp.LinExpr()
    nd_="norm_scales"; Ns=META[nd_]
    for r in RIDS:
        c=COL[r]
        # ①下行流动时间
        nu_d=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
        # ④迟到质量损失
        lam_t=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
        f2+=(nu_d+lam_t)*x[r]
    for r in RIDS:
        c=COL[r]
        # ②上行快递到县超期
        for i,p in enumerate(Pu[r]):
            rho=max(0.0,(p["t_hub"]-m(DEM["metadata"]["d_u_hub"])))/240.0
            f2+=c["q_u"]/max(Ns["Q_u"],1e-6)*rho*yu[(r,i)]
        # ⑤农产品新鲜度
        for i,p in enumerate(Pa[r]): f2+=p["fresh"]*ya[(r,i)]
    for g in BACKUP["routes"]: f2+=g["loss_aux"]*z[g["route_id"]]

    if sense_f1:
        md.setObjective(f1,GRB.MINIMIZE)
        if eps is not None: md.addConstr(f2<=eps)
    else:
        md.setObjective(f2,GRB.MINIMIZE)
        if eps is not None: md.addConstr(f1<=eps)
    md.optimize()
    if md.Status!=GRB.OPTIMAL:
        return None
    # 提取
    nk={k:sum(fs[(hi,k)].X for hi in range(len(src_arcs))) for k in KS}
    nused=sum(1 for r in RIDS if x[r].X>0.5)
    nz=sum(1 for g in BACKUP["routes"] if z[g["route_id"]].X>0.5)
    used_cols=[r for r in RIDS if x[r].X>0.5]
    used_bk=[g["route_id"] for g in BACKUP["routes"] if z[g["route_id"]].X>0.5]
    drone_vill=[]
    for r in used_cols:
        c=COL[r]; drone_vill+= c["seq"]
    detail=dict(cols=[{"rid":r,"k":COL[r]["k"],"sL":COL[r]["sL"],"sR":COL[r]["sR"],
                       "tL":COL[r]["tL"],"seq":COL[r]["seq"]} for r in used_cols],
                backup=used_bk, drone_villages=sorted(set(drone_vill)))
    return dict(f1=f1.getValue(),f2=f2.getValue(),status="OPTIMAL",
                n_drone=nk,cols_used=nused,backup_used=nz,detail=detail)

# ============ 5. ε-约束扫 Pareto ============
print("\n=== 端点求解 ===")
r_minf1=build_and_solve(eps=None,sense_f1=True)
r_minf2=build_and_solve(eps=None,sense_f1=False)
print("min f1: f1=%.2f f2=%.4f 机队=%s 列=%d 备用=%d" % (
    r_minf1["f1"],r_minf1["f2"],r_minf1["n_drone"],r_minf1["cols_used"],r_minf1["backup_used"]))
print("min f2: f1=%.2f f2=%.4f 机队=%s 列=%d 备用=%d" % (
    r_minf2["f1"],r_minf2["f2"],r_minf2["n_drone"],r_minf2["cols_used"],r_minf2["backup_used"]))

f2_lo,f2_hi=r_minf1["f2"],r_minf2["f2"]   # min-f1端f2大, min-f2端f2小 (通常f2_hi<f2_lo)
lo,hi=min(f2_lo,f2_hi),max(f2_lo,f2_hi)
print("\n=== ε-约束扫描 Pareto (min f1 s.t. f2<=eps) ===")
pareto=[]
NPT=20
for i in range(NPT+1):
    eps=lo+(hi-lo)*i/NPT
    r=build_and_solve(eps=eps,sense_f1=True)
    if r: pareto.append((round(eps,4),round(r["f1"],2),round(r["f2"],4),r["cols_used"],r["backup_used"],r["n_drone"],r["detail"]))
# 只保留非支配 (f1,f2)
seen=set(); uniq=[]
for p in sorted(pareto,key=lambda a:a[1]):
    key=(p[1],p[2])
    if key in seen: continue
    seen.add(key); uniq.append(p)
# 去除被支配点(f1更大且f2不更小)
nd=[]
for p in uniq:
    dom=any((q[1]<=p[1]+1e-6 and q[2]<=p[2]-1e-6) or (q[1]<=p[1]-1e-6 and q[2]<=p[2]+1e-6) for q in uniq if q is not p)
    if not dom: nd.append(p)
print("eps      f1        f2      列 备用 机队")
for p in nd: print("%-8.4f %-9.2f %-7.4f %d  %d  %s"%(p[0],p[1],p[2],p[3],p[4],p[5]))
print("\n非支配点数: %d" % len(nd))
print("\n各前沿点村点分配明细:")
for p in nd:
    d=p[6]
    print("  f1=%.1f f2=%.3f | 无人机服务村%s(%d列) | 备用车%s" % (
        p[1],p[2],d["drone_villages"],len(d["cols"]),d["backup"]))
json.dump({"pareto":[[p[0],p[1],p[2],p[3],p[4],p[5]] for p in nd],
           "details":[p[6] for p in nd],
           "endpoints":{"min_f1":{k:r_minf1[k] for k in ("f1","f2","n_drone","cols_used","backup_used")},
                        "min_f2":{k:r_minf2[k] for k in ("f1","f2","n_drone","cols_used","backup_used")}},
           "meta":{"R_enum":len(COLS),"R_feasible":len(RIDS),"NST":len(NST),
                   "wait":len(wait_arcs),"ride":len(ride_arcs),"uncov":uncov}},
          open(os.path.join(D,"xs8_v4_result.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("\n结果已存 xs8_v4_result.json | 时空网络: 节点%d 等待弧%d 搭乘弧%d"%(len(NST),len(wait_arcs),len(ride_arcs)))
