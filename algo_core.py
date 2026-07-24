#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
algo_core —— MOEA/D-ALNS 启发式引擎(预处理缓存一次 + 固定X快速评估)。
与 solve_core 分工: solve_core=精确/消融一次性求解; algo_core=缓存预处理+重复评估(启发式专用)。
Engine.evaluate(X): 给定选中任务列集合X,固定x求解y/f/z(restricted),返回(f1,f2,feasible,nk)。
只支持完整模型(启发式不需消融开关)。复用 model.md V4 结构。
"""
import json, os, math, itertools, heapq
from collections import defaultdict
import gurobipy as gp
from gurobipy import GRB

def _m(s): h,x=s.split(":");return int(h)*60+int(x)

class Engine:
    def __init__(self, dirname, tl_eval=30, verbose=True, nearK=None):
        self.tl_eval=tl_eval
        self.nearK=nearK   # None=全枚举(小规模); 整数=nearest-K候选剪枝+覆盖保证(大规模)
        D=os.path.join(os.path.dirname(__file__),dirname)
        def L(n): return json.load(open(os.path.join(D,"case_%s.json"%n),encoding="utf-8"))
        self.CUS,self.DEM,self.DIST,self.BUS,self.FLEET,self.META,self.COST,self.BACKUP = (L(x) for x in
            ["customers","demand","distance","bus_network","drone_fleet","meta","cost_params","backup_routes"])
        self._preprocess(verbose)

    def _preprocess(self, verbose):
        m=_m
        DEM,DIST,BUS,FLEET,META,COST,BACKUP=self.DEM,self.DIST,self.BUS,self.FLEET,self.META,self.COST,self.BACKUP
        self.VILL=META["sets"]["V"]; self.SU=META["sets"]["SU"]; self.HUB=META["sets"]["H"]
        self.S0=META["sets"]["s0"]; self.KS=META["sets"]["K"]
        VILL,SU,HUB,S0,KS=self.VILL,self.SU,self.HUB,self.S0,self.KS
        self.dem=DEM["villages"]; dem=self.dem
        self.dpar=lambda k:FLEET["types"][k]; dpar=self.dpar
        self.T0,self.TEND=m(META["planning_horizon"][0]),m(META["planning_horizon"][1])
        T0,TEND=self.T0,self.TEND
        dd=DIST["drone_distance"]; self.dd=dd
        def power(k,Ld):
            (a0,P0),(a1,P1)=dpar(k)["power_curve"]
            if Ld<=a0:return P0
            if Ld>=a1:return P1
            return P0+(P1-P0)*(Ld-a0)/(a1-a0)
        def stop_time(tr,s,which):
            for st in tr["stops"]:
                if st["station"]==s: return None if st[which] is None else m(st[which])
            return None
        self.stop_time=stop_time
        LAUNCH=[s for s in SU if s!=S0]
        cug=FLEET["global_op"]["delta_cug_min"]; self.cug=cug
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
        # nearest-K 候选客户剪枝(控大规模枚举爆炸) + 覆盖保证(每个9km可达客户强制进最近站)
        # self.nearK=None → 全枚举(小规模,保持原结果); 设整数 → nearest-K
        nearK=getattr(self,"nearK",None)
        if nearK is None:
            cand={s:[v for v in VILL if dd[s][v]<=RANGE_KM] for s in LAUNCH}
        else:
            cand={s:set(sorted([v for v in VILL if dd[s][v]<=RANGE_KM],key=lambda v:dd[s][v])[:nearK]) for s in LAUNCH}
            # 覆盖保证: 每个9km可达客户加入其最近可达站(平衡枚举规模与覆盖)
            for v in VILL:
                reach=[s for s in LAUNCH if dd[s][v]<=RANGE_KM]
                if reach:
                    nearest=min(reach,key=lambda s:dd[s][v]); cand[nearest].add(v)
            cand={s:sorted(cs,key=lambda v:dd[s][v]) for s,cs in cand.items()}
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
            return dict(k=k,sL=sL,tL=round(tL,1),seq=list(seq),sR=sR,tR=round(tR,1),D=round(sum(dseq),3),E=round(E,1),
                        tsrv={i:round(tsrv[i],1) for i in seq},xi={i:round(xi[i],2) for i in seq},
                        q_d=round(sum(dem[i]["q_d"] for i in seq),2),q_u=round(sum(dem[i]["q_u"] for i in seq),2),
                        q_a=round(sum(dem[i]["q_a"] for i in seq),2))
        cols=[]
        for k in KS:
            for sL in LAUNCH:
                cs=cand[sL];tLs=sorted(TL[(sL,k)])
                for rlen in range(1,MAXLEN+1):
                    for seq in itertools.permutations(cs,rlen):
                        for sR in LAUNCH:
                            for tL in tLs:
                                c=build_col(k,sL,tL,seq,sR)
                                if c:cols.append(c)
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
        self.n_enum=len(cols)
        # 货物路径(Dijkstra穿换乘)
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
        self.COLS=[c for c in pruned if ok_col(c)]
        self.RIDS=[c["rid"] for c in self.COLS]; self.COL={c["rid"]:c for c in self.COLS}
        self.Pd,self.Pu,self.Pa=Pd,Pu,Pa
        # 客户→可覆盖列
        self.cust_cols=defaultdict(list)
        for c in self.COLS:
            for i in c["seq"]: self.cust_cols[i].append(c["rid"])
        # 时空网络
        events=defaultdict(set)
        for tr in BUS["trips"]:
            for st in tr["stops"]:
                s=st["station"]
                if s not in SU:continue
                if st["arr"]:events[s].add(m(st["arr"]))
                if st["dep"]:events[s].add(m(st["dep"]))
        for c in self.COLS:
            events[c["sL"]].add(int(round(c["tL"])));events[c["sR"]].add(int(round(c["t_ready"])))
        for s in SU:events[s].add(T0);events[s].add(TEND)
        self.NST=[(s,t) for s in SU for t in sorted(events[s])]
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
        self.wait,self.ride=wait,ride
        self.src=[(h,T0) for h in HUB];self.snk=[(h,TEND) for h in HUB]
        self.inw=defaultdict(list);self.outw=defaultdict(list);self.inr=defaultdict(list);self.outr=defaultdict(list)
        for ai,(u,v) in enumerate(wait):self.outw[u].append(ai);self.inw[v].append(ai)
        for ai,(u,v,sg) in enumerate(ride):self.outr[u].append(ai);self.inr[v].append(ai)
        segQ={};segH={}
        for tr in BUS["trips"]:
            for sg in tr["segments"]:
                seg="%s|%s"%(tr["trip_id"],sg["l"]);segQ[seg]=sg["residual_cargo_kg"];segH[seg]=sg["drone_slots"]
        self.segQ,self.segH=segQ,segH
        self.power=power
        if verbose:
            print("[Engine %s] R_enum=%d R_feas=%d NST=%d 客户%d 起降站%d"%(
                self.META["instance"],self.n_enum,len(self.RIDS),len(self.NST),len(VILL),len(SU)))

    def full_pareto_ref(self):
        """备用: 全备用车方案的(f1,f2)作HV参考基准"""
        bk=self.BACKUP["routes"]; dem=self.dem
        f1=sum(g["cost_aux"] for g in bk)  # 所有客户备用(上界)
        return f1

    def evaluate(self, X, eps=None, sf1=True):
        """给定选中任务列集合X(rid列表/集合),固定x,求解y/f/z,返回dict(f1,f2,feasible,nk,backup)。
           X中的列必须客户互不相交(解编码保证);未覆盖客户由单客户备用兜底。"""
        Xset=set(X)
        COL=self.COL;Pd,Pu,Pa=self.Pd,self.Pu,self.Pa;dpar=self.dpar;dem=self.dem
        KS=self.KS;VILL=self.VILL;m=_m
        md=gp.Model("eval");md.Params.OutputFlag=0;md.Params.MIPGap=1e-3;md.Params.TimeLimit=self.tl_eval
        # x固定: 只对Xset的列建变量并=1(其余不建,等价x_r=0)
        RX=[r for r in Xset if r in COL]
        x={r:1.0 for r in RX}  # 常量
        yd={};yu={};ya={}
        for r in RX:
            for i in range(len(Pd[r])):yd[(r,i)]=md.addVar(vtype=GRB.BINARY)
            for i in range(len(Pu[r])):yu[(r,i)]=md.addVar(vtype=GRB.BINARY)
            for i in range(len(Pa[r])):ya[(r,i)]=md.addVar(vtype=GRB.BINARY)
        wait,ride,src,snk=self.wait,self.ride,self.src,self.snk
        fw={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(wait)) for k in KS}
        fr={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(ride)) for k in KS}
        fs={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(src)) for k in KS}
        fk={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(snk)) for k in KS}
        # 备用: 未被X覆盖的客户→其单客户备用路线(直接确定,不做变量)
        covered=set(i for r in RX for i in COL[r]["seq"])
        # 校验X内客户互不相交(解编码应保证)
        seen=set();conflict=False
        for r in RX:
            for i in COL[r]["seq"]:
                if i in seen: conflict=True
                seen.add(i)
        if conflict:
            return dict(feasible=False,reason="X内客户重叠")
        uncov=[i for i in VILL if i not in covered]
        bk_by_v={g["villages"][0]:g for g in self.BACKUP["routes"] if len(g["villages"])==1}
        # C-LINK
        for r in RX:
            c=COL[r]
            if c["q_d"]>1e-9:md.addConstr(gp.quicksum(yd[(r,i)] for i in range(len(Pd[r])))==1)
            if c["q_u"]>1e-9:md.addConstr(gp.quicksum(yu[(r,i)] for i in range(len(Pu[r])))==1)
            if c["q_a"]>1e-9:md.addConstr(gp.quicksum(ya[(r,i)] for i in range(len(Pa[r])))==1)
        # C-CAP
        sl=defaultdict(gp.LinExpr)
        for r in RX:
            c=COL[r]
            for i,p in enumerate(Pd[r]):
                for sg in p["segs"]:sl[sg]+=c["q_d"]*yd[(r,i)]
            for i,p in enumerate(Pu[r]):
                for sg in p["segs"]:sl[sg]+=c["q_u"]*yu[(r,i)]
            for i,p in enumerate(Pa[r]):
                for sg in p["segs"]:sl[sg]+=c["q_a"]*ya[(r,i)]
        for sg,e in sl.items():
            if sg in self.segQ:md.addConstr(e<=self.segQ[sg])
        # C-FLOW (x固定为常量)
        lau=defaultdict(list);ret=defaultdict(list)
        for r in RX:
            c=COL[r];lau[((c["sL"],int(round(c["tL"]))),c["k"])].append(r);ret[((c["sR"],int(round(c["t_ready"]))),c["k"])].append(r)
        for nd in self.NST:
            for k in KS:
                inf=gp.quicksum(fw[(ai,k)] for ai in self.inw[nd])+gp.quicksum(fr[(ai,k)] for ai in self.inr[nd])
                ouf=gp.quicksum(fw[(ai,k)] for ai in self.outw[nd])+gp.quicksum(fr[(ai,k)] for ai in self.outr[nd])
                for hi,h in enumerate(src):
                    if h==nd:inf+=fs[(hi,k)]
                for hi,h in enumerate(snk):
                    if h==nd:ouf+=fk[(hi,k)]
                nret=len(ret[(nd,k)]);ncon=len(lau[(nd,k)])   # x固定→常量
                md.addConstr(inf+nret==ouf+ncon)
        for k in KS:
            md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))==gp.quicksum(fk[(hi,k)] for hi in range(len(snk))))
        # C-SLOT
        ss=defaultdict(gp.LinExpr)
        for ai,(u,v,sg) in enumerate(ride):
            for k in KS:ss[sg]+=dpar(k)["slots_occupied"]*fr[(ai,k)]
        for sg,e in ss.items():
            if sg in self.segH:md.addConstr(e<=self.segH[sg])
        # C-FLEET
        for k in KS:
            md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))<=dpar(k)["fleet_max"])
        # f1
        f1=gp.LinExpr()
        for r in RX:
            c=COL[r];p=dpar(c["k"])
            clate=self.COST["penalty"]["c_pen_per_min_kg"]*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
            f1+=(p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]+p["cost_op"]+clate)  # x=1常量
        for r in RX:
            for i,p in enumerate(Pd[r]):f1+=p["cost"]*yd[(r,i)]
            for i,p in enumerate(Pu[r]):f1+=p["cost"]*yu[(r,i)]
            for i,p in enumerate(Pa[r]):f1+=p["cost"]*ya[(r,i)]
        for ai,(u,v) in enumerate(wait):
            dt=v[1]-u[1]
            for k in KS:f1+=dpar(k)["cost_wait_min"]*dt*fw[(ai,k)]
        for k in KS:f1+=dpar(k)["cost_fix"]*gp.quicksum(fs[(hi,k)] for hi in range(len(src)))
        bk_cost=sum(bk_by_v[i]["cost_aux"] for i in uncov if i in bk_by_v)
        f1+=bk_cost
        # f2
        Ns=self.META["norm_scales"];f2=gp.LinExpr()
        for r in RX:
            c=COL[r]
            nu_d=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
            lam=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
            f2+=(nu_d+lam)  # x=1常量
        for r in RX:
            c=COL[r]
            for i,p in enumerate(Pu[r]):
                rho=max(0.0,p["t_hub"]-m(self.DEM["metadata"]["d_u_hub"]))/240.0;f2+=c["q_u"]/max(Ns["Q_u"],1e-6)*rho*yu[(r,i)]
            for i,p in enumerate(Pa[r]):f2+=p["fresh"]*ya[(r,i)]
        bk_loss=sum(bk_by_v[i]["loss_aux"] for i in uncov if i in bk_by_v)
        f2+=bk_loss
        if sf1:
            md.setObjective(f1,GRB.MINIMIZE)
            if eps is not None:md.addConstr(f2<=eps)
        else:
            md.setObjective(f2,GRB.MINIMIZE)
        md.optimize()
        if md.Status not in (GRB.OPTIMAL,GRB.TIME_LIMIT) or md.SolCount==0:
            return dict(feasible=False,reason="MILP无解")
        nk={k:sum(fs[(hi,k)].X for hi in range(len(src))) for k in KS}
        return dict(feasible=True,f1=f1.getValue(),f2=f2.getValue(),nk=nk,n_uncov=len(uncov),cols=len(RX))

    # ------------------------------------------------------------------ #
    def solve_fixopt(self, fixed_rids, Fprime, eps=None, sf1=True, tl=None):
        """
        MIP-based LNS 的局部精确优化(fix-and-optimize):
          fixed_rids: 固定 x_r=1 的列(覆盖 V\\Fprime, 客户互不相交且⊆V\\Fprime)
          Fprime:     被释放重优化的客户子集
        释放所有客户集⊆Fprime的候选列 x_r∈{0,1}, 让Gurobi联合精确选列+y+f+z,
        Fprime客户由所选列或单客户备用z_v覆盖(C-COV等式)。V\\Fprime由fixed_rids保证。
        返回 dict(feasible,f1,f2,nk,sel_free[被选中的释放列],uncov_F[Fprime中走备用的客户])。
        """
        COL=self.COL;Pd,Pu,Pa=self.Pd,self.Pu,self.Pa;dpar=self.dpar;dem=self.dem
        KS=self.KS;VILL=self.VILL;m=_m
        Fset=set(Fprime)
        # 释放列: 客户集⊆Fprime 的所有可行列
        free_rids=[c["rid"] for c in self.COLS if c["_cset"]<=Fset]
        RXf=list(fixed_rids)           # x=1
        RXo=free_rids                  # x∈{0,1}
        RX=RXf+RXo
        md=gp.Model("fixopt");md.Params.OutputFlag=0;md.Params.MIPGap=5e-3
        md.Params.TimeLimit=tl if tl is not None else self.tl_eval
        # 选列变量
        xf={r:md.addVar(vtype=GRB.BINARY) for r in RXo}   # 释放列
        def xval(r): return 1.0 if r in set(RXf) else xf[r]   # 统一取值(fixed=1)
        RXf_set=set(RXf)
        # y 变量(所有列都建, fixed 与 free 一致处理)
        yd={};yu={};ya={}
        for r in RX:
            for i in range(len(Pd[r])):yd[(r,i)]=md.addVar(vtype=GRB.BINARY)
            for i in range(len(Pu[r])):yu[(r,i)]=md.addVar(vtype=GRB.BINARY)
            for i in range(len(Pa[r])):ya[(r,i)]=md.addVar(vtype=GRB.BINARY)
        wait,ride,src,snk=self.wait,self.ride,self.src,self.snk
        fw={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(wait)) for k in KS}
        fr={(ai,k):md.addVar(vtype=GRB.INTEGER,lb=0) for ai in range(len(ride)) for k in KS}
        fs={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(src)) for k in KS}
        fk={(hi,k):md.addVar(vtype=GRB.INTEGER,lb=0) for hi in range(len(snk)) for k in KS}
        bk_by_v={g["villages"][0]:g for g in self.BACKUP["routes"] if len(g["villages"])==1}
        # V\Fprime 中被 fixed 覆盖的客户
        C_fixed=set(i for r in RXf for i in COL[r]["seq"])
        const_backup=[i for i in VILL if i not in Fset and i not in C_fixed]  # 常量备用
        # 备用变量: 仅 Fprime 客户
        zf={v:md.addVar(vtype=GRB.BINARY) for v in Fset}
        # C-COV: Fprime 客户 由释放列或备用覆盖(等式)
        free_cover=defaultdict(list)
        for r in RXo:
            for i in COL[r]["seq"]: free_cover[i].append(r)
        for v in Fset:
            md.addConstr(gp.quicksum(xf[r] for r in free_cover.get(v,[]))+zf[v]==1)
        # C-LINK: fixed→=1, free→=x_r
        for r in RX:
            c=COL[r]; xr=(1.0 if r in RXf_set else xf[r])
            if c["q_d"]>1e-9:md.addConstr(gp.quicksum(yd[(r,i)] for i in range(len(Pd[r])))==xr)
            if c["q_u"]>1e-9:md.addConstr(gp.quicksum(yu[(r,i)] for i in range(len(Pu[r])))==xr)
            if c["q_a"]>1e-9:md.addConstr(gp.quicksum(ya[(r,i)] for i in range(len(Pa[r])))==xr)
        # C-CAP
        sl=defaultdict(gp.LinExpr)
        for r in RX:
            c=COL[r]
            for i,p in enumerate(Pd[r]):
                for sg in p["segs"]:sl[sg]+=c["q_d"]*yd[(r,i)]
            for i,p in enumerate(Pu[r]):
                for sg in p["segs"]:sl[sg]+=c["q_u"]*yu[(r,i)]
            for i,p in enumerate(Pa[r]):
                for sg in p["segs"]:sl[sg]+=c["q_a"]*ya[(r,i)]
        for sg,e in sl.items():
            if sg in self.segQ:md.addConstr(e<=self.segQ[sg])
        # C-FLOW: fixed 列 launch/return 为常量, free 列为 x_r
        lau=defaultdict(list);ret=defaultdict(list)
        for r in RX:
            c=COL[r]
            lau[((c["sL"],int(round(c["tL"]))),c["k"])].append(r)
            ret[((c["sR"],int(round(c["t_ready"]))),c["k"])].append(r)
        for nd in self.NST:
            for k in KS:
                inf=gp.quicksum(fw[(ai,k)] for ai in self.inw[nd])+gp.quicksum(fr[(ai,k)] for ai in self.inr[nd])
                ouf=gp.quicksum(fw[(ai,k)] for ai in self.outw[nd])+gp.quicksum(fr[(ai,k)] for ai in self.outr[nd])
                for hi,h in enumerate(src):
                    if h==nd:inf+=fs[(hi,k)]
                for hi,h in enumerate(snk):
                    if h==nd:ouf+=fk[(hi,k)]
                rel=gp.quicksum((1.0 if r in RXf_set else xf[r]) for r in ret[(nd,k)])
                con=gp.quicksum((1.0 if r in RXf_set else xf[r]) for r in lau[(nd,k)])
                md.addConstr(inf+rel==ouf+con)
        for k in KS:
            md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))==gp.quicksum(fk[(hi,k)] for hi in range(len(snk))))
        # C-SLOT
        ss=defaultdict(gp.LinExpr)
        for ai,(u,v,sg) in enumerate(ride):
            for k in KS:ss[sg]+=dpar(k)["slots_occupied"]*fr[(ai,k)]
        for sg,e in ss.items():
            if sg in self.segH:md.addConstr(e<=self.segH[sg])
        # C-FLEET
        for k in KS:
            md.addConstr(gp.quicksum(fs[(hi,k)] for hi in range(len(src)))<=dpar(k)["fleet_max"])
        # 目标
        f1=gp.LinExpr()
        for r in RX:
            c=COL[r];p=dpar(c["k"]);xr=(1.0 if r in RXf_set else xf[r])
            clate=self.COST["penalty"]["c_pen_per_min_kg"]*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
            f1+=(p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]+p["cost_op"]+clate)*xr
        for r in RX:
            for i,p in enumerate(Pd[r]):f1+=p["cost"]*yd[(r,i)]
            for i,p in enumerate(Pu[r]):f1+=p["cost"]*yu[(r,i)]
            for i,p in enumerate(Pa[r]):f1+=p["cost"]*ya[(r,i)]
        for ai,(u,v) in enumerate(wait):
            dt=v[1]-u[1]
            for k in KS:f1+=dpar(k)["cost_wait_min"]*dt*fw[(ai,k)]
        for k in KS:f1+=dpar(k)["cost_fix"]*gp.quicksum(fs[(hi,k)] for hi in range(len(src)))
        f1+=sum(bk_by_v[i]["cost_aux"] for i in const_backup if i in bk_by_v)     # 常量备用
        f1+=gp.quicksum(bk_by_v[v]["cost_aux"]*zf[v] for v in Fset if v in bk_by_v)  # 变量备用
        Ns=self.META["norm_scales"];f2=gp.LinExpr()
        for r in RX:
            c=COL[r];xr=(1.0 if r in RXf_set else xf[r])
            nu_d=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
            lam=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
            f2+=(nu_d+lam)*xr
        for r in RX:
            c=COL[r]
            for i,p in enumerate(Pu[r]):
                rho=max(0.0,p["t_hub"]-m(self.DEM["metadata"]["d_u_hub"]))/240.0;f2+=c["q_u"]/max(Ns["Q_u"],1e-6)*rho*yu[(r,i)]
            for i,p in enumerate(Pa[r]):f2+=p["fresh"]*ya[(r,i)]
        f2+=sum(bk_by_v[i]["loss_aux"] for i in const_backup if i in bk_by_v)
        f2+=gp.quicksum(bk_by_v[v]["loss_aux"]*zf[v] for v in Fset if v in bk_by_v)
        if sf1:
            md.setObjective(f1,GRB.MINIMIZE)
            if eps is not None:md.addConstr(f2<=eps)
        else:
            md.setObjective(f2,GRB.MINIMIZE)
        md.optimize()
        if md.Status not in (GRB.OPTIMAL,GRB.TIME_LIMIT) or md.SolCount==0:
            return dict(feasible=False,reason="fixopt无解")
        nk={k:sum(fs[(hi,k)].X for hi in range(len(src))) for k in KS}
        sel_free=[r for r in RXo if xf[r].X>0.5]
        # 新解 X = fixed + 被选释放列
        newX=set(RXf)|set(sel_free)
        return dict(feasible=True,f1=f1.getValue(),f2=f2.getValue(),nk=nk,
                    newX=newX,sel_free=sel_free)

    # ------------------------------------------------------------------ #
    def lp_relax(self, w, amort_per_col=None, tl=30):
        """
        LP 松弛引导: 解集合划分 LP(x_r∈[0,1])，返回每列的分数值 x_r* ∈ [0,1]。
        目标 = 标量化 (λ_1·f̃_1 + λ_2·f̃_2)，固定成本按 amort_per_col 摊销到每列。
        amort_per_col: dict k->float，不提供时自动从列池统计均值链长估算。
        返回 dict rid->x_r* (LP最优时) 或 None (失败降级贪心)。
        """
        m=_m; RIDS=self.RIDS; COL=self.COL; dem=self.dem
        dpar=self.dpar; KS=self.KS; Ns=self.META["norm_scales"]

        # 估算每列摊销的固定成本
        if amort_per_col is None:
            amort_per_col={}
            from collections import Counter
            for k in KS:
                k_cols=[c for c in self.COLS if c["k"]==k]
                avg_len=sum(len(c["seq"]) for c in k_cols)/max(1,len(k_cols))
                # 估算同一架无人机一天飞几条列:用列平均长度和班次密度粗估
                est_chain=max(2.0, avg_len)   # 至少2条链才开合算
                amort_per_col[k]=dpar(k)["cost_fix"]/est_chain

        md=gp.Model("lp_relax"); md.Params.OutputFlag=0; md.Params.TimeLimit=tl
        # LP 变量 (连续,弛豫整数)
        x={r:md.addVar(lb=0,ub=1) for r in RIDS}
        bk_by_v={g["villages"][0]:g for g in self.BACKUP["routes"] if len(g["villages"])==1}
        z={v:md.addVar(lb=0,ub=1) for v in self.VILL}
        # C-COV 等式
        for v in self.VILL:
            md.addConstr(gp.quicksum(x[r] for r in self.cust_cols[v])+z[v]==1)
        # C-CAP 简化: 每列用第一条(最短)货物路径的区段
        from collections import defaultdict
        sl=defaultdict(gp.LinExpr)
        for r in RIDS:
            c=COL[r]
            if self.Pd[r]:
                for sg in self.Pd[r][0]["segs"]: sl[sg]+=c["q_d"]*x[r]
            if self.Pu[r]:
                for sg in self.Pu[r][0]["segs"]: sl[sg]+=c["q_u"]*x[r]
            if self.Pa[r]:
                for sg in self.Pa[r][0]["segs"]: sl[sg]+=c["q_a"]*x[r]
        for sg,e in sl.items():
            if sg in self.segQ: md.addConstr(e<=self.segQ[sg])
        # 标量化目标
        obj=gp.LinExpr()
        c_pen=self.COST["penalty"]["c_pen_per_min_kg"]
        d_u_hub=m(self.DEM["metadata"]["d_u_hub"])
        for r in RIDS:
            c=COL[r]; p=dpar(c["k"])
            fly=p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]+p["cost_op"]
            amort=amort_per_col.get(c["k"],p["cost_fix"]/3)
            clate=c_pen*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
            f1_col=(fly+amort+clate)/max(abs(self.META.get("f1_scale",1000)),1)
            f2_col=(sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
                    +sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"]))
            # 加上货物路径持有成本近似
            cargo_cost=0
            if self.Pd[r]: cargo_cost+=self.Pd[r][0]["cost"]
            if self.Pu[r]: cargo_cost+=self.Pu[r][0]["cost"]
            if self.Pa[r]: cargo_cost+=self.Pa[r][0]["cost"]
            f1_col+=(cargo_cost)/max(abs(self.META.get("f1_scale",1000)),1)
            obj+=(w[0]*f1_col+w[1]*f2_col)*x[r]
        for v in self.VILL:
            if v in bk_by_v:
                g=bk_by_v[v]
                f1_bk=g["cost_aux"]/max(abs(self.META.get("f1_scale",1000)),1)
                f2_bk=g["loss_aux"]
                obj+=(w[0]*f1_bk+w[1]*f2_bk)*z[v]
        md.setObjective(obj,GRB.MINIMIZE)
        md.optimize()
        if md.Status not in (GRB.OPTIMAL,GRB.TIME_LIMIT) or md.SolCount==0:
            return None
        return {r:x[r].X for r in RIDS}

    def _reach_all(self, from_s, avail_t):
        """
        从 (from_s, avail_t) 在公交网络做 Dijkstra，返回 {station: earliest_arrival}。
        无人机在 from_s 于 avail_t 可用，可搭乘任何从 from_s 出发时刻 >= avail_t 的班次。
        """
        best={from_s:avail_t}; pq=[(avail_t,from_s)]
        import heapq as hq
        while pq:
            t,s=hq.heappop(pq)
            if t>best.get(s,1e18)+1e-9: continue
            for tr in self.BUS["trips"]:
                stops=tr["stops"]
                # 找该站在本班的索引
                idx=-1
                for ii,st in enumerate(stops):
                    if st["station"]==s: idx=ii; break
                if idx<0: continue
                dep=stops[idx]["dep"]
                if dep is None or _m(dep)<t-1e-6: continue
                dep_t=_m(dep)
                for jj in range(idx,len(stops)-1):
                    s2=stops[jj+1]["station"]
                    arr2=stops[jj+1]["arr"]
                    if arr2 is None: continue
                    a2=_m(arr2)
                    if a2<best.get(s2,1e18)-1e-6:
                        best[s2]=a2; hq.heappush(pq,(a2,s2))
        return best

    def precompute_successors(self):
        """
        预计算每列的同机型可衔接后继列(含跨站公交转移,多轮复用链意识)。
        successor[rid] = sorted list of (wait_min, rid')
        succ_set[rid]  = frozenset of successor rids (O(1) 查询)
        跨站逻辑: 无人机从 sR(r) 于 t_ready(r) 出发, 通过班次到达 sL(r'),
                  需在 tL(r')-setup_k 前到达.
        """
        from collections import defaultdict
        by_k_sL=defaultdict(list)
        for c in self.COLS: by_k_sL[(c["k"],c["sL"])].append(c)

        # ---- 按 (sR, t_ready 取整分) 分组共享 Dijkstra ----
        from_groups=defaultdict(list)
        for c in self.COLS:
            key=(c["sR"],int(round(c["t_ready"])))
            from_groups[key].append(c["rid"])

        origin_reach={}   # (sR, t_rounded) -> {station: earliest_arrival}
        for (orig_s,orig_t) in from_groups:
            origin_reach[(orig_s,orig_t)]=self._reach_all(orig_s,orig_t)

        # ---- 逐列建后继表 ----
        self.successors={}; self.succ_set={}
        for c in self.COLS:
            k=c["k"]; sR=c["sR"]; t_ready=c["t_ready"]
            op=self.dpar(k)["op_times_min"]
            setup=op["off"]+self.cug+op["load"]+op["prep"]

            seen={}   # rid -> min_wait

            # (A) 同站后继
            for c2 in by_k_sL.get((k,sR),[]):
                if c2["tL"]>=t_ready and c2["rid"]!=c["rid"]:
                    wait=c2["tL"]-t_ready
                    if c2["rid"] not in seen or wait<seen[c2["rid"]]:
                        seen[c2["rid"]]=wait

            # (B) 跨站后继: 查 Dijkstra 结果
            orig_key=(sR,int(round(t_ready)))
            reachable=origin_reach.get(orig_key,{})
            for s2,arr_t in reachable.items():
                if s2==sR: continue   # 同站已处理
                for c2 in by_k_sL.get((k,s2),[]):
                    if c2["rid"]==c["rid"]: continue
                    # 无人机到达 s2 at arr_t; 需 arr_t + setup <= tL(c2)
                    if arr_t+setup<=c2["tL"]+1e-6:
                        wait=c2["tL"]-t_ready
                        if wait>=0 and (c2["rid"] not in seen or wait<seen[c2["rid"]]):
                            seen[c2["rid"]]=wait

            self.successors[c["rid"]]=sorted((w,r) for r,w in seen.items())
            self.succ_set[c["rid"]]=frozenset(seen.keys())

    def fast_decode(self, X, w=(0.5, 0.5)):
        """
        快速解码器: 替代 evaluate(X), 不调 Gurobi, ~1ms。
        给定选中列集合 X(客户互不相交), 解析计算 (f1, f2)。
        步骤:
          1. 逐列成本(精确)
          2. 贪心最优货物路径(考虑权重λ)
          3. 贪心链分配 → 机队数 + 等待成本
          4. 备用车兜底未覆盖客户
        返回 dict(f1, f2, feasible, nk, n_uncov)。
        """
        m=_m; COL=self.COL; dem=self.dem; dpar=self.dpar
        Pd,Pu,Pa=self.Pd,self.Pu,self.Pa
        VILL=self.VILL; KS=self.KS; Ns=self.META["norm_scales"]
        c_pen=self.COST["penalty"]["c_pen_per_min_kg"]
        d_u_hub=m(self.DEM["metadata"]["d_u_hub"])
        bk_by_v={g["villages"][0]:g for g in self.BACKUP["routes"] if len(g["villages"])==1}
        X=set(X)
        if not X:
            bk_f1=sum(bk_by_v[v]["cost_aux"] for v in VILL if v in bk_by_v)
            bk_f2=sum(bk_by_v[v]["loss_aux"] for v in VILL if v in bk_by_v)
            return dict(feasible=True,f1=bk_f1,f2=bk_f2,nk={k:0 for k in KS},n_uncov=len(VILL))
        # 互不相交校验
        covered=set()
        for r in X:
            if not COL[r]["_cset"].isdisjoint(covered):
                return dict(feasible=False,reason="列内客户重叠")
            covered|=COL[r]["_cset"]
        uncov=[v for v in VILL if v not in covered]
        # ===== 1. 逐列精确成本 =====
        f1_cols=0.0; f2_cols=0.0
        for r in X:
            c=COL[r]; p=dpar(c["k"])
            fly=p["cost_fly_km"]*c["D"]+p["cost_energy_wh"]*c["E"]+p["cost_op"]
            clate=c_pen*sum(c["xi"][i]*(dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"]) for i in c["seq"])
            f1_cols+=fly+clate
            nu_d=sum(dem[i]["q_d"]/max(Ns["Q_d"],1e-6)*(c["tsrv"][i]-m(dem[i]["r_d"]))/240.0 for i in c["seq"])
            lam=sum((dem[i]["q_d"]+dem[i]["q_u"]+dem[i]["q_a"])/max(Ns["Q_tot"],1e-6)*c["xi"][i]/60.0 for i in c["seq"])
            f2_cols+=nu_d+lam
        # ===== 2. 贪心货物路径(按标量化目标最优) =====
        f1_cargo=0.0; f2_cargo=0.0
        for r in X:
            c=COL[r]
            if Pd[r]:
                # 下行: 只影响 f1(货运成本)
                f1_cargo+=Pd[r][0]["cost"]  # 取最省路径
            if Pu[r]:
                # 上行快递: 同时影响 f1 和 f2(超期损失)
                def pu_score(p2,c=c):
                    rho=max(0.0,p2["t_hub"]-d_u_hub)/240.0
                    return w[0]*p2["cost"]+w[1]*c["q_u"]/max(Ns["Q_u"],1e-6)*rho*100
                bp=min(Pu[r],key=pu_score)
                f1_cargo+=bp["cost"]
                f2_cargo+=c["q_u"]/max(Ns["Q_u"],1e-6)*max(0.0,bp["t_hub"]-d_u_hub)/240.0
            if Pa[r]:
                # 农产品: f1(货运)+f2(新鲜度)
                def pa_score(p2):
                    return w[0]*p2["cost"]+w[1]*p2["fresh"]*100
                bp=min(Pa[r],key=pa_score)
                f1_cargo+=bp["cost"]
                f2_cargo+=bp["fresh"]
        # ===== 3. 最优链分配(增广路径二分图最大匹配) → 精确机队数 & 等待成本 =====
        nk={}; f1_wait=0.0; f1_fix=0.0
        succ_set=self.succ_set
        for k in KS:
            rids_k=sorted([r for r in X if COL[r]["k"]==k],key=lambda r:COL[r]["tL"])
            if not rids_k: nk[k]=0; continue
            p=dpar(k); Xset_k=frozenset(rids_k)
            # 二分图: 左=rids_k(作前驱), 右=rids_k(作后继)
            # 边(r,r'): r'在X_k中且r'在succ_set[r]中
            adj={r:[r2 for r2 in succ_set.get(r,frozenset()) if r2 in Xset_k] for r in rids_k}
            match_l={}  # 右节点r' -> 匹配到的左节点r
            def augment(u,vis):
                for v in adj[u]:
                    if v not in vis:
                        vis.add(v)
                        if v not in match_l or augment(match_l[v],vis):
                            match_l[v]=u; return True
                return False
            n_matched=sum(1 for r in rids_k if augment(r,set()))
            # 从匹配重建链(最小路径覆盖 = |X_k| - n_matched)
            match_r={r:r2 for r2,r in match_l.items()}  # 前驱->后继
            # 链头 = 不是任何链的后继的节点
            is_tail=set(match_l.keys())
            heads=[r for r in rids_k if r not in is_tail]
            total_wait=0.0
            for head in heads:
                cur=head
                while cur in match_r:
                    nxt=match_r[cur]
                    total_wait+=COL[nxt]["tL"]-COL[cur]["t_ready"]
                    cur=nxt
            nk[k]=len(heads)
            f1_wait+=p["cost_wait_min"]*total_wait
            f1_fix+=p["cost_fix"]*len(heads)
        # ===== 4. 备用车 =====
        f1_bk=sum(bk_by_v[v]["cost_aux"] for v in uncov if v in bk_by_v)
        f2_bk=sum(bk_by_v[v]["loss_aux"] for v in uncov if v in bk_by_v)
        return dict(feasible=True,
                    f1=f1_cols+f1_cargo+f1_wait+f1_fix+f1_bk,
                    f2=f2_cols+f2_cargo+f2_bk,
                    nk=nk,n_uncov=len(uncov))

if __name__=="__main__":
    import io,sys; sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
    # 自测: 空X(全备用) + 单列X
    eng=Engine("data_m50",tl_eval=30)
    r0=eng.evaluate(set())
    print("空X(全备用): feasible=%s f1=%.1f f2=%.3f"%(r0["feasible"],r0.get("f1",-1),r0.get("f2",-1)))
    # 取一条覆盖客户最多的单列
    c1=max(eng.COLS,key=lambda c:len(c["seq"]))
    r1=eng.evaluate({c1["rid"]})
    print("单列%s(客户%s): feasible=%s f1=%.1f f2=%.3f nk=%s"%(c1["rid"],c1["seq"],r1["feasible"],r1.get("f1",-1),r1.get("f2",-1),r1.get("nk")))
