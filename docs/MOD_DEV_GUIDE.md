# MEGUMI Mod / 模板开发指南（零源码依赖）

> 目标：**只读本文**即可从零写出一个合法、可玩、能通过「世界体检（开启契约检查）」的 Mod。
> 不需要阅读 `megumi/kernel/*.py`，不需要理解论文，不需要装除 Studio 之外的任何东西。
> 术语速记：`∅` = 未察觉行动；`⊥` = 已知有接触但内容缺失；`b_it` = 第 i 人第 t 期资源余额向量；`U_i` = 客观多维结果；`s_i` = 决策标量偏好。

## 0. 三句话心智模型

1. **声明搭骨架**：`scenario.yaml` 定世界，`ui.yaml` 定界面文案，`manifest.json` 定引擎能力。
2. **钩子补机制**：只有声明式配置表达不了时才写 `hooks.py`，每个钩子都是「输入 → 输出 → 不变量」的纯函数。
3. **体检兜底**：`guards.py` 会把超预算、互斥冲突、非法分布、偷看未来、信息集不一致等错误定位到 `模块.函数@槽位:t[N]`。

引擎每期严格走 5 阶段栅栏：**期初触发 → 同步收集与守卫 → 联合结算 → 动态可见度/三层信道 → 不可变提交**。任何 Mod 逻辑都挂在其中一个阶段的泛函槽位上，不会绕过顺序。

---

## 1. 3 分钟 Hello Mod（最小可运行示例）

### 1.1 目录树

```text
<用户 Mod 目录>/hello_mod/
├── scenario.yaml    # 世界声明（必填）
├── ui.yaml          # 界面与调参声明（必填）
├── manifest.json    # 引擎能力声明（可选，但推荐）
├── hooks.py         # 可选：自定义泛函钩子（本例不需要）
└── README.md        # 可选：玩法说明
```

内置只读模板在 `megumi_studio/templates/<world_id>/`；**本地可写 Mod** 在用户数据目录的 `worlds/<world_id>/`。打开 Studio → Mod 库 →「打开目录」即可看到确切路径，或访问 `GET /api/worlds/info` 读取 `path`。

### 1.2 三个文件全文

<!-- HELLO_MOD_FILE: scenario.yaml -->
```yaml
rounds: 3
actors:
  alice: {budget: 3, send: 0.6}
  bob: {budget: 3, send: 0.5}
edges:
  - {source: alice, target: bob, detection: 0.9}
focus: [alice, bob]
noise: [0.9, 0.9, 0.9]
controls: {visibility: 0.8, verification: 0.2, audit: 0.1}
check_cost: 2
send_cost: 1
```

<!-- HELLO_MOD_FILE: ui.yaml -->
```yaml
title: 你好，Mod
intro: 两个人、三个回合的最小可运行示例。
roles: {alice: 爱丽丝, bob: 鲍勃}
actions: {send: 递话, check: 核实后递话, idle: 按兵不动}
metrics: {score: 得分, reserve: 余量, violation: 违规, alert: 警觉}
sliders: {visibility: 披露范围, verification: 复查倾向, audit: 抽查概率}
values: [含糊, 如实]
```

<!-- HELLO_MOD_FILE: manifest.json -->
```json
{
  "format": "megumi-mod",
  "version": 1,
  "name": "hello_mod",
  "title": "你好，Mod",
  "summary": "最小可运行示例",
  "actors": ["alice", "bob"],
  "engine": {
    "initial_budget": [3, 3],
    "events": {"simultaneous": true, "default_scope": "private"}
  }
}
```

> 这三块代码会被 `tests/test_mod_dev_guide.py` 直接解析、落到临时目录、经 `adapter.py` 加载并跑通 `contract_check=True` 与 3 步仿真；本文与实现漂移时测试会失败。

### 1.3 五步跑起来

