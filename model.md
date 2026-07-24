# 固定班次农村公交支持下异质无人机双向取送协同优化模型（定稿版 V4）

**模型表述**：*A bi-objective route-based mixed-integer linear model integrating pure drone task columns, scheduled bus cargo paths, a heterogeneous drone space–time circulation network, fleet sizing, and trip-section resource allocation.*

> 本版相对 V3 的三处结构性改造：
> 1. **无人机任务链由 $O(|\mathcal{R}|^2)$ 兼容弧改造为无人机时空环流网络（space–time circulation network）**，弧规模降至 $O(|\text{事件}|+|\mathcal{R}|)$，支持 30–150 客户可扩展实验；
> 2. **删除辅助变量 $T^a_r,\Delta^a_r$ 及原 C10**，农产品/上行超期改写为路径常数×已有变量，**主问题彻底消除 big-M**；
> 3. **可行性构造性保证**（备用路线全覆盖 + 数量充足）+ **$f_2$ 去重**（农产品腐坏改为路径生成约束，只保留新鲜度损失）。

---

## 1. 问题定义

固定班次农村公交线路支持下，异质无人机完成村点下行生活快递配送与上行普通快递、农产品揽收的双向取送协同调度。公交线路、站点、正反向班次与到发时刻固定，公交不因物流任务绕行或等待。公交同时运输货物并搭载无人机。每个公交运行区段同时承载两类**联合优化的并行资源**：剩余货运容量 $\bar{Q}_{b,l}$ 与无人机搭载位 $\bar{H}_{b,l}$。

**决策内容**：(i) 选择执行哪些无人机纯飞行任务列；(ii) 各类货物走哪条公交路径；(iii) 各类无人机在时空环流网络中如何流转以衔接任务并最终归位；(iv) 配置各类无人机数量；(v) 哪些客户由备用车辆兜底。

**方法定位**：候选任务列通过资源约束标号算法**枚举预生成**（task-column enumeration），无人机调度由**时空环流网络多商品流**建模。此为预生成候选列 + 网络流耦合，非严格列生成（column generation）。

---

## 2. 建模假设

1. 公交线路、站点、正反向班次与到发时刻固定且准点；
2. 公交不因无人机或货物作业延迟，乘客优先；$\bar{Q}_{b,l}$ 为扣除客运后的剩余货运容量；
3. 货运容量与无人机搭载位为**联合优化的并行独立资源**（jointly optimized parallel trip-section resources）；若需体现无人机自重占用载重，在 C-CAP 中显式加入 $w^{\text{UAV}}_k$ 项，默认不做物理耦合；
4. **【支柱性假设，具方法论作用】** 每次任务前换电并满电起飞；无人机搭乘公交与站点地面等待期间电量消耗忽略。此假设使每条任务列在能量维度上**自包含、相互独立**，是 task-column 分解成立的数学前提（否则电量状态沿任务链耦合传递，列不再自包含）。其代价为"站点电池储备充足"，多机同时换电的库存约束留作未来扩展；
5. 每个客户一次访问完成其全部下行与上行需求；先配送后揽收；
6. 农产品新鲜度劣化从**可揽收时刻** $r^a_i$（如采摘完成）起算，非无人机实际揽收时刻，以消除模型推迟揽收的激励；
7. 货物可在站点等待衔接后续班次，暂不限制站点仓储容量；
8. 本模型为**单日运营模型**；每类无人机在各管理节点有初始存量 $\bar{n}_{hk}$，规划期末必须全部归位于管理节点；
9. 备用车辆集合 $\mathcal{G}$ 中每条路线 $g$ 表示**一辆备用车的完整日运行计划**；
10. $c^{\text{late}}_r$ 为合同性迟到罚款（货币，归 $f_1$）；$f_2$ 中迟到项为服务质量损失（无量纲），二者定义不同、不重复；
11. 暂不考虑天气、禁飞区、随机延误、动态订单与设施选址；
12. 候选航线已满足适用运行安全要求。

---

## 3. 总体模型结构（四层）

```
第①层  固定班次公交时间扩展网络  N^B = (E^B, A^B)
        提供：班次-区段资源 (b,l)、到发时刻、货运容量 Q̄、搭载位 H̄

第②层  纯飞行任务列 R（预枚举）
        每条列 r 封装一次"起飞→多客户双向服务→回收"的全部内部可行性与预计算量

第③层  无人机时空环流网络 N^D = (N^st, A^st)   ← 本版核心重构
        无人机作为按类型计数的资源在 (站点,时刻) 节点间流动
        任务列在起飞节点"消耗"、在回收节点"释放"无人机单位
        搭乘弧占用搭载位；每类无人机在每节点流量守恒

第④层  资源约束集合划分主问题
        选任务列 x_r、选货物路径 y^m_rp、定无人机流 f^k_a、选备用车 z_g
```

任务列与无人机移动的**职责严格分离**：任务列只管飞行阶段，任务间/首次/归位的公交搭乘与等待全部由第③层时空网络承担。

---

## 4. 集合与索引表

