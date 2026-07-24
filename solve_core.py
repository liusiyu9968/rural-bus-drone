#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
solve_core —— 可导入的 V4 求解核心 run(dirname, ABL)，供 solve_case.py / ablation_M.py / 阈值分析共用。
ABL 消融开关字典(默认空=完整模型,回归可验证)。支持多线路+F001换乘(Dijkstra可达)。
ABL 键:
  cap_mode: 'segment'(默认逐区段) | 'daily'(日总容量,M-1) | 'none'(去货物容量,M-2)
  no_slot: True 去搭载位(M-3)
  only_type: 'K2'等 只留单一机型(M-4)
  static_load: True 去动态载荷,按峰值恒定(M-5)
  no_bidir: True 禁双向整合,每列只单向(M-6)
  same_station: True 强制原站回收(M-7)
  no_reverse: True 去反向班次(M-8)
  no_reuse: True 去多轮复用,每列独占一架(M-9)
"""
import json, os, math, itertools, heapq
from collections import defaultdict
import gurobipy as gp
from gurobipy import GRB

def run(dirname, ABL=None, npts=13, verbose=True, tl=120):
    ABL = ABL or {}
    D = os.path.join(os.path.dirname(__file__), dirname)
    def L(n): return json.load(open(os.path.join(D,"case_%s.json"%n),encoding="utf-8"))
    CUS,DEM,DIST,BUS,FLEET,META,COST,BACKUP = (L(x) for x in
        ["customers","demand","distance","bus_network","drone_fleet","meta","cost_params","backup_routes"])
    def m(s): h,x=s.split(":");return int(h)*60+int(x)
    VILL=META["sets"]["V"]; SU=META["sets"]["SU"]; HUB=META["sets"]["H"]; S0=META["sets"]["s0"]
    KS=META["sets"]["K"]
    # --- M-4 单一机型 ---
    if ABL.get("only_type"): KS=[ABL["only_type"]]
    dem=DEM["villages"]; dpar=lambda k:FLEET["types"][k]
    T0,TEND=m(META["planning_horizon"][0]),m(META["planning_horizon"][1])
    # --- M-8 去反向班次: 过滤掉 direction==-1 ---
    if ABL.get("no_reverse"):
        BUS=json.loads(json.dumps(BUS)); BUS["trips"]=[t for t in BUS["trips"] if t["direction"]=="+1"]
    dd=DIST["drone_distance"]
    def power(k,Ld):
        (a0,P0),(a1,P1)=dpar(k)["power_curve"]
        if Ld<=a0:return P0
        if Ld>=a1:return P1
        return P0+(P1-P0)*(Ld-a0)/(a1-a0)
    def stop_time(tr,s,which):
        for st in tr["stops"]:
            if st["station"]==s: return None if st[which] is None else m(st[which])
        return None
    LAUNCH_ST=[s for s in SU if s!=S0]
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
    RANGE_KM=9.0; MAXLEN=2
    cand={s:[v for v in VILL if dd[s][v]<=RANGE_KM] for s in LAUNCH_ST}
    static = ABL.get("static_load"); no_bidir=ABL.get("no_bidir")
    def build_col(k,sL,tL,seq,sR):
        p=dpar(k);v=p["cruise_speed_km_min"];op=p["op_times_min"]
        # M-6 禁双向: 列内若同时有下行和(上行或农产品)需求则不生成
        if no_bidir:
            has_d=any(dem[i]["q_d"]>1e-9 for i in seq)
            has_u=any(dem[i]["q_u"]>1e-9 or dem[i]["q_a"]>1e-9 for i in seq)
            if has_d and has_u: return None
        L0=sum(dem[i]["q_d"] for i in seq)
        if L0>p["payload_max_kg"]:return None
        Ld=L0;loads=[L0];tsrv={};prev=sL;t=tL;hov=[]
        for i in seq:
            arr_i=t+dd[prev][i]/v
            e_i=m(dem[i]["e_i"]);l_i=m(dem[i]["l_i"]);xb=dem[i]["xi_bar"];rd=m(dem[i]["r_d"])
            ra_i=m(dem[i]["r_a"]) if dem[i].get("q_a",0)>1e-9 and dem[i].get("r_a") else 0.0
            sready=max(e_i,ra_i);srv=max(sready,rd,arr_i);hov.append(max(0.0,sready-arr_i))
            if srv>l_i+xb:return None
            tsrv[i]=srv;Ld=Ld-dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]
            if Ld<-1e-6 or Ld>p["payload_max_kg"]+1e-6:return None
            loads.append(Ld);t=srv+dem[i]["s_i"];prev=i
        tR=t+dd[prev][sR]/v+op["land"]
        dseq=[dd[sL][seq[0]]]+[dd[seq[j]][seq[j+1]] for j in range(len(seq)-1)]+[dd[seq[-1]][sR]]
        # M-5 去动态载荷: 能耗按全程恒定峰值载荷估(而非逐段动态)
        if static:
            Lpk=max(loads); Efly=sum(power(k,Lpk)*dseq[h]/v for h in range(len(dseq)))
        else:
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
    same_st = ABL.get("same_station")
    cols=[]
    for k in KS:
        for sL in LAUNCH_ST:
            cs=cand[sL];tLs=sorted(TL[(sL,k)])
            rec_sts=[sL] if same_st else LAUNCH_ST   # M-7 强制原站回收
            for rlen in range(1,MAXLEN+1):
                for seq in itertools.permutations(cs,rlen):
                    for sR in rec_sts:
                        for tL in tLs:
                            c=build_col(k,sL,tL,seq,sR)
                            if c:cols.append(c)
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
    Pd=defaultdict(list);Pu=defaultdict(list);Pa=defaultdict(list)
    c_unit=COST["cargo"]["c_unit_bl_per_kg"]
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
    # 时空网络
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
    # 区段资源
    segQ={};segH={};seg2trip={}
    for tr in BUS["trips"]:
        for sg in tr["segments"]:
            seg="%s|%s"%(tr["trip_id"],sg["l"]);segQ[seg]=sg["residual_cargo_kg"];segH[seg]=sg["drone_slots"];seg2trip[seg]=tr["trip_id"]
    # 每车日总容量(M-1): trip -> 该车所有区段容量之和(近似日总额度)
    tripCap=defaultdict(float)
    for seg,q in segQ.items(): tripCap[seg2trip[seg]] += q
    cap_mode = ABL.get("cap_mode","segment")
    no_slot = ABL.get("no_slot"); no_reuse = ABL.get("no_reuse")

    def solve(eps=None,sf1=True,want_detail=False):
        md=gp.Model("case");md.Params.OutputFlag=0;md.Params.MIPGap=5e-3;md.Params.TimeLimit=tl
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
        # C-CAP 货物容量
        if cap_mode!="none":
            sl=defaultdict(gp.LinExpr); slt=defaultdict(gp.LinExpr)
            for r in RIDS:
                c=COL[r]
                for i,p in enumerate(Pd[r]):
                    for sg in p["segs"]: sl[sg]+=c["q_d"]*yd[(r,i)]; slt[seg2trip[sg]]+=c["q_d"]*yd[(r,i)]
                for i,p in enumerate(Pu[r]):
                    for sg in p["segs"]: sl[sg]+=c["q_u"]*yu[(r,i)]; slt[seg2trip[sg]]+=c["q_u"]*yu[(r,i)]
                for i,p in enumerate(Pa[r]):
                    for sg in p["segs"]: sl[sg]+=c["q_a"]*ya[(r,i)]; slt[seg2trip[sg]]+=c["q_a"]*ya[(r,i)]
            if cap_mode=="segment":
                for sg,e in sl.items():
                    if sg in segQ:md.addConstr(e<=segQ[sg])
            elif cap_mode=="daily":   # M-1: 每车日总额度替代逐区段
                for tid,e in slt.items(): md.addConstr(e<=tripCap[tid])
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
        # C-SLOT 搭载位
        if not no_slot:
            ss=defaultdict(gp.LinExpr)
            for ai,(u,v,sg) in enumerate(ride):
                for k in KS:ss[sg]+=dpar(k)["slots_occupied"]*fr[(ai,k)]
            for sg,e in ss.items():
                if sg in segH:md.addConstr(e<=segH[sg])
        for k in KS:
            md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))<=dpar(k)["fleet_max"])
        # M-9 去多轮复用: 每架只飞1列 → 启用列数(按类型) <= 该类型注入架数
        if no_reuse:
            for k in KS:
                md.addConstr(gp.quicksum(x[r] for r in RIDS if COL[r]["k"]==k)<=gp.quicksum(fs[(hi,k)] for hi in range(len(src))))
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
                 backup=[g["route_id"] for g in BACKUP["routes"] if z[g["route_id"]].X>0.5],drone_vill=dv)
        if want_detail:
            # 该计划在真实逐区段容量下的实际货物负载 & 搭载位占用(无论消融是否松弛了约束)
            real_cargo=defaultdict(float); real_slot=defaultdict(float)
            for r in RIDS:
                if x[r].X<0.5: continue
                c=COL[r]
                for i,p in enumerate(Pd[r]):
                    if yd[(r,i)].X>0.5:
                        for sg in p["segs"]: real_cargo[sg]+=c["q_d"]
                for i,p in enumerate(Pu[r]):
                    if yu[(r,i)].X>0.5:
                        for sg in p["segs"]: real_cargo[sg]+=c["q_u"]
                for i,p in enumerate(Pa[r]):
                    if ya[(r,i)].X>0.5:
                        for sg in p["segs"]: real_cargo[sg]+=c["q_a"]
            for ai,(u,v,sg) in enumerate(ride):
                for k in KS:
                    if fr[(ai,k)].X>0.5: real_slot[sg]+=dpar(k)["slots_occupied"]*fr[(ai,k)].X
            out["real_cargo"]=dict(real_cargo); out["real_slot"]=dict(real_slot)
            out["segQ"]=dict(segQ); out["segH"]=dict(segH)
            # ---- f1/f2 分项(用求解后 .X 值直接累加, 求和恒等于总 f1/f2) ----
            f1c={"fly":0.,"energy":0.,"op":0.,"late":0.,"cargo_bus":0.,"wait":0.,"fix":0.,"backup":0.}
            f2c={"down_flow":0.,"late_qual":0.,"up_overdue":0.,"fresh":0.,"backup_loss":0.}
            for r in RIDS:
                if x[r].X<0.5: continue
                c=COL[r];p=dpar(c["k"])
                clate=COST["penalty"]["c_pen_per_min_kg"]*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
                f1c["fly"]+=p["cost_fly_km"]*c["D"]; f1c["energy"]+=p["cost_energy_wh"]*c["E"]
                f1c["op"]+=p["cost_op"]; f1c["late"]+=clate
                f2c["down_flow"]+=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
                f2c["late_qual"]+=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
            for r in RIDS:
                for i,p in enumerate(Pd[r]):
                    if yd[(r,i)].X>0.5: f1c["cargo_bus"]+=p["cost"]
                for i,p in enumerate(Pu[r]):
                    if yu[(r,i)].X>0.5:
                        f1c["cargo_bus"]+=p["cost"]
                        rho=max(0.0,p["t_hub"]-m(DEM["metadata"]["d_u_hub"]))/240.0
                        f2c["up_overdue"]+=COL[r]["q_u"]/max(Ns["Q_u"],1e-6)*rho
                for i,p in enumerate(Pa[r]):
                    if ya[(r,i)].X>0.5: f1c["cargo_bus"]+=p["cost"]; f2c["fresh"]+=p["fresh"]
            for ai,(u,v) in enumerate(wait):
                dt=v[1]-u[1]
                for k in KS: f1c["wait"]+=dpar(k)["cost_wait_min"]*dt*fw[(ai,k)].X
            for k in KS: f1c["fix"]+=dpar(k)["cost_fix"]*sum(fs[(hi,k)].X for hi in range(len(src)))
            for g in BACKUP["routes"]:
                if z[g["route_id"]].X>0.5: f1c["backup"]+=g["cost_aux"]; f2c["backup_loss"]+=g["loss_aux"]
            out["f1_comp"]={kk:round(vv,3) for kk,vv in f1c.items()}
            out["f2_comp"]={kk:round(vv,5) for kk,vv in f2c.items()}
            # ---- 等待弧明细(供 SQI η_w/η_c): 每条被用等待弧的站/时长/流量 ----
            warcs=[]
            for ai,(u,v) in enumerate(wait):
                fl=sum(fw[(ai,k)].X for k in KS)
                if fl>0.5: warcs.append({"s":u[0],"dt":v[1]-u[1],"flow":round(fl,1)})
            out["wait_arcs"]=warcs
            # ---- 被选列明细(供无人机运行+SQI): 类型/里程/能耗/服务数/起降站时 ----
            cd=[]
            for r in RIDS:
                if x[r].X<0.5: continue
                c=COL[r]
                cd.append({"k":c["k"],"D":c["D"],"E":c["E"],"nseq":len(c["seq"]),
                           "seq":list(c["seq"]),
                           "sL":c["sL"],"tL":c["tL"],"sR":c["sR"],
                           "t_ready":c.get("t_ready",c.get("tR"))})
            out["cols_detail"]=cd
        return out
    # dual_detail 模式: 双端点(min-f1 / min-f2)各返回全套明细(供六维度消融)
    if ABL.get("dual_detail"):
        d1=solve(sf1=True, want_detail=True)
        d2=solve(sf1=False, want_detail=True)
        if not d1 or not d2:
            return dict(feasible=False, R_feasible=len(RIDS))
        def pack(rd):
            return dict(f1=rd["f1"], f2=rd["f2"], nk=rd["nk"], cols=rd["cols"],
                        backup=rd["backup"], real_cargo=rd["real_cargo"], real_slot=rd["real_slot"],
                        f1_comp=rd["f1_comp"], f2_comp=rd["f2_comp"],
                        wait_arcs=rd["wait_arcs"], cols_detail=rd["cols_detail"])
        return dict(feasible=True, R_feasible=len(RIDS), segQ=d1["segQ"], segH=d1["segH"],
                    min_f1_end=pack(d1), min_f2_end=pack(d2))
    # plan3 模式: 求三代表解(min-f1经济端 / balanced拐点 / min-f2时效端),各返回完整计划(含村序列),供 GIS 图
    if ABL.get("plan3"):
        d1=solve(sf1=True, want_detail=True)     # 经济端 min-f1
        r_lo=solve(sf1=False)                     # 先求 min-f2 值(f1-盲)
        if not d1 or not r_lo:
            return dict(feasible=False, R_feasible=len(RIDS))
        # 时效端字典序: 在 f2<=min_f2 下再 min-f1,取高效角点(避免 f1-盲的被支配劣解)
        d3=solve(eps=r_lo["f2"]+1e-6, sf1=True, want_detail=True)
        if not d3: d3=solve(sf1=False, want_detail=True)
        f2_lo=min(d1["f2"],d3["f2"]); f2_hi=max(d1["f2"],d3["f2"])
        # 拐点 balanced: 优先用传入的 balanced_eps(前沿knee点),否则退回 f2 中点
        beps=ABL.get("balanced_eps")
        if beps is None: beps=f2_lo+(f2_hi-f2_lo)*0.5
        d2=solve(eps=beps, sf1=True, want_detail=True)
        if not d2: d2=d1
        def packp(rd):
            return dict(f1=rd["f1"], f2=rd["f2"], nk=rd["nk"], cols=rd["cols"],
                        backup=rd["backup"], cols_detail=rd["cols_detail"],
                        f1_comp=rd["f1_comp"], f2_comp=rd["f2_comp"])
        return dict(feasible=True, R_feasible=len(RIDS),
                    economy=packp(d1), balanced=packp(d2), service=packp(d3))
    # plan_detail 模式: 只求 min-f1 计划,返回真实逐区段负载明细(供 plan-then-validate)
    if ABL.get("plan_detail"):
        rd_=solve(sf1=True, want_detail=True)
        if not rd_:
            return dict(feasible=False, R_feasible=len(RIDS))
        return dict(feasible=True, R_feasible=len(RIDS), min_f1=rd_["f1"], min_f2=rd_["f2"],
                    nk=rd_["nk"], cols=rd_["cols"], backup=rd_["backup"],
                    real_cargo=rd_["real_cargo"], real_slot=rd_["real_slot"],
                    segQ=rd_["segQ"], segH=rd_["segH"],
                    f1_comp=rd_["f1_comp"], f2_comp=rd_["f2_comp"],
                    wait_arcs=rd_["wait_arcs"], cols_detail=rd_["cols_detail"])
    # eps_grid 模式: 在指定 ε 值上精确求 min-f1, 返回逐 ε 精确点(供与启发式逐点对比)
    if ABL.get("eps_grid") is not None:
        exact=[]
        for eps in ABL["eps_grid"]:
            r=solve(eps=eps,sf1=True)
            if r: exact.append((eps, r["f1"], r["f2"]))
        return dict(feasible=True, R_feasible=len(RIDS), eps_exact=exact)
    r1=solve(sf1=True);r2=solve(sf1=False)
    if not r1 or not r2:
        return dict(feasible=False, R_feasible=len(RIDS), uncov=uncov)
    lo,hi=sorted([r1["f2"],r2["f2"]])
    pts=[]
    for i in range(npts):
        eps=lo+(hi-lo)*i/(npts-1) if npts>1 else hi
        r=solve(eps=eps,sf1=True)
        if r:pts.append((round(r["f1"],1),round(r["f2"],4),r["cols"],r["nk"],len(r["drone_vill"]),len(r["backup"])))
    seen=set();uniq=[]
    for p in sorted(pts):
        if (p[0],p[1]) in seen:continue
        seen.add((p[0],p[1]));uniq.append(p)
    nd=[p for p in uniq if not any((q[0]<=p[0]+1e-6 and q[1]<=p[1]-1e-6) or (q[0]<=p[0]-1e-6 and q[1]<=p[1]+1e-6) for q in uniq if q is not p)]
    res=dict(feasible=True, pareto=nd, R_enum=len(cols), R_feasible=len(RIDS), NST=len(NST),
             ride=len(ride), uncov=uncov, customers=len(VILL), stations=len(SU),
             min_f1=r1["f1"], min_f2=r2["f2"], nk_minf1=r1["nk"], nk_minf2=r2["nk"],
             drone_vill_minf1=r1["drone_vill"], drone_vill_minf2=r2["drone_vill"])
    if verbose:
        print("[%s|ABL=%s] |R_enum|=%d |R_feas|=%d NST=%d 无覆盖=%s"%(dirname,ABL or "完整",len(cols),len(RIDS),len(NST),uncov if uncov else "无"))
        print("  min f1=%.1f(f2=%.3f,机队%s) | min f2=%.3f(f1=%.1f,机队%s) | 非支配点%d"%(
            r1["f1"],r1["f2"],r1["nk"],r2["f2"],r2["f1"],r2["nk"],len(nd)))
    return res