1. 把三个文件放进 `worlds/hello_mod/`（或在 Mod 库点「克隆模板」生成目录后替换文件）。
2. 点 Mod 库「**热重载 Mod 列表**」（`POST /api/worlds/reload`），新世界出现在下拉列表。
3. 选中它，到「**世界体检**」勾选契约检查（`POST /api/lint` 带 `contract_check: true`），期望 `status: ok` 且 `contract.violations: []`。
4. 进「**体验 (Play)**」走完 3 回合并复盘；「**调参 (Tune)**」里拉三个滑块观察差异。
5. 之后改动任一文件，重复第 2–4 步即可；`.megumi` 包可用「导出 / 导入」分发。

**注意**：`roles`、`actions`、`metrics` 的键必须和 `scenario.yaml` 里的角色名、动作 id、`METRICS` 对齐；`sliders` 至少 3 项且必须是 `controls` 里存在的键。

---

## 2. 声明式配置字段字典（查表即填）

### 2.1 `scenario.yaml` 顶层

| 键 | 类型 | 必填 | 默认 | 取值范围 / 说明 |
|---|---|---|---|---|
| `rounds` | int | ✅ | — | 1–24；离散回合数 $T$ |
| `actors` | map<string, Actor> | ✅ | — | 2–12 个，键为角色 id |
| `edges` | list\<Edge\> | ✅ | — | 1–32 条，决定有向传播边与 `detection` |
| `focus` | [string, string] | ✅ | — | 必须是一条已声明边的 `(source, target)` |
| `noise` | [Prob, Prob, Prob] | ✅ | — | 三项 ∈ [0,1]，三层信道保真度 |
| `controls` | Controls | ✅ | — | 见 2.4，`sliders` 只能引用这里的键 |
| `check_cost` | number | ❌ | 0 | 核查附加消耗；影响默认 `check` 动作 |
| `send_cost` | number | ❌ | 1 | 默认 `send` 动作的第一资源分量消耗 |
| `false_cost` | number | ❌ | 2 | 失真动作附加成本 |
| `actions` | list\<Action\> | ❌ | 内置 `send/check/idle` | 最多 12 个，覆盖默认动作池 |

`Action` 字段：`id`(string，唯一)、`cost`([number, number]，非负)、`signal`(int 或 `null`；`null` 表示静默自由动作)、`verify`(bool，默认 false)。**必须存在至少一个零消耗、`signal: null` 的自由静默动作**（通常 `idle`），否则空可行域会让体检报 `empty_legal`。

`Actor` 字段：`budget`(number，界面基准预算)、`send`(Prob)、`persona`(string ≤800)、`distortion`(Prob，默认 0)、`actions`(list<string|Action>，省略 = 全池)、`policy`、`attention`、`presence`、`variable_noise`、`react_contact`、`contact_only`、`anticipate`、`worry`、`recheck`（均为可选数值/布尔微调，省略即默认）。

`Edge` 字段：`source`/`target`(角色 id，必填)、`detection`(Prob，必填，发现概率 $P(D_{ij,t}=1)$)、`disclosure`(Prob，默认 1)、`noise`(三项可选)、`matrices`(三层矩阵可选；省略走 Fréchet 边缘界与 copula 分离逻辑)。

`Controls` 字段（均为 Prob ∈ [0,1]）：`visibility`, `verification`, `audit` 必填；`reach`(默认 1), `friction`(默认 0), `suspicion`(默认 0) 可选。

### 2.2 `ui.yaml`

| 键 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `title` | string | ✅ | 首页标题 |
| `intro` | string | ✅ | 简介 |
| `roles` | map<角色id, string> | ✅ | 角色中文名，键须与 `actors` 一致 |
| `actions` | map<动作id, string> | ✅ | 动作中文名 |
| `metrics` | map<string, string> | ✅ | 指标中文名，键取自 `score/reserve/violation/alert` |
| `sliders` | map<controls键, string> | ✅ | **≥3 项**，调参滑块 |
| `values` | [string, string] | ✅ | 二元取值标签 |
| `onboarding` | map | ❌ | 新手引导文案（见 `hierarchy_report/ui.yaml`） |