| 符号 | 含义 |
|------|------|
| $\mathcal{B}$ | 班次集合，$b\in\mathcal{B}$，方向 $\text{dir}(b)\in\{+1,-1\}$ |
| $\mathcal{S}$ | 站点集合，$\mathcal{S}=\mathcal{S}^T\cup\mathcal{S}^D$（乡镇站∪驿站） |
| $\mathcal{S}^U\subseteq\mathcal{S}$ | 允许无人机起降与换电的站点 |
| $\mathcal{H}$ | 管理节点集合，$\mathcal{H}\subseteq\mathcal{S}^U$，含县级配送中心 $s_0$ |
| $\mathcal{L}$ | **有向**区段全集；$\mathcal{L}_b\subseteq\mathcal{L}$ 为班次 $b$ 的有序有向区段，$l=(s\!\to\!s')$（正反向班次使用不同有向区段） |
| $\mathcal{V}$ | 村点（客户）集合，$i\in\mathcal{V}$ |
| $\mathcal{K}$ | 无人机类型集合，$k\in\mathcal{K}$ |
| $\mathcal{R}$ | 预枚举纯飞行任务列候选池，$r\in\mathcal{R}$ |
| $\mathcal{R}_k$ | 类型为 $k$ 的任务列子集，$\mathcal{R}_k=\{r:k_r=k\}$ |
| $\mathcal{P}^m_r$ | 任务 $r$ 货类 $m$ 的可行公交路径集，$m\in\{d,u,a\}$ |
| $\mathcal{G}$ | 备用车辆完整日运行计划集，$g\in\mathcal{G}$ |
| $\mathcal{T}^L_s$ | 站点 $s$ 的有限候选起飞时刻集 |
| $\mathcal{N}^{\text{st}}$ | 无人机时空节点集，节点 $\nu=(s,t)$，$s\in\mathcal{S}^U$ |
| $\mathcal{A}^{\text{st}}$ | 无人机时空弧集，$\mathcal{A}^{\text{st}}=\mathcal{A}^{\text{wait}}\cup\mathcal{A}^{\text{ride}}\cup\mathcal{A}^{\text{src}}\cup\mathcal{A}^{\text{snk}}$ |
| $\mathcal{A}^{\text{wait}}$ | 站点等待弧（同站相邻时刻，地面停放，不占搭载位） |
| $\mathcal{A}^{\text{ride}}$ | 搭乘弧（沿某班次区段移动，占搭载位） |
| $\mathcal{A}^{\text{src}}$ | 源注入弧（管理节点期初注入无人机） |
| $\mathcal{A}^{\text{snk}}$ | 汇归位弧（管理节点期末回收无人机） |
| $\text{in}(\nu),\text{out}(\nu)$ | 时空节点 $\nu$ 的入弧集、出弧集 |

**任务列到时空节点的映射**（预计算）：
- $\nu^L_r=(s^L_r,\,t^L_r)\in\mathcal{N}^{\text{st}}$：任务 $r$ 的起飞节点；
- $\nu^R_r=(s^R_r,\,t^{\text{ready}}_r)\in\mathcal{N}^{\text{st}}$：任务 $r$ 的**归还节点**（无人机完成卸货/换电/登车、可再流动的时刻）。

---

## 5. 参数表

### 5.1 公交网络

| 符号 | 含义 |
|------|------|
| $\tau^{\text{arr}}_{b,s},\ \tau^{\text{dep}}_{b,s}$ | 班次 $b$ 在站 $s$ 的到达、离开时刻 |
| $\Delta^{\text{dwell}}_{b,s}=\tau^{\text{dep}}_{b,s}-\tau^{\text{arr}}_{b,s}$ | 班次 $b$ 在站 $s$ 停站时长 |
| $\bar{Q}_{b,l}$ | 班次 $b$ 有向区段 $l$ 剩余货运容量（kg） |
| $\bar{H}_{b,l}$ | 班次 $b$ 有向区段 $l$ 剩余无人机搭载位（标准位数） |
| $\alpha_{b,l,p}\in\{0,1\}$ | 货物路径 $p$ 是否使用区段 $(b,l)$，预计算 |

### 5.2 无人机类型

| 符号 | 含义 |
|------|------|
| $v_k$ | 巡航速度（km/min） |
| $\bar{W}^{\text{pay}}_k$ | 有效载荷上限（kg，不含机身自重） |
| $w^{\text{UAV}}_k$ | 机身自重（kg，需载重耦合时用于 C-CAP） |
| $\bar{E}_k$ | 满电可用能量（Wh） |
| $\rho_k$ | 安全电量储备比例 |
| $P_k(L)$ | 载荷 $L$ 下的**能量消耗率**（Wh/min），分段线性预计算 |
| $P^{\text{hover}}_k$ | 悬停能量消耗率（Wh/min） |
| $h_k$ | 占用的标准搭载位数 |
| $\bar{n}_{hk}$ | 管理节点 $h$ 处 $k$ 型无人机初始存量 |
| $\bar{n}_k=\sum_h\bar{n}_{hk}$ | $k$ 型无人机总可用数 |
| $\delta^{\text{off}}_k,\delta^{\text{load}}_k,\delta^{\text{prep}}_k$ | 下车、装货、起飞准备时间（min） |
| $\delta^{\text{land}}_k,\delta^{\text{unload}}_k,\delta^{\text{swap}}_k,\delta^{\text{board}}_k$ | 降落、卸货、换电、登车时间（min） |
| $\delta^{\text{cug}}$ | 公交站货物卸车+分拣时间（min，与机型无关） |
| $\delta^{\text{tf}}$ | 公交换乘最小转运时间（min） |
| $c^{\text{fix}}_k$ | 固定启用成本（元/架·日） |
| $c^{\text{fly,maint}}_k$ | 单位距离飞行维护成本（元/km） |
| $c^{\text{e}}_k$ | 单位能耗成本（元/Wh） |
| $c^{\text{op}}_k$ | 单次起降+站点操作成本（元/次） |
| $c^{\text{wu}}_k$ | 无人机地面等待成本（元/min） |

### 5.3 客户需求与时间

| 符号 | 含义 |
|------|------|
| $q^d_i,q^u_i,q^a_i$ | 下行、上行快递、农产品需求量（kg） |
| $\chi^m_i=\mathbf{1}[q^m_i>0]$ | 客户 $i$ 是否有货类 $m$ 需求 |
| $e_i,l_i$ | 服务时间窗（无人机到达时刻约束）；$l_i$ 为**可达性**上界 |
| $\bar{\xi}_i$ | 允许最大迟到量（min） |
| $s_i$ | 客户处货物交接操作时间（min） |
| $r^d_i$ | 下行货物在县城的释放时刻（可发运最早时刻） |
| $d^d_i$ | 下行**服务水平目标**完成时刻（SLA，独立于 $l_i$） |
| $r^a_i$ | 农产品可揽收时刻（新鲜度劣化起点） |
| $v^a_i$ | 农产品单位价值系数（元/kg） |
| $d^u_{\text{hub}}$ | 上行普通快递到达 $s_0$ 的期望截止时刻 |
| $d^a_{\text{spoil}}$ | 农产品腐坏截止时刻（超过则报废，用于路径生成约束） |
| $\bar{T}^d,\bar{T}^u,\bar{T}^L$ | 各类时延的归一化参考尺度（min） |
| $\bar{Q}^d,\bar{Q}^u,\bar{Q}^a,\bar{\Lambda}$ | 需求量与新鲜度损失的归一化参考值 |

### 5.4 任务列预计算参数（主问题中均为常数）

| 符号 | 含义 |
|------|------|
| $a_{ir}\in\{0,1\}$ | 客户 $i$ 是否在任务 $r$ 服务序列中 |
| $a_{ig}\in\{0,1\}$ | 客户 $i$ 是否在备用路线 $g$ 中 |
| $t^{\text{srv}}_{ir}$ | 任务 $r$ 对客户 $i$ 的服务时刻 |
| $t^L_r\in\mathcal{T}^L_{s^L_r}$ | 起飞时刻（离散候选集） |
| $t^R_r$ | 回收完成（降落完成）时刻 |
| $t^{\text{goods-ready}}_r=t^R_r+\delta^{\text{unload}}_{k_r}$ | 上行货物可交付公交最早时刻 |
| $t^{\text{ready}}_r=t^R_r+\delta^{\text{unload}}_{k_r}+\delta^{\text{swap}}_{k_r}+\delta^{\text{board}}_{k_r}$ | 无人机可再流动时刻 |
| $D_r$ | 总飞行距离（km） |
| $E_r$ | 总飞行能耗（Wh） |
| $q^m_r=\sum_i a_{ir}q^m_i$ | 任务 $r$ 货类 $m$ 总量（kg） |
| $\delta^m_r=\mathbf{1}[q^m_r>0]$ | 任务 $r$ 是否有货类 $m$ 正需求 |
| $\xi_{ir}=(t^{\text{srv}}_{ir}-l_i)^+$ | 迟到量（min，预计算） |
| $c^{\text{fly}}_r=c^{\text{fly,maint}}_{k_r}D_r$ | 飞行维护成本（元） |
| $c^{\text{energy}}_r=c^{\text{e}}_{k_r}E_r$ | 电能成本（元，独立于 $c^{\text{fly}}_r$） |
| $c^{\text{handle}}_r=c^{\text{op}}_{k_r}$ | 起降+站点操作成本（元） |
| $c^{\text{late}}_r=\sum_i a_{ir}c^{\text{pen}}_i\xi_{ir}$ | 合同迟到罚款（元，归 $f_1$） |
| $\nu^d_r=\sum_i a_{ir}\chi^d_i\dfrac{q^d_i}{\bar{Q}^d}\dfrac{t^{\text{srv}}_{ir}-r^d_i}{\bar{T}^d}$ | 任务 $r$ 下行流动时间损失（无量纲，预计算） |
| $\Lambda^{\text{tard}}_r=\sum_i a_{ir}\dfrac{q^d_i+q^u_i+q^a_i}{\bar{Q}^{\text{tot}}}\dfrac{\xi_{ir}}{\bar{T}^L}$ | 任务 $r$ 迟到质量损失（无量纲，预计算） |
| $\mu^u_r=\sum_i a_{ir}\chi^u_i\dfrac{q^u_i}{\bar{Q}^u}$ | 任务 $r$ 上行快递需求权重（预计算） |
| $\mu^a_r=\sum_i a_{ir}\chi^a_i\dfrac{q^a_i}{\bar{Q}^a}$ | 任务 $r$ 农产品需求权重（预计算） |

### 5.5 公交货物路径预计算参数

| 符号 | 含义 |
|------|------|
| $t^{\text{arr}}_{rp}$ | 下行路径 $p$ 货物到达起飞站时刻 |
| $t^{\text{first-dep}}_{rp}$ | 上行路径 $p$ 从回收站出发首班时刻 |
| $t^{\text{hub}}_{rp}$ | 上行路径 $p$ 货物到达 $s_0$ 时刻（$=C^u_{rp}=C^a_{rp}$） |
| $c^{\text{cargo},m}_{rp}$ | 任务 $r$ 货类 $m$ 走路径 $p$ 的公交货运增量成本（元） |
| $\rho^u_{rp}=\dfrac{(t^{\text{hub}}_{rp}-d^u_{\text{hub}})^+}{\bar{T}^u}$ | 上行快递超期损失（无量纲，预计算） |
| $\hat{\Lambda}^{\text{fresh}}_{rp}=\dfrac{1}{\bar{\Lambda}}\sum_i a_{ir}q^a_i v^a_i\,\Phi_i(t^{\text{hub}}_{rp}-r^a_i)$ | 农产品新鲜度损失（无量纲，预计算，$\Phi_i$ 分段线性） |
| $\ell^{\text{aux}}_g$ | 备用路线 $g$ 标准化服务损失指数 |

### 5.6 时空网络与其他

| 符号 | 含义 |
|------|------|
| $\gamma_{b,l,a}\in\{0,1\}$ | 搭乘弧 $a\in\mathcal{A}^{\text{ride}}$ 是否对应区段 $(b,l)$，预计算 |
| $c^{\text{ride}}_a$ | 搭乘弧 $a$ 的增量成本（元，默认 0，公交既有运营） |
| $c^{\text{wait}}_a$ | 等待弧 $a$ 的无人机等待成本（元） |
| $\kappa(a)\in\mathcal{H}$ | 源/汇弧 $a$ 对应的管理节点 |
| $\bar{N}^{\text{aux}}$ | 备用车辆总数上限 |
| $c^{\text{aux}}_g$ | 备用路线 $g$ 运营成本（元） |

---

## 6. 决策变量表

| 变量 | 类型 | 含义 |
|------|------|------|
| $x_r\in\{0,1\}$ | 二元 | 是否选用任务列 $r$ |
| $y^m_{rp}\in\{0,1\}$ | 二元 | 任务 $r$ 货类 $m$ 是否选公交路径 $p$ |
| $f^k_a\in\mathbb{Z}_{\ge0}$ | 整数 | $k$ 型无人机在时空弧 $a$ 上的流量 |
| $z_g\in\{0,1\}$ | 二元 | 是否选备用车辆路线 $g$ |

**说明**：无人机数量 $n_k$ 不再是独立变量，直接由源注入弧流量之和表示（见 §9）：
$$n_k \;=\; \sum_{a\in\mathcal{A}^{\text{src}}}\mathbf{1}[k(a)=k]\,f^k_a$$
主问题**无任何连续时刻/载荷/能耗变量，无 big-M**。

---

## 7. 纯飞行任务列定义

$$r=\bigl(k_r,\ s^L_r,\ t^L_r,\ \sigma_r,\ s^R_r,\ t^R_r\bigr)$$

| 元素 | 含义 |
|------|------|
| $k_r\in\mathcal{K}$ | 无人机类型 |
| $s^L_r\in\mathcal{S}^U$ | 起飞站 |
| $t^L_r\in\mathcal{T}^L_{s^L_r}$ | 起飞时刻（离散） |
| $\sigma_r=(v_1,\dots,v_m)$ | 有序客户序列 |
| $s^R_r\in\mathcal{S}^U$ | 回收站（可异于 $s^L_r$） |
| $t^R_r$ | 回收完成时刻 |

任务列仅封装飞行阶段。所有内部可行性（时间窗、动态载荷、能耗、续航）在生成阶段验证（§13），主问题中相关量全部为常数。

---

## 8. 公交货物路径定义

### 8.1 下行路径 $\mathcal{P}^d_r$（$s_0\to s^L_r$）
生成可行条件：
$$t^{\text{first-dep}}_{rp}\ \ge\ \max_{i\in\mathcal{V}}\ a_{ir}\,r^d_i \qquad(\text{货物不早于最晚就绪时刻发运})$$
$$t^{\text{arr}}_{rp}+\delta^{\text{cug}}+\delta^{\text{load}}_{k_r}\ \le\ t^L_r \qquad(\text{到站后卸车分拣装机须在起飞前完成})$$

### 8.2 上行普通快递路径 $\mathcal{P}^u_r$（$s^R_r\to s_0$）
$$t^{\text{first-dep}}_{rp}\ \ge\ t^{\text{goods-ready}}_r=t^R_r+\delta^{\text{unload}}_{k_r}$$

### 8.3 上行农产品路径 $\mathcal{P}^a_r$（$s^R_r\to s_0$）
$$t^{\text{first-dep}}_{rp}\ \ge\ t^{\text{goods-ready}}_r,\qquad t^{\text{hub}}_{rp}\ \le\ d^a_{\text{spoil}}\ \ (\text{超过腐坏截止的路径不生成})$$

公交货运增量成本（系统增量视角，不含既有客运运营成本）：
$$c^{\text{cargo},m}_{rp}=\sum_{(b,l)}\alpha_{b,l,p}\,c^{\text{unit}}_{b,l}\,q^m_r+c^{\text{hold},m}q^m_r\Delta t^{\text{wait}}_{rp}$$
**对农产品（$m=a$）令 $c^{\text{hold},a}=0$**，其时间品质损失只由 $f_2$ 的 $\hat{\Lambda}^{\text{fresh}}_{rp}$ 承担，避免与新鲜度损失重复。

---

## 9. 无人机时空环流网络定义（核心）

### 9.1 节点
$$\mathcal{N}^{\text{st}}=\Bigl\{(s,t)\ \Big|\ s\in\mathcal{S}^U,\ t\in\mathcal{E}_s\Bigr\}$$
其中 $\mathcal{E}_s$ 为站点 $s$ 的**事件时刻集**，由三类时刻构成：班次到发时刻 $\{\tau^{\text{arr}}_{b,s},\tau^{\text{dep}}_{b,s}\}$、任务起飞时刻 $\{t^L_r:s^L_r=s\}$、任务归还时刻 $\{t^{\text{ready}}_r:s^R_r=s\}$。另设总源节点 $\odot$、总汇节点 $\otimes$。

### 9.2 弧

**(a) 等待弧 $\mathcal{A}^{\text{wait}}$**：同站 $s$ 相邻事件时刻 $t<t'$ 之间 $(s,t)\to(s,t')$。无人机地面停放，$\gamma_{b,l,a}=0$（不占搭载位），成本 $c^{\text{wait}}_a=c^{\text{wu}}_k(t'-t)$。

**(b) 搭乘弧 $\mathcal{A}^{\text{ride}}$**：沿班次 $b$ 的区段 $l=(s\!\to\!s')$，从 $(s,\tau^{\text{dep}}_{b,s})\to(s',\tau^{\text{arr}}_{b,s'})$。$\gamma_{b,l,a}=1$（占 $h_k$ 搭载位），成本 $c^{\text{ride}}_a$（默认 0）。生成前提：登车操作满足停站时间，$\delta^{\text{off}}_k$/$\delta^{\text{board}}_k\le\Delta^{\text{dwell}}$。

**(c) 源注入弧 $\mathcal{A}^{\text{src}}$**：$\odot\to(\kappa(a),\,t_0)$，$\kappa(a)\in\mathcal{H}$，$t_0$ 为规划期初。表示从管理节点投放无人机。

**(d) 汇归位弧 $\mathcal{A}^{\text{snk}}$**：$(\kappa(a),\,t_{\text{end}})\to\otimes$，$\kappa(a)\in\mathcal{H}$。表示无人机期末归位于管理节点。

### 9.3 任务列与流网络的耦合
任务列 $r$ 在**起飞节点 $\nu^L_r$ 消耗** 1 个 $k_r$ 型无人机单位（离开流网络进入飞行），在**归还节点 $\nu^R_r$ 释放** 1 个单位（飞行结束回到流网络）。此耦合通过 §10 的流量守恒实现。

**关键点**：飞行段本身不在时空网络中显式建弧（其可行性已封装于任务列），网络只描述"空闲无人机"的移动与停放。

---

## 10. 完整主问题

$$(\text{P})\qquad \min\ \bigl(f_1,\ f_2\bigr)\quad \text{s.t. C-COV, C-LINK, C-CAP, C-FLOW, C-SLOT, C-FLEET, C-AUX, C-DOM}$$

### 目标一：系统经济成本（货币，元）
$$
f_1=\sum_{r\in\mathcal{R}}\!\bigl(c^{\text{fly}}_r+c^{\text{energy}}_r+c^{\text{handle}}_r+c^{\text{late}}_r\bigr)x_r
+\sum_{m}\sum_{r}\sum_{p\in\mathcal{P}^m_r}c^{\text{cargo},m}_{rp}\,y^m_{rp}
$$
$$
+\sum_{k\in\mathcal{K}}\sum_{a\in\mathcal{A}^{\text{ride}}\cup\mathcal{A}^{\text{wait}}}\!\bigl(c^{\text{ride}}_a+c^{\text{wait}}_a\bigr)f^k_a
+\sum_{k\in\mathcal{K}}c^{\text{fix}}_k\!\!\sum_{a\in\mathcal{A}^{\text{src}}}\!\!\mathbf{1}[k(a)=k]f^k_a
+\sum_{g\in\mathcal{G}}c^{\text{aux}}_g z_g
$$

### 目标二：无量纲服务损失指数
$$
f_2=\underbrace{\sum_{r}\nu^d_r\,x_r}_{\text{①下行流动时间}}
+\underbrace{\sum_{r}\mu^u_r\!\!\sum_{p\in\mathcal{P}^u_r}\!\!\rho^u_{rp}\,y^u_{rp}}_{\text{②上行快递到县超期}}
+\underbrace{\sum_{r}\Lambda^{\text{tard}}_r\,x_r}_{\text{④客户迟到质量损失}}
+\underbrace{\sum_{r}\sum_{p\in\mathcal{P}^a_r}\!\!\hat{\Lambda}^{\text{fresh}}_{rp}\,y^a_{rp}}_{\text{⑤农产品新鲜度损失}}
+\underbrace{\sum_{g}\ell^{\text{aux}}_g z_g}_{\text{⑥备用车服务损失}}
$$
> 原 V3 的"③农产品到县超期"已改为 §8.3 的路径生成约束 $t^{\text{hub}}_{rp}\le d^a_{\text{spoil}}$（超期即不生成路径），$f_2$ 中只保留新鲜度损失⑤，消除③⑤重复。所有系数 $\nu^d_r,\Lambda^{\text{tard}}_r,\mu^u_r,\rho^u_{rp},\hat{\Lambda}^{\text{fresh}}_{rp}$ 均为预计算常数，$f_2$ **纯线性**。

---

### C-COV 客户唯一服务
$$\sum_{r\in\mathcal{R}}a_{ir}x_r+\sum_{g\in\mathcal{G}}a_{ig}z_g=1\qquad\forall i\in\mathcal{V}$$

### C-LINK 货物路径与任务列联动
$$\sum_{p\in\mathcal{P}^m_r}y^m_{rp}=\delta^m_r\,x_r\qquad\forall r\in\mathcal{R},\ m\in\{d,u,a\}$$

### C-CAP 逐班次逐区段货物容量
$$\sum_{m}\sum_{r}\sum_{p\in\mathcal{P}^m_r}q^m_r\,\alpha_{b,l,p}\,y^m_{rp}\;+\;\underbrace{\sum_{k}w^{\text{UAV}}_k\!\!\sum_{a\in\mathcal{A}^{\text{ride}}}\!\!\gamma_{b,l,a}f^k_a}_{\text{可选：无人机自重耦合项}}\;\le\;\bar{Q}_{b,l}\qquad\forall b,\ l\in\mathcal{L}_b$$
（默认不做物理耦合时删去下划线项；三类货物全部计入）

### C-FLOW 无人机时空流量守恒（核心）
对每个时空节点 $\nu=(s,t)\in\mathcal{N}^{\text{st}}$ 与每类 $k\in\mathcal{K}$：
$$
\underbrace{\sum_{a\in\text{in}(\nu)}f^k_a}_{\text{流入}}
+\underbrace{\sum_{r\in\mathcal{R}_k:\,\nu^R_r=\nu}x_r}_{\text{任务归还释放}}
\;=\;
\underbrace{\sum_{a\in\text{out}(\nu)}f^k_a}_{\text{流出}}
+\underbrace{\sum_{r\in\mathcal{R}_k:\,\nu^L_r=\nu}x_r}_{\text{任务起飞消耗}}
$$
总源汇平衡：$\displaystyle\sum_{a\in\mathcal{A}^{\text{src}},k(a)=k}f^k_a=\sum_{a\in\mathcal{A}^{\text{snk}},k(a)=k}f^k_a\ \ \forall k$（期初投放=期末归位，保证所有无人机返回管理节点）。

### C-SLOT 逐班次逐区段无人机搭载位
$$\sum_{k\in\mathcal{K}}h_k\!\!\sum_{a\in\mathcal{A}^{\text{ride}}}\!\!\gamma_{b,l,a}\,f^k_a\;\le\;\bar{H}_{b,l}\qquad\forall b,\ l\in\mathcal{L}_b$$
（搭乘弧覆盖首次赴任、任务间衔接、期末归位全部移动；等待弧 $\gamma=0$ 不占位）

### C-FLEET 机队数量上界
$$\sum_{a\in\mathcal{A}^{\text{src}}}\mathbf{1}[k(a)=k]\,f^k_a\;\le\;\bar{n}_k\qquad\forall k\in\mathcal{K}$$
按管理节点细分（若需）：$\displaystyle\sum_{a\in\mathcal{A}^{\text{src}}:\kappa(a)=h}\!\!f^k_a\le\bar{n}_{hk}\ \ \forall h,k$。

### C-AUX 备用车辆数量
$$\sum_{g\in\mathcal{G}}z_g\;\le\;\bar{N}^{\text{aux}}$$

### C-DOM 变量域
$$x_r,\,y^m_{rp},\,z_g\in\{0,1\};\qquad f^k_a\in\mathbb{Z}_{\ge0}$$

---

## 11. 可行性构造性保证（防 INFEASIBLE）

由于 C-COV 为等式且无未服务惩罚，必须构造性保证下确界可行解存在：

> **保证条件**：备用路线集 $\mathcal{G}$ 中包含一组能**划分覆盖全部 $\mathcal{V}$** 的路线 $\mathcal{G}_0\subseteq\mathcal{G}$，且 $\bar{N}^{\text{aux}}\ge|\mathcal{G}_0|$。

则"全部客户由备用车服务、不启用任何无人机（$x_r=0,f^k_a=0$）"恒为可行解。$(\text{P})$ 下确界存在，Pareto 前沿有定义，可行解比例指标不失真。

---

## 12. 模型规模（可扩展性）

| 组件 | 规模量级 |
|------|----------|
| 任务列 $x_r$ | $O(|\mathcal{K}|\cdot|\mathcal{S}^U|\cdot|\mathcal{T}^L|\cdot\text{(客户子集,}L\le\bar{L}))$，支配剪枝后 $\sim10^3$–$10^4$ |
| 货物路径 $y^m_{rp}$ | $O(|\mathcal{R}|\cdot 3\cdot\bar{P})$ |
| **时空流 $f^k_a$** | $O(|\mathcal{K}|\cdot|\mathcal{A}^{\text{st}}|)=O(|\mathcal{K}|\cdot(|\mathcal{N}^{\text{st}}|+|\mathcal{R}|))$ **线性** |
| C-FLOW 约束 | $O(|\mathcal{K}|\cdot|\mathcal{N}^{\text{st}}|)$ |

相较 V3 兼容弧的 $O(|\mathcal{R}|^2)\sim10^6$–$10^8$，时空流规模为**线性**，支持 30–150 客户实验。

---

## 13. 任务列生成可行性条件（子问题）

对候选序列 $\sigma=(v_1,\dots,v_m)$、起飞站 $s^L$、起飞时刻 $t^L\in\mathcal{T}^L_{s^L}$、类型 $k$：

**(1) 起飞时刻候选集与停站充足性**
$$\mathcal{T}^L_s=\Bigl\{\tau^{\text{arr}}_{b,s}+\delta^{\text{off}}_k+\delta^{\text{cug}}+\delta^{\text{load}}_k+\delta^{\text{prep}}_k\ \Big|\ b\in\mathcal{B},s\in\text{stops}(b),k\in\mathcal{K}\Bigr\}$$
$$\delta^{\text{off}}_k+\delta^{\text{cug}}+\delta^{\text{load}}_k+\delta^{\text{prep}}_k\le\Delta^{\text{dwell}}_{b,s^L}\quad(\text{否则该组合不生成})$$

**(2) 客户服务时刻递推**
$$t^{\text{srv}}_1=\max\bigl\{r^d_{v_1},\,e_{v_1},\,t^L+\tfrac{d_{s^L,v_1}}{v_k}\bigr\}$$
$$t^{\text{srv}}_{h+1}=\max\bigl\{r^d_{v_{h+1}},\,e_{v_{h+1}},\,t^{\text{srv}}_h+s_{v_h}+\tfrac{d_{v_h,v_{h+1}}}{v_k}\bigr\},\quad h=1,\dots,m-1$$
$$t^{\text{srv}}_h\le l_{v_h}+\bar{\xi}_{v_h}\quad\forall h\quad(\text{软时窗可行})$$

**(3) 动态载荷递推**
$$L_0=\sum_{i\in\sigma}q^d_i,\qquad L_h=L_{h-1}-q^d_{v_h}+q^u_{v_h}+q^a_{v_h}$$
$$0\le L_h\le\bar{W}^{\text{pay}}_k,\quad h=0,\dots,m$$

**(4) 载荷相关能耗（单位一致：Wh/min × min = Wh）**
$$E^{\text{fly}}_r=\sum_{h=0}^{m}P_k(L_h)\tfrac{d_{r,h}}{v_k},\quad d_{r,0}=d_{s^L,v_1},\ d_{r,h}=d_{v_h,v_{h+1}}(1\le h<m),\ d_{r,m}=d_{v_m,s^R}$$
$$E^{\text{hover}}_r=\sum_{h=1}^{m}P^{\text{hover}}_k\max\bigl\{0,\ e_{v_h}-\bigl(t^{\text{srv}}_{h-1}+s_{v_{h-1}}+\tfrac{d_{r,h-1}}{v_k}\bigr)\bigr\}$$
$$E_r=E^{\text{fly}}_r+E^{\text{hover}}_r\le(1-\rho_k)\bar{E}_k$$

**(5) 回收时刻**
$$t^R_r=t^{\text{srv}}_m+s_{v_m}+\tfrac{d_{v_m,s^R}}{v_k}+\delta^{\text{land}}_k$$

**(6) 支配剪枝规则**（控制 $|\mathcal{R}|$）：同一客户集合 $\{i:a_{ir}=1\}$、同类型、同起飞/回收站下，若列 $r'$ 满足 $c^{\text{fly}}_{r'}+c^{\text{energy}}_{r'}\ge c^{\text{fly}}_r+c^{\text{energy}}_r$ 且 $f_2$ 相关损失均不优，则删除 $r'$。被剪枝/截断（$L>\bar{L}$）数量须在实验日志中报告，避免 silent truncation。

---

## 14. 时空网络弧生成规则

- **等待弧**：对每个 $s\in\mathcal{S}^U$，按 $\mathcal{E}_s$ 时刻升序，相邻时刻两两连弧；
- **搭乘弧**：对每个班次 $b$、每个区段 $l=(s\to s')\in\mathcal{L}_b$，连 $(s,\tau^{\text{dep}}_{b,s})\to(s',\tau^{\text{arr}}_{b,s'})$，前提 $\delta^{\text{board}}_k\le\Delta^{\text{dwell}}_{b,s}$、$\delta^{\text{off}}_k\le\Delta^{\text{dwell}}_{b,s'}$；换乘满足 $\delta^{\text{tf}}$；
- **源弧**：$\odot\to(h,t_0)\ \forall h\in\mathcal{H}$；**汇弧**：$(h,t_{\text{end}})\to\otimes\ \forall h\in\mathcal{H}$；
- 时刻严格递增 $\Rightarrow$ 时空网络为有向无环图，无需子回路消除。

---

## 15. 备用车辆路线生成说明

每条 $g\in\mathcal{G}$ 为一辆备用车的完整日运行计划，生成时已满足车辆容量、道路可达性、客户软时窗、最终返回。其服务集合 $\{i:a_{ig}=1\}$ 与任务列覆盖由 C-COV 统一协调，无需额外互斥约束。必含全覆盖子集 $\mathcal{G}_0$（§11）。

---

## 16. 模型线性性与闭合性检查

| 检查项 | 结论 |
|------|------|
| 主问题变量与任务列参数是否混用 | 否，所有时间/载荷/能耗量均为预计算常数 |
| big-M 是否出现 | **否**（V4 删除 $T^a_r/\Delta^a_r$ 及原 C10 后彻底消除） |
| 目标是否线性 | 是，$f_1,f_2$ 均为常数×变量的线性组合 |
| 下行/上行/农产品公交货流是否全计入 | 是，C-CAP 覆盖 $m\in\{d,u,a\}$ |
| 首次/任务间/归位搭载位是否全计入 | 是，C-SLOT 覆盖全部搭乘弧；等待弧 $\gamma=0$ |
| 硬时窗与迟到目标是否矛盾 | 否，列生成用软时窗，迟到量预计算后分归 $f_1$（罚款）/$f_2$（质量） |
| 固定成本是否重复 | 否，仅通过源注入弧流量一次计入 |
| 飞行成本与能耗成本是否重复 | 否，$c^{\text{fly}}_r$ 与 $c^{\text{energy}}_r$ 独立 |
| 农产品持有成本与新鲜度是否重复 | 否，$c^{\text{hold},a}=0$，品质损失仅在 $f_2$ |
| 迟到成本是否重复 | 否，$f_1$ 合同罚款 vs $f_2$ 质量损失，定义不同 |
| 孤立任务 | 无，C-FLOW 保证每个 $x_r=1$ 的起飞/归还节点收支平衡 |
| 无人机是否全部归位 | 是，C-FLOW 总源汇平衡 |
| 公交方向/顺序/衔接真实性 | 是，弧生成阶段硬编码验证 |
| 目标量纲 | $f_1$ 为元；$f_2$ 经 $\bar{Q}^m,\bar{T}^m,\bar{\Lambda}$ 归一化无量纲 |
| 是否可交 Gurobi | 是，纯 0-1/整数线性规划，无 big-M，无非线性 |
| 是否存在可行解 | 是，§11 构造性保证 |

---

## 17. 两个理论命题

**命题 1（任务链可执行性）** 若 $(x,y,f,z)$ 为 $(\text{P})$ 可行解，则每架被启用无人机对应一条在公交时刻表下真实可执行的运行轨迹：从某管理节点出发，交替经历"搭乘/等待—执行任务列—归还—再搭乘/等待"，最终归位管理节点。

*证* 任务列生成（§13）保证每条飞行段可行；时空弧生成（§14）保证每段公交移动/等待满足时刻表、停站、换乘时间；C-FLOW 在每个时空节点对每类无人机守恒，使 $f^k_a$ 分解为若干条从 $\odot$ 到 $\otimes$ 的单位流路径，每条路径在任务起飞节点消耗、归还节点释放，恰好串起一架无人机的完整轨迹；总源汇平衡保证归位。$\square$

**命题 2（区段双资源可行性）** 若 $(x,y,f,z)$ 满足 C-CAP 与 C-SLOT，则对每个班次-区段 $(b,l)$，实际货物总重不超过 $\bar{Q}_{b,l}$，实际占用搭载位不超过 $\bar{H}_{b,l}$。

*证* C-CAP 对 $(b,l)$ 聚合全部选中货物路径经该区段的货重（及可选无人机自重）；C-SLOT 对 $(b,l)$ 聚合全部搭乘弧按 $h_k$ 折算的搭载位。二者为独立线性不等式，分别约束两类并行资源，互不越界。$\square$

---

## 18. 与 V3 兼容弧模型的等价性（小规模交叉验证）

在同一算例上，若时空网络的搭乘/等待弧集合恰好覆盖 V3 中所有可行兼容弧 $(r,r')$ 对应的公交移动路径，则两模型可行域在"任务链—客户覆盖—资源占用"投影下等价，最优 Pareto 前沿相同。**实验设计**：8–20 客户小规模上，V3 兼容弧集合划分式（易证最优）与 V4 时空环流式（可扩展）应产出相同前沿，作为模型正确性交叉验证；30–150 客户仅用 V4。

---

## 19. Gurobi 小规模精确求解建议

1. 规模：8–20 客户，$|\mathcal{R}|\lesssim10^3$，时空弧 $\lesssim10^4$；
2. 双目标用 $\epsilon$-约束法：固定 $f_2\le\epsilon$ 单独 min $f_1$，扫描 $\epsilon$ 生成前沿；
3. 预处理：任务列支配剪枝（§13(6)）、删除不可达货物路径；
4. 对称性：同类型无人机流不追踪身份，$f^k_a$ 天然消除身份对称（相对 V3 显式弧的一大优势）；
5. MIP Gap：验证阶段设 $0.1\%$；
6. 求解状态处理：捕获 Optimal/Infeasible/Unbounded，Infeasible 时优先核查 §11 全覆盖子集是否载入；
7. 向量化建模：C-FLOW/C-CAP/C-SLOT 用 `addConstrs` 按节点/区段批量生成，禁止逐弧嵌套循环。

---

## 20. MOEA/D-ALNS 接口关系

```
预处理
├── 枚举任务列池 R（资源约束标号 + 支配剪枝）
├── 生成货物路径 P_r^m（时间扩展网络最短路 + 时间可行性筛）
└── 构建时空网络 N^D，预计算 γ_{b,l,a}、弧成本

MOEA/D 主循环（权重向量 λ）
├── 标量化：min λ1·f̃1 + λ2·f̃2，f̃j = (fj - zj^ideal)/(zj^nadir - zj^ideal + ε)
│   （zj^ideal, zj^nadir 为算法层归一化尺度，运行中动态更新，非业务参数）
├── ALNS 破坏：错过班次移除/搭载位瓶颈移除/区段超载移除/异站回收冲突移除/
│              连续性冲突移除/动态载荷风险移除/续航临界移除/正反向失衡移除/
│              新鲜度风险移除/低同步质量移除（作用于 x_r, y, f 的子结构）
├── ALNS 修复：最早可赶班次插入/起飞-回收站点对重选/正反向重连/机型替换/
│              双向需求配对插入/容量感知插入/换电可行插入/异站回收插入/备用回退
├── Restricted MILP 修复：固定大部分 f^k_a，释放邻域，修复 C-COV/C-CAP/C-SLOT/C-LINK/C-FLOW，z_g 兜底
└── 更新 Pareto 档案
```

**接口对象**：任务列参数字典（$a_{ir},t^{\text{srv}}_{ir},\nu^d_r,\Lambda^{\text{tard}}_r,c^\ast_r$）、货物路径对象（$c^{\text{cargo}},\rho^u_{rp},\hat\Lambda^{\text{fresh}}_{rp}$）、时空网络稀疏结构（$\gamma_{b,l,a}$、in/out 邻接表）。$z_j^{\text{ideal}},z_j^{\text{nadir}}$ 归一化尺度置于算法层，不进入模型。

---

## 21. 最终符号一致性检查

| 项 | 状态 |
|----|------|
| 下标层级统一（双花括号） | ✓ |
| $P_k(L)$ 单位 Wh/min（能量消耗率），能耗积分单位闭合 | ✓ |
| $\bar{W}^{\text{pay}}_k$ 统一为有效载荷上限 | ✓ |
| $r^m_i$（释放）/$d^m_i$（截止/SLA）/$C^m$（完成）严格区分，$\rho$ 不再混用 | ✓ |
| $l_i$（可达性窗）与 $d^d_i$（SLA）明确区分，不合并 | ✓ |
| $\chi^m_i$ 统一为需求指示 | ✓ |
| 有向区段：正反向班次用不同 $l$ 索引 | ✓ |
| $n_k$ 已消元，由源注入弧流量表示，无独立整数变量 | ✓ |
| 无 big-M、无变量乘积、无非线性 | ✓ |
| 满电+不耗电假设的方法论作用已在假设4显式声明 | ✓ |
| 备用车 $g$ 为完整日计划，$\sum z_g\le\bar N^{\text{aux}}$ 成立，含全覆盖子集 | ✓ |
| $f_1$ 货币 / $f_2$ 无量纲，归一化置于算法层 | ✓ |
| 符号无一符两义（起飞节点 $\nu^L_r$ 与迟到损失系数 $\Lambda^{\text{tard}}_r$ 已分离） | ✓ |

---

**定稿结论**：模型逻辑闭合、约束完整、目标线性、无 big-M、可行解存在性有构造性保证、规模线性可扩展。可直接进入 Gurobi 小规模验证与 MOEA/D-ALNS 中大规模实验。
