#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Case 求解器 —— 任务列枚举(剪枝) + V4时空流 + Gurobi ε-约束。
支持多线路(102+310)与F001换乘: 货物路径/时空网络用Dijkstra可达性(可穿换乘)。
读 data_case/*。18客户,5起降站,3机型。
"""
import json, os, math, itertools, heapq, sys
from collections import defaultdict
import gurobipy as gp
from gurobipy import GRB

# 支持命令行指定数据目录: python solve_case.py [data_case|data_sparse|data_dispersed]
_dirname = sys.argv[1] if len(sys.argv) > 1 else "data_case"
D = os.path.join(os.path.dirname(__file__), _dirname)
def L(n): return json.load(open(os.path.join(D,"case_%s.json"%n),encoding="utf-8"))
CUS,DEM,DIST,BUS,FLEET,META,COST,BACKUP = (L(x) for x in
    ["customers","demand","distance","bus_network","drone_fleet","meta","cost_params","backup_routes"])
def m(s): h,x=s.split(":");return int(h)*60+int(x)
def hm(t): t=int(round(t));return "%02d:%02d"%(t//60,t%60)
VILL=META["sets"]["V"]; SU=META["sets"]["SU"]; HUB=META["sets"]["H"]; KS=META["sets"]["K"]; S0=META["sets"]["s0"]
dd=DIST["drone_distance"]; dem=DEM["villages"]; dpar=lambda k:FLEET["types"][k]
T0,TEND=m(META["planning_horizon"][0]),m(META["planning_horizon"][1])
def power(k,Ld):
    (L0,P0),(L1,P1)=dpar(k)["power_curve"]
    if Ld<=L0:return P0
    if Ld>=L1:return P1
    return P0+(P1-P0)*(Ld-L0)/(L1-L0)

# ============ 起飞时刻候选(逐站逐trip到达+操作) ============
LAUNCH_ST=[s for s in SU if s!=S0]  # 起飞/回收站(S0是远端CDC,不起飞)
def stop_time(tr,s,which):
    for st in tr["stops"]:
        if st["station"]==s: return None if st[which] is None else m(st[which])
    return None
cug=FLEET["global_op"]["delta_cug_min"]
TL=defaultdict(set)
for tr in BUS["trips"]:
    for st in tr["stops"]:
        s=st["station"]
        if s not in SU or st["arr"] is None: continue
        arr=m(st["arr"])
        for k in KS:
            op=dpar(k)["op_times_min"]
            TL[(s,k)].add(round(arr+op["off"]+cug+op["load"]+op["prep"],1))

# ============ 任务列枚举(剪枝: 候选客户按距<=RANGE, MAXLEN=2) ============
RANGE_KM=9.0; MAXLEN=2
cand=defaultdict(list)  # 起飞站 -> 候选客户(距<=RANGE)
for s in LAUNCH_ST:
    cand[s]=[v for v in VILL if dd[s][v]<=RANGE_KM]
def build_col(k,sL,tL,seq,sR):
    p=dpar(k);v=p["cruise_speed_km_min"];op=p["op_times_min"]
    L0=sum(dem[i]["q_d"] for i in seq)
    if L0>p["payload_max_kg"]:return None
    Ld=L0;loads=[L0];tsrv={};prev=sL;t=tL;hov=[]
    for i in seq:
        arr_i=t+dd[prev][i]/v
        e_i=m(dem[i]["e_i"]);l_i=m(dem[i]["l_i"]);xb=dem[i]["xi_bar"];rd=m(dem[i]["r_d"])
        ra_i=m(dem[i]["r_a"]) if dem[i].get("q_a",0)>1e-9 else 0.0
        sready=max(e_i,ra_i);srv=max(sready,rd,arr_i);hov.append(max(0.0,e_i-arr_i))
        if srv>l_i+xb:return None
        tsrv[i]=srv;Ld=Ld-dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]
        if Ld<-1e-6 or Ld>p["payload_max_kg"]+1e-6:return None
        loads.append(Ld);t=srv+dem[i]["s_i"];prev=i
    tR=t+dd[prev][sR]/v+op["land"]
    dseq=[dd[sL][seq[0]]]+[dd[seq[j]][seq[j+1]] for j in range(len(seq)-1)]+[dd[seq[-1]][sR]]
    Efly=sum(power(k,loads[h])*dseq[h]/v for h in range(len(dseq)))
    Ehov=sum(p["power_hover_wh_min"]*hov[h] for h in range(len(seq)))
    E=Efly+Ehov
    if E>(1-p["reserve_ratio"])*p["battery_wh"]:return None
    xi={i:max(0.0,tsrv[i]-m(dem[i]["l_i"])) for i in seq}
    return dict(k=k,sL=sL,tL=round(tL,1),seq=list(seq),sR=sR,tR=round(tR,1),
                D=round(sum(dseq),3),E=round(E,1),
                tsrv={i:round(tsrv[i],1) for i in seq},xi={i:round(xi[i],2) for i in seq},
                q_d=round(sum(dem[i]["q_d"] for i in seq),2),q_u=round(sum(dem[i]["q_u"] for i in seq),2),
                q_a=round(sum(dem[i]["q_a"] for i in seq),2))
cols=[]
for k in KS:
    for sL in LAUNCH_ST:
        cs=cand[sL];tLs=sorted(TL[(sL,k)])
        for rlen in range(1,MAXLEN+1):
            for seq in itertools.permutations(cs,rlen):
                for sR in LAUNCH_ST:
                    for tL in tLs:
                        c=build_col(k,sL,tL,seq,sR)
                        if c:cols.append(c)
print("枚举原始任务列: %d"%len(cols))
# 支配剪枝
def cfe(c):p=dpar(c["k"]);return p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]
def lk(c):return sum(c["xi"].values())
grp=defaultdict(list)
for c in cols:grp[(c["k"],c["sL"],round(c["tL"],1),c["sR"],round(c["tR"],1),frozenset(c["seq"]))].append(c)
pruned=[]
for g in grp.values():
    keep=[]
    for c in sorted(g,key=lambda c:(cfe(c),lk(c))):
        if not any(cfe(kp)<=cfe(c)+1e-9 and lk(kp)<=lk(c)+1e-9 for kp in keep):keep.append(c)
    pruned.extend(keep)
for i,c in enumerate(pruned):c["rid"]="r%d"%i
print("支配剪枝后 |R|=%d"%len(pruned))

# ============ Dijkstra公交可达(可穿换乘),返回(可行,占用区段,到达) ============
def reach(from_s,avail_t,to_s,deadline,board):
    best={from_s:avail_t};segto={from_s:[]};pq=[(avail_t,from_s)]
    while pq:
        t,s=heapq.heappop(pq)
        if t>best.get(s,1e18)+1e-9:continue
        if s==to_s:return True,segto[s],t
        for tr in BUS["trips"]:
            st=[x["station"] for x in tr["stops"]]
            if s not in st:continue
            i=st.index(s);dep=stop_time(tr,s,"dep")
            if dep is None or dep<t+board-1e-6:continue
            for j in range(i,len(st)-1):
                s2=st[j+1];a2=stop_time(tr,s2,"arr")
                if a2 is None:continue
                if a2>deadline+1e-6:break
                if a2<best.get(s2,1e18)-1e-6:
                    best[s2]=a2;segto[s2]=segto[s]+["%s|%s->%s"%(tr["trip_id"],st[x],st[x+1]) for x in range(i,j+1)]
                    heapq.heappush(pq,(a2,s2))
    return False,[],None

# ============ 货物路径(下行S0->sL, 上行sR->S0, 可穿换乘) ============
Pd=defaultdict(list);Pu=defaultdict(list);Pa=defaultdict(list)
c_unit=COST["cargo"]["c_unit_bl_per_kg"];ch={"d":COST["cargo"]["c_hold_d_per_kg_min"],"u":COST["cargo"]["c_hold_u_per_kg_min"],"a":COST["cargo"]["c_hold_a_per_kg_min"]}
for c in pruned:
    rid=c["rid"];k=c["k"];op=dpar(k)["op_times_min"]
    c["t_ready"]=c["tR"]+op["unload"]+op["swap"]+op["board"]
    if c["q_d"]>1e-9:
        maxrd=max(m(dem[i]["r_d"]) for i in c["seq"])
        ok,seg,ta=reach(S0,max(T0,maxrd),c["sL"],c["tL"]-op["load"]-cug,op["board"])
        if ok:Pd[rid].append(dict(segs=seg,cost=round(c_unit*c["q_d"]*len(seg),3)))
    tgr=c["tR"]+op["unload"]
    if c["q_u"]>1e-9:
        ok,seg,ta=reach(c["sR"],tgr,S0,TEND,op["board"])
        if ok:Pu[rid].append(dict(segs=seg,cost=round(c_unit*c["q_u"]*len(seg),3),t_hub=ta))
    if c["q_a"]>1e-9:
        spoil=min(m(dem[i]["d_a_spoil"]) for i in c["seq"])
        ok,seg,ta=reach(c["sR"],tgr,S0,min(TEND,spoil),op["board"])
        if ok:
            fresh=sum(dem[i]["q_a"]*dem[i]["v_a"]*max(0.0,ta-m(dem[i]["r_a"])) for i in c["seq"])/META["norm_scales"]["Lambda"]/240.0
            Pa[rid].append(dict(segs=seg,cost=round(c_unit*c["q_a"]*len(seg),3),t_hub=ta,fresh=round(fresh,4)))
def ok_col(c):
    r=c["rid"]
    if c["q_d"]>1e-9 and not Pd[r]:return False
    if c["q_u"]>1e-9 and not Pu[r]:return False
    if c["q_a"]>1e-9 and not Pa[r]:return False
    return True
COLS=[c for c in pruned if ok_col(c)];RIDS=[c["rid"] for c in COLS];COL={c["rid"]:c for c in COLS}
cov=defaultdict(int)
for c in COLS:
    for i in c["seq"]:cov[i]+=1
uncov=[v for v in VILL if cov[v]==0]
print("货物路径筛后可执行 |R|=%d | 无覆盖村(仅备用):%s"%(len(RIDS),uncov if uncov else "无"))

# ============ 时空网络 ============
events=defaultdict(set)
for tr in BUS["trips"]:
    for st in tr["stops"]:
        s=st["station"]
        if s not in SU:continue
        if st["arr"]:events[s].add(m(st["arr"]))
        if st["dep"]:events[s].add(m(st["dep"]))
for c in COLS:
    events[c["sL"]].add(int(round(c["tL"])));events[c["sR"]].add(int(round(c["t_ready"])))
for s in SU:events[s].add(T0);events[s].add(TEND)
NST=[(s,t) for s in SU for t in sorted(events[s])]
wait=[];ride=[]
for s in SU:
    ts=sorted(events[s])
    for a,b in zip(ts[:-1],ts[1:]):wait.append(((s,a),(s,b)))
for tr in BUS["trips"]:
    st=tr["stops"]
    for i in range(len(st)-1):
        s,sp=st[i]["station"],st[i+1]["station"]
        if s not in SU or sp not in SU or st[i]["dep"] is None or st[i+1]["arr"] is None:continue
        u=(s,m(st[i]["dep"]));v=(sp,m(st[i+1]["arr"]))
        ride.append((u,v,"%s|%s->%s"%(tr["trip_id"],s,sp)))
src=[(h,T0) for h in HUB];snk=[(h,TEND) for h in HUB]
inw=defaultdict(list);outw=defaultdict(list);inr=defaultdict(list);outr=defaultdict(list)
for ai,(u,v) in enumerate(wait):outw[u].append(ai);inw[v].append(ai)
for ai,(u,v,sg) in enumerate(ride):outr[u].append(ai);inr[v].append(ai)
segQ={};segH={}
for tr in BUS["trips"]:
    for sg in tr["segments"]:
        seg="%s|%s"%(tr["trip_id"],sg["l"]);segQ[seg]=sg["residual_cargo_kg"];segH[seg]=sg["drone_slots"]
print("时空网络: 节点%d 等待弧%d 搭乘弧%d"%(len(NST),len(wait),len(ride)))

# ============ Gurobi 主问题 ============
def solve(eps=None,sf1=True,want_plan=False):
    md=gp.Model("case");md.Params.OutputFlag=0;md.Params.MIPGap=5e-3;md.Params.TimeLimit=120
    x={r:md.addVar(vtype=GRB.BINARY) for r in RIDS}
    yd={};yu={};ya={}
    for r in RIDS:
        for i in range(len(Pd[r])):yd[(r,i)]=md.addVar(vtype=GRB.BINARY)
        for i in range(len(Pu[r])):yu[(r,i)]=md.addVar(vtype=GRB.BINARY)
        for i in range(len(Pa[r])):ya[(r,i)]=md.addVar(vtype=GRB.BINARY)
    fw={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(wait)) for k in KS}
    fr={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(ride)) for k in KS}
    fs={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(src)) for k in KS}
    fk={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(snk)) for k in KS}
    z={g["route_id"]:md.addVar(vtype=GRB.BINARY) for g in BACKUP["routes"]}
    for i in VILL:
        md.addConstr(gp.quicksum(x[r] for r in RIDS if i in COL[r]["seq"])+gp.quicksum(z[g["route_id"]] for g in BACKUP["routes"] if i in g["villages"])==1)
    for r in RIDS:
        c=COL[r]
        if c["q_d"]>1e-9:md.addConstr(gp.quicksum(yd[(r,i)] for i in range(len(Pd[r])))==x[r])
        if c["q_u"]>1e-9:md.addConstr(gp.quicksum(yu[(r,i)] for i in range(len(Pu[r])))==x[r])
        if c["q_a"]>1e-9:md.addConstr(gp.quicksum(ya[(r,i)] for i in range(len(Pa[r])))==x[r])
    sl=defaultdict(gp.LinExpr)
    for r in RIDS:
        c=COL[r]
        for i,p in enumerate(Pd[r]):
            for sg in p["segs"]:sl[sg]+=c["q_d"]*yd[(r,i)]
        for i,p in enumerate(Pu[r]):
            for sg in p["segs"]:sl[sg]+=c["q_u"]*yu[(r,i)]
        for i,p in enumerate(Pa[r]):
            for sg in p["segs"]:sl[sg]+=c["q_a"]*ya[(r,i)]
    for sg,e in sl.items():
        if sg in segQ:md.addConstr(e<=segQ[sg])
    lau=defaultdict(list);ret=defaultdict(list)
    for r in RIDS:
        c=COL[r];lau[((c["sL"],int(round(c["tL"]))),c["k"])].append(r);ret[((c["sR"],int(round(c["t_ready"]))),c["k"])].append(r)
    for nd in NST:
        for k in KS:
            inf=gp.quicksum(fw[(ai,k)] for ai in inw[nd])+gp.quicksum(fr[(ai,k)] for ai in inr[nd])
            ouf=gp.quicksum(fw[(ai,k)] for ai in outw[nd])+gp.quicksum(fr[(ai,k)] for ai in outr[nd])
            for hi,h in enumerate(src):
                if h==nd:inf+=fs[(hi,k)]
            for hi,h in enumerate(snk):
                if h==nd:ouf+=fk[(hi,k)]
            md.addConstr(inf+gp.quicksum(x[r] for r in ret[(nd,k)])==ouf+gp.quicksum(x[r] for r in lau[(nd,k)]))
    for k in KS:
        md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))==gp.quicksum(fk[(hi,k)] for hi in range(len(snk))))
    ss=defaultdict(gp.LinExpr)
    for ai,(u,v,sg) in enumerate(ride):
        for k in KS:ss[sg]+=dpar(k)["slots_occupied"]*fr[(ai,k)]
    for sg,e in ss.items():
        if sg in segH:md.addConstr(e<=segH[sg])
    for k in KS:
        md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))<=dpar(k)["fleet_max"])
    md.addConstr(gp.quicksum(z[g["route_id"]] for g in BACKUP["routes"])<=BACKUP["meta"]["N_aux_max"])
    f1=gp.LinExpr()
    for r in RIDS:
        c=COL[r];p=dpar(c["k"])
        clate=COST["penalty"]["c_pen_per_min_kg"]*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
        f1+=(p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]+p["cost_op"]+clate)*x[r]
    for r in RIDS:
        for i,p in enumerate(Pd[r]):f1+=p["cost"]*yd[(r,i)]
        for i,p in enumerate(Pu[r]):f1+=p["cost"]*yu[(r,i)]
        for i,p in enumerate(Pa[r]):f1+=p["cost"]*ya[(r,i)]
    for ai,(u,v) in enumerate(wait):
        dt=v[1]-u[1]
        for k in KS:f1+=dpar(k)["cost_wait_min"]*dt*fw[(ai,k)]
    for k in KS:f1+=dpar(k)["cost_fix"]*gp.quicksum(fs[(hi,k)] for hi in range(len(src)))
    for g in BACKUP["routes"]:f1+=g["cost_aux"]*z[g["route_id"]]
    Ns=META["norm_scales"];f2=gp.LinExpr()
    for r in RIDS:
        c=COL[r]
        nu_d=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
        lam=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
        f2+=(nu_d+lam)*x[r]
    for r in RIDS:
        c=COL[r]
        for i,p in enumerate(Pu[r]):
            rho=max(0.0,p["t_hub"]-m(DEM["metadata"]["d_u_hub"]))/240.0;f2+=c["q_u"]/max(Ns["Q_u"],1e-6)*rho*yu[(r,i)]
        for i,p in enumerate(Pa[r]):f2+=p["fresh"]*ya[(r,i)]
    for g in BACKUP["routes"]:f2+=g["loss_aux"]*z[g["route_id"]]
    if sf1:
        md.setObjective(f1,GRB.MINIMIZE)
        if eps is not None:md.addConstr(f2<=eps)
    else:md.setObjective(f2,GRB.MINIMIZE)
    md.optimize()
    if md.Status not in (GRB.OPTIMAL,GRB.TIME_LIMIT) or md.SolCount==0:return None
    nk={k:sum(fs[(hi,k)].X for hi in range(len(src))) for k in KS}
    uc=[r for r in RIDS if x[r].X>0.5];dv=sorted(set(v for r in uc for v in COL[r]["seq"]))
    out=dict(f1=f1.getValue(),f2=f2.getValue(),nk=nk,cols=len(uc),
             backup=[g["route_id"] for g in BACKUP["routes"] if z[g["route_id"]].X>0.5],
             drone_vill=dv,gap=md.MIPGap if md.Status==GRB.TIME_LIMIT else 0.0)
    if want_plan:
        # 捕获被选列完整路线明细(与本次求解的 f1/f2 严格对应, 单一真值源)
        cols_detail=[]
        for r in uc:
            c=COL[r]
            cols_detail.append(dict(rid=r,k=c["k"],sL=c["sL"],seq=list(c["seq"]),sR=c["sR"],
                                    D=c["D"],q_d=c["q_d"],q_u=c["q_u"],q_a=c["q_a"]))
        bk_v=[v for g in BACKUP["routes"] if z[g["route_id"]].X>0.5 for v in g["villages"]]
        out["plan_cols"]=cols_detail
        out["backup_vills"]=sorted(set(bk_v))
    return out

print("\n=== Case 端点求解 ===")
r1=solve(sf1=True);r2=solve(sf1=False)
print("min f1: f1=%.1f f2=%.3f 机队%s 列%d 备用%d"%(r1["f1"],r1["f2"],r1["nk"],r1["cols"],len(r1["backup"])))
print("min f2: f1=%.1f f2=%.3f 机队%s 列%d 备用%d"%(r2["f1"],r2["f2"],r2["nk"],r2["cols"],len(r2["backup"])))
lo,hi=sorted([r1["f2"],r2["f2"]])
print("\n=== ε-约束扫描 ===")
pts=[]
for i in range(13):
    eps=lo+(hi-lo)*i/12
    r=solve(eps=eps,sf1=True)
    if r:pts.append((round(r["f1"],1),round(r["f2"],4),r["cols"],r["nk"],r["drone_vill"],len(r["backup"])))
seen=set();uniq=[]
for p in sorted(pts):
    if (p[0],p[1]) in seen:continue
    seen.add((p[0],p[1]));uniq.append(p)
nd=[p for p in uniq if not any((q[0]<=p[0]+1e-6 and q[1]<=p[1]-1e-6) or (q[0]<=p[0]-1e-6 and q[1]<=p[1]+1e-6) for q in uniq if q is not p)]
print("f1       f2      列 机队(K1,K2,K3)          无人机服务村数 备用")
for p in nd:print("%-8.1f %-7.4f %d  K1=%d K2=%d K3=%d  %d村  %d"%(p[0],p[1],p[2],p[3]["K1"],p[3]["K2"],p[3]["K3"],len(p[4]),p[5]))
print("\n非支配点数: %d"%len(nd))
json.dump({"pareto":[[p[0],p[1],p[2],p[3],len(p[4]),p[5]] for p in nd],
           "meta":{"R_enum":len(cols),"R_feasible":len(RIDS),"NST":len(NST),"ride":len(ride),"uncov":uncov,
                   "customers":len(VILL),"stations":len(SU),"routes":2}},
          open(os.path.join(D,"case_v4_result.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("结果已存 case_v4_result.json")

# ============ 三代表解 + GIS 计划(与前沿同一次求解,单一真值源) ============
# 经济端=min-f1; 时效端=先min-f2再min-f1(字典序,取高效角点); 拐点=前沿knee(到端点弦最大距离)
print("\n=== 提取三代表解计划(want_plan,单一真值源) ===")
# 拐点 knee: 归一化后到首末点连线距离最大的点
fpts=[(p[0],p[1]) for p in nd]
f1s=[p[0] for p in fpts]; f2s=[p[1] for p in fpts]
r1_=(max(f1s)-min(f1s)) or 1.0; r2_=(max(f2s)-min(f2s)) or 1.0
(a1,a2),(b1,b2)=fpts[0],fpts[-1]  # nd 按 f1 升序 => 首=min-f1 末=max-f1(min-f2)
def _knee_dist(p):
    x0,y0=(p[0]-min(f1s))/r1_,(p[1]-min(f2s))/r2_
    xa,ya=(a1-min(f1s))/r1_,(a2-min(f2s))/r2_
    xb,yb=(b1-min(f1s))/r1_,(b2-min(f2s))/r2_
    num=abs((yb-ya)*x0-(xb-xa)*y0+xb*ya-yb*xa); den=math.hypot(yb-ya,xb-xa) or 1e-9
    return num/den
knee=max(fpts,key=_knee_dist); knee_f2=knee[1]
print("拐点 knee f2=%.3f (f1=%.1f)"%(knee_f2,knee[0]))

# 三代表解各求一次(want_plan)
pe=solve(sf1=True, want_plan=True)                       # economy
min_f2_val=solve(sf1=False)["f2"]                         # 先拿 min-f2 值
ps=solve(eps=min_f2_val, sf1=True, want_plan=True)        # service: min-f1 s.t. f2<=min_f2 (高效角点)
pb=solve(eps=knee_f2, sf1=True, want_plan=True)           # balanced: 拐点
for tag,pp in [("economy",pe),("balanced",pb),("service",ps)]:
    print("  %-9s f1=%.1f f2=%.3f 机队%s 列%d 备用村%d"%(
        tag,pp["f1"],pp["f2"],pp["nk"],len(pp["plan_cols"]),len(pp["backup_vills"])))

# 坐标索引 + 公交线几何
COORD={}
for s in CUS["stations"]: COORD[s["id"]]=(s["lon"],s["lat"])
for c in CUS["customers"]: COORD[c["id"]]=(c["lon"],c["lat"])
bus_lines=[]
for rid_,r_ in BUS["routes"].items():
    sts=r_["stations_fwd"]
    bus_lines.append({"route_id":rid_,"name":r_.get("name",rid_),"stations":sts,
                      "polyline":[[COORD[s][0],COORD[s][1]] for s in sts if s in COORD]})
LABELS={"tag":"","title_en":""}
PLAN_META={"economy":{"tag":"economy","title_en":"Economy plan (min $f_1$)"},
           "balanced":{"tag":"balanced","title_en":"Balanced plan (knee)"},
           "service":{"tag":"service","title_en":"Service plan (min $f_2$)"}}
def pack_plan(tag,pp):
    cols=[]
    for cd in pp["plan_cols"]:
        seq=cd["seq"]
        cols.append({"k":cd["k"],"sL":cd["sL"],"sR":cd["sR"],"seq":seq,"D":cd.get("D"),"nseq":len(seq),
                     "path":[[COORD[cd["sL"]][0],COORD[cd["sL"]][1]]]+
                            [[COORD[v][0],COORD[v][1]] for v in seq]+
                            [[COORD[cd["sR"]][0],COORD[cd["sR"]][1]]]})
    return {"key":tag,**PLAN_META[tag],"f1":pp["f1"],"f2":pp["f2"],"nk":pp["nk"],
            "n_cols":len(cols),"n_drone_vill":len(pp["drone_vill"]),"n_backup_vill":len(pp["backup_vills"]),
            "cols":cols,"drone_vills":sorted(pp["drone_vill"]),"backup_vills":pp["backup_vills"]}
gis={"instance":"case_shuyang","coord_system":"WGS84",
     "stations":[{"id":s["id"],"name":s["name"],"lon":s["lon"],"lat":s["lat"],
                  "is_hub":s.get("is_hub",False),"confidence":s.get("confidence")} for s in CUS["stations"]],
     "customers":[{"id":c["id"],"name":c["name"],"lon":c["lon"],"lat":c["lat"],
                   "is_agri_hub":c.get("is_agri_hub",False)} for c in CUS["customers"]],
     "bus_lines":bus_lines,
     "backup_routes":[{"route_id":g["route_id"],"villages":g["villages"]} for g in BACKUP["routes"]],
     "plans":[pack_plan("economy",pe),pack_plan("balanced",pb),pack_plan("service",ps)]}
json.dump(gis,open(os.path.join(D,"case_plans_gis.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
print("结果已存 case_plans_gis.json (与前沿同一次求解)")