### 2.3 `manifest.json` 的 `engine` 块

| 键 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `initial_budget` | number 或 [number, number] | 1 | 内核初始 $b_{i0}$ 各分量；向量按资源维度逐分量填充 |
| `cost`, `gain`, `value`, `info`, `shock`, `discovery`, `channel`, `objective`, `preference`, `policy` | string 或 callable | 内置默认 | 10 个基础泛函槽位，值可为内置短名、`hooks:函数名` 或 `模块路径:属性` |
| `active_actors`, `feasible`, `resolver`, `visibility` | string 或 callable | `AllActors` / `BudgetFeasible` / `StandardResolver` / `ScopeVisibility` | 4 个阶段栅栏槽位，见第 3 章 |
| `interventions` | list\<描述符\> | `[]` | 开局的 `do()` 算子序列，见 3.5 |
| `events` | map | `null` | 同时多动作 / 广播模型，见 2.4；不写 = 经典单动作路径零回归 |
| `action_model` | map | — | `events` 的别名 |

内置短名速查：`cost: static|context`、`gain: zero|baseline`、`value: table|constant`、`info: full|window|truncate`、`shock: none|discrete|exogenous`、`discovery: marginal`、`channel: symmetric|context`、`objective: count`、`preference: first|risk`、`policy: uniform`。

### 2.4 `engine.events`：同时多动作与动作广播

| 键 | 类型 | 默认 | 取值范围 / 语义 |
|---|---|---|---|
| `simultaneous` | bool | true | 开启同步提交：同阶段各主体看不到彼此本期行动，全部收齐后才结算 |
| `max_bundle` | 已移除 | — | 改用有正消耗的资源维度，旧字段会被拒绝 |
| `default_scope` | enum | `private` | 未显式声明 scope 的动作采用此值 |
| `scopes` | map<动作id, enum> | `{}` | 动作 → `private`/`group`/`broadcast`/`ambient` |
| `groups` | map<string, list\<int\>> | `{}` | 群组名 → 参与人**索引**列表（0 起） |
| `mutex` | list\<list\<动作id\>\> | `()` | 互斥动作组：同回合内组内最多选一个 |
| `ambient_detection` | Prob | 0.0 | `broadcast`/`ambient` 事件在无 `discovery` 表时的兜底发现率 |
| `relay` | bool | true | 是否保留 `relay_from` 转发引用 |
| `receipt_visible` | bool | false | **二阶回执**开关：行动者是否知晓接收者已发现；只改 $I_{i,t+1}$，绝不改 $y_{ij}$ |
| `bundle_policy` | string/callable | `UniformBundlePolicy` | 组合策略钩子 |
| `interventions` | map<string, list\<描述符\>\> | `{}` | 局内 `do()` 算子库，供 `AttachIntervention` 挂载 |

四种 `scope` 的可见性路由（发生在发现与三层信道**之前**）：

| scope | 潜在接收者 | 未触达者 | 典型用途 |
|---|---|---|---|
| `private` | 仅 `targets`；省略时回落为该主体的出边 | 强制 `∅` | 点对点私信 |
| `group` | `payload.group` 指向的 `groups` 成员；`targets` 只能收窄不能扩张 | 强制 `∅` | 小圈子、越级汇报 |
| `broadcast` | 全体其他主体（`targets` 可显式收窄） | 强制 `∅` | 全场公开广播 |
| `ambient` | 全体其他主体，带公开留痕偏置 | 强制 `∅` | 旁观围观、氛围流言 |

**关键不变量**：进入路由的接收者仍各自走 `out → base → in` 三层抽样，可产生差异化接收、`⊥` 或误读失真；`∅` 与 `⊥` 严格区分。`relay_from` 记录为 `EventRef(t, actor, event_idx)`，复盘可用 `relay_chain` 追溯传播链。CRN 坐标含 `(master_seed, episode_id, t, stage, event_idx, actor_i, target_j)`，多动作与广播在 `fork(at_step)` / `do()` 重放下随机流逐比特对齐。

### 2.5 `ui/manifest.json`（可选外观，零代码）

`custom`(bool，默认 false)、`entry`(string，默认 `index.js`)、`theme.accent`/`theme.font`/`theme.background`、`labels`(map，重命名默认面板)、`hidden`(list，隐藏默认面板)、`hud`(list，HUD 重点指标)。不写自定义 UI 时自动使用默认 `Play` 界面，详见 [MOD_TEMPLATE_GUIDE.md](MOD_TEMPLATE_GUIDE.md)。

---

## 3. 泛函钩子契约卡（`hooks.py`）

**通用约定**：所有钩子都是纯函数；只依赖传入的 `StepContext` / 历史 / 参数；禁止读系统时间、网络、全局可变状态；**禁止偷看未来期次**（`H_t` 只含 0..t-1 期记录）；禁止修改传入对象。返回值必须严格符合下表，否则 `guards.py` 抛 `ContractViolation`。在 `manifest.json` 中写 `"hooks:函数名"` 即可挂载；修改 `hooks.py` 后点热重载生效。

统一上下文 `StepContext`（只读，字段全部可在钩子内读取）：

| 字段 | 含义 |
|---|---|
| `t` | 当前期次 |
| `world_state` | 不可变 $W_t$：`turn`、`state`（只读黑板）、`active_interventions`、`scheduled`、`terminated` |
| `history` | 不可变历史元组 $H_t$ |
| `budgets` | `map<actor, ResourceVec>`，当前 $b_{it}$ |
| `shock` / `info_sets` | 本期冲击 $\xi_t$ 与信息集 $I_{it}$ |
| `bindings` | 当前有效插槽（可安全读取默认实现） |
| `events` / `actions` / `legal_bundles` | 阶段 2/3 收集到的事件、主动作、合法组合集 |
| `rng` | 坐标 CRN（`CoordinateRNG`），**不要**自行调用全局 RNG |

### 3.1 四个阶段栅栏槽位

| 槽位 | 签名 | 输入示例 | 严格返回 | 不变量 |
|---|---|---|---|---|
| `active_actors` | `(ctx) -> Iterable[int]` | `ctx.t=2, ctx.bindings.actors=(0,1,2)` | `frozenset({0,2})` | 只能是已有主体；非活跃主体本期仅允许空动作（无嵌套中断栈） |
| `feasible` | `(ctx, actor) -> LegalMask` | `ctx.world_state.state={'cooldown':{'0':3}}` | `{'idle': True, 'send': False}` | 动态可行域 $A_i(W_t,H_t,b_{it})$ 必须包含零消耗自由动作；不得无条件放开超预算动作 |
| `resolver` | `(events, ctx) -> Sequence[Effect]` | `events=(ActionEvent(...),...)` | 仅 5 种 `Effect` 的元组/list | 见 3.3；唯一副作用来源，内核只执行这 5 种原语 |
| `visibility` | `(events, ctx) -> VisibilityPlan` | 同上 | `VisibilityPlan(receivers={(i,j):(event_idx,...)}, receipts=frozenset({(i,j,e)}))` | 不得把事件路由回发送者或未知主体；`receipts` 只到二阶；**不得改观测符号** |
| `bundle_policy`（写在 `events` 内） | `(I_it, legal_mask, ctx) -> ActionDistribution` | `ctx.legal_bundles=((),('send',),('send','idle'))` | `{('send',): 0.7, (): 0.3}` | 非负且行和为 1；键必须是 `ctx.legal_bundles` 中的合法组合；空元组 = 静默 |

### 3.2 十个基础 `Protocol` 槽位

| 槽位 | 签名 | 严格返回 | 数学 / 运行时不变量 |
|---|---|---|---|
| `cost` | `(a_i, H_t, i, t) -> ResourceVec` | `ResourceVec((1.0, 0.0))` | 分量非负、维度 = `resource_dim`；组合总消耗 $\sum c(a) \le b_{it}$ 由内核硬校验，钩子无法绕过 |
| `gain` | `(H_t, a_t, i, t) -> ResourceVec` | `ResourceVec((0.0, 0.0))` | 非负、同维度；期末 $[b]_+$ 截断 |
| `value` | `(H_t, a_t, i, j, t) -> Hashable` | `1` 或 `-1` 或 `CONTACT` | 值符号需落在三层信道支持的符号集 |
| `info`（$\Phi_{it}$） | `(H_t, i, t) -> InfoSet` | `InfoSet(observations=(...), actor=i, t=t)` | 只能读当前及历史合法记录；同信息集必须导出同一策略分布（防隐藏状态泄漏） |
| `shock`（$\xi_t$） | `(H_t, t, rng) -> ShockState` | `ShockState(...)` | 只能用注入的 `rng`；共同冲击不可被钩子拆分伪造 |
| `discovery` | `(H_t, a_t, xi_t, i, rng) -> DiscoveryVector` | `DiscoveryVector(p={(0,1):0.9})` | 每个 $p_{ij}\in[0,1]$；$D=0$ 短路为 `∅`，不进信道 |
| `channel` | `(u, H_t, a_t, xi_t, i, j, layer, rng) -> Distribution` | `{0: 0.9, CONTACT: 0.1}` | **层内每行非负且和为 1**；`layer` ∈ `out`/`base`/`in`；内核严格按 out→base→in 级联抽样 |
| `objective`（$U_i$） | `(H_T, i) -> ObjectiveVector` | `ObjectiveVector((2.0, 0.5))` | 客观多维结果，不要求与 `s_i` 单调绑定 |
| `preference`（$s_i$） | `(H_T, i) -> float` | `0.75` | 决策标量偏好，与 $U_i$ 解耦 |
| `policy` | `(I_it, legal_mask, ctx) -> ActionDistribution` | `{'send': 0.6, 'idle': 0.4}` | 行和为 1；质量只能落在 `legal_mask[a] is True` 的动作上 |

### 3.3 五种封闭 `Effect` 原语（写在 `resolver` 返回值里）

| 原语 | 写法 | 内核行为 |
|---|---|---|
| `ResourceDelta` | `ResourceDelta(actor_id=0, delta=ResourceVec((-1.0, 0.0)))` | 期末强制 `[b]_+` 非负截断 |
| `StatePatch` | `StatePatch({"cooldown": {"0": 3}})` | 生成**新** `WorldState`，旧态不变 |
| `ScheduleEffect` | `ScheduleEffect(trigger_t=t+2, effect=StatePatch({"leaked_at": t+2}))` | 入队 `scheduled`，到 `trigger_t` 期期初自动触发；嵌套深度上限 2 |
| `AttachIntervention` | `AttachIntervention(op, t+1, t+2, "noiseless_out")` | 把 `do()` 算子挂到生效区间 `[start_t, end_t]`，过期自动失效 |
| `Terminate` | `Terminate("曝光")` | 动态提前终局 |

默认 `StandardResolver` 对每个主体产出一个 `ResourceDelta`，等价于经典结算 $b_{i,t+1}=[b_{it}-\sum_e c(a_e)+g_i(H_t,a_t)]_+$ 且无其它副作用。自定义 `resolver` 通常先 `list(StandardResolver()(events, ctx))` 再追加自己的效果。

### 3.4 局内 `do()` 算子库

`engine.events.interventions` 里声明 `{"noiseless_out": [{"set": "channel", "value": "hooks:NoiselessOut"}]}`，钩子内通过 `ctx.bindings.meta["intervention_library"]["noiseless_out"]` 取到已解析的算子序列，再包进 `AttachIntervention`。开局级 `engine.interventions` 支持描述符：`{"set": <槽位>, "value": ...}`、`{"op": "replace_layer|filter_for|override_discovery|override_preference|override_policy|override_cost|override_gain|override_objective|override_shock|override_value|clamp_budget", ...}`，可带 `scope`: `{"t_from":1,"t_to":3,"actors":[0],"pairs":[[0,1]]}` 与 `meta` 元信息，按顺序组合，轨迹记录在 `Bindings.meta["interventions"]`（写时复制）。

### 3.5 完整可玩范例

`megumi_studio/templates/relay_broadcast_demo/` 是官方演示 Mod，真实用到：同回合多动作组合、`private`/`group`/`broadcast`/`ambient`、`ScheduleEffect` 延迟泄漏、`AttachIntervention` 局内加密（生效 `[t+1, t+2]`）、二阶回执开关与 `ActiveActorsFn` 非对称节奏。可直接克隆改写，其 `hooks.py` 就是 3.1–3.3 各契约卡的活样本。

---

## 4. 可选高度自定义界面（简要）

- **零代码**：不写 `ui/` 就用默认 `Play`；`ui/manifest.json` 的 `theme`/`labels`/`hidden`/`hud` 可改主题色、字体、背景、面板显隐与重命名、HUD 重点指标。
- **代码扩展**：`ui/index.js` 注册 `window.MegumiUI = { mount(ctx), unmount() }`。`ctx` 提供 `round/rounds/done/phase/actor/resources/inbox/actions/submit(actionId)/start()/useDefault(reason)/history/replay/labels(u,actor)/root/onUpdate(fn)/onCleanup(fn)/warn(msg)`。组件只渲染到 `ctx.root`，**严禁访问 `window.pywebview` 私有桥接**。
- **安全与热重载**：服务端只校验不执行；浏览器沙箱 `try/catch` 隔离，语法或运行时报错给出诊断并**自动切回默认 `Play`**，也可一键切换；`/api/worlds/reload` 同步刷新 UI 资源，不影响核心仿真与存档。详见 [MOD_TEMPLATE_GUIDE.md](MOD_TEMPLATE_GUIDE.md)。

---

## 5. 博弈与剧本设计配方（如何写「有戏」）

1. **同步行动冲突**：`simultaneous: true` + 互斥组 `mutex: [["私聊","公开"]]`，让双方都必须在看不到对方本期选择时押注；把 `detection` 设在 0.6–0.9 制造「我说了但他可能没听见」的紧张。
2. **预算内多动作取舍**：设 `initial_budget: [6, 6]`，让「私聊 + 加密」(2) 与「广播 + 转发」(3) 都能做，但连续几期做会耗尽资源；为可组合动作声明稀缺资源成本，制造「这一期只能保一头」的两难。
3. **私密与公开广播温差**：`whisper: private`、`broadcast: broadcast`、`encrypt: group`、`relay: ambient`。同一条消息经四种 scope 会走出完全不同的接收集合；配合三层信道的 `⊥` 与误读，接收者看到的世界天然不一致。
4. **转发歪楼**：用 `relay_from` 指向旧事件 + `ScheduleEffect` 做「两期后自动泄漏」，让第 1 期的私信在第 3 期变成公开信息；`StatePatch` 写 `cooldown`/`blackout`，让 `feasible` 与 `visibility` 读 $W_t$ 动态改规则。
5. **二阶回执开关**：`receipt_visible: true` 让行动者知道「谁已读」，但**不改变**接收者观测；这是最干净的反事实对照实验（只改发言人的信息集 $I_{i,t+1}$）。
6. **克制原则**：机制越多越难体检。先跑通 `rounds: 3` 的小规模可枚举版本，再扩到完整规模；每次只加一个钩子并立刻体检。

---

## 6. 体检排错对照表（错误码 → 一键修复）

诊断形如 `{"code": "...", "loc": "模块.函数@槽位:t[N]", "actor": 0, "t": 2}`；`loc` 直接告诉你哪个钩子、哪一期出错。

| 错误码 | 含义 | 修复 |
|---|---|---|
| `bundle_over_budget` | 同回合组合 $\sum c(a) > b_{it}$，单动作合法但组合超支 | 调高 `engine.initial_budget`、降低动作 `cost`、或为操作增加一维稀缺资源；也可在 `mutex` 里禁止该组合 |
| `mutex_conflict` | 同回合提交互斥组内的两个动作 | 在 `bundle_policy` 里过滤 `ctx.legal_bundles`；内核已自动排除，通常是自定义钩子绕过了 `legal_bundles` |
| `infeasible_action` | 动作不在动态可行域 $A_i(W_t,H_t,b_{it})$（冷却/前置/预算） | 让 `bundle_policy` 只从 `ctx.legal_bundles` 取组合；检查 `feasible` 钩子是否把该动作置 False |
| `illegal_bundle_mass` / `illegal_action_mass` | 策略把概率质量放在不可行组合/动作上 | 返回前用 `set(ctx.legal_bundles)` 或 `legal_mask` 过滤，并重新归一化 |
| `row_sum` / `negative_probability` / `empty_distribution` | 自定义 `channel` / `policy` / `bundle_policy` 输出不是合法分布 | 保证非负、至少一项、行和 = 1（容差 1e-9）；只返回一个符号时写 `{sym: 1.0}` |
| `info_inconsistency` | 相同信息集导出了不同策略分布（隐藏状态泄漏） | `policy` / `info` 只能读 `I_it` 与 `legal_mask`，不要读 `ctx.t`、随机数或全局状态 |
| `infeasible_action` 伴 `empty_legal` | 没有任何合法动作 | `scenario.yaml` 必须保留一个 `cost: [0,0]`、`signal: null` 的自由静默动作 |
| `bad_scope` / `self_reception` / `unknown_recipient` / `private_without_targets` | scope 非法、路由回发送者、路由到未知主体、`private` 无目标 | `scopes` 只能用四种枚举；`groups` 用 0 起主体索引；`private` 动作要有边或显式 `targets`；自定义 `visibility` 不要向发送者加键 |
| `bad_resource` / `negative_resource` / `negative_budget` | 成本/增益返回类型错误或负分量 | 用 `ResourceVec((...))`，分量非负、维度等于 `resource_dim`（通常 2） |
| `bad_bundle_policy` / `bad_action_model` / `bad_discovery_prob` / `bad_info` | 静态探测阶段钩子抛错或越界 | 检查钩子签名与第 3 章一致；`ambient_detection` ∈ [0,1]；`discovery` 的 $p\in[0,1]$ |
| `resolution_error` | `hooks:名字` 找不到、`module:attr` 导入失败、YAML/JSON 解析错误 | 核对 `hooks.py` 内的函数名与 `manifest.json` 声明；热重载后再体检 |
| `unknown_effect` / `effect_depth` | `resolver` 返回了 5 种 `Effect` 之外的对象，或 `ScheduleEffect` 嵌套超过 2 层 | 只返回 3.3 表中的类型；把延迟链拆成多次挂载 |
| `non_monotone_history` / `mutable_history` / `mutable_record` | 历史被改写或期次倒退 | 不要修改 `H_t`/`StepRecord`；状态一律用 `StatePatch` 生成新 `WorldState` |

**最后三道门**：`POST /api/lint` 带 `contract_check: true` → `POST /api/simulate`（自定义 Mod 会额外返回 `engine` 段）→ Play 完整对局与复盘。三条都过即可发布 `.megumi` 包。

---

## 7. 相关文档

- [MOD_TEMPLATE_GUIDE.md](MOD_TEMPLATE_GUIDE.md) — 自定义 UI 契约、`.megumi` 包格式与更细的钩子示例
- [ENGINE.md](ENGINE.md) — 形式化语义与内核实现映射
- [API.md](API.md) — Studio JSON 接口
- [ARCHITECTURE.md](ARCHITECTURE.md) — 冻结科研层 / studio 软件层边界
