# MEGUMI 模拟沙盒与实验工作流

## 两种用途，共用一份世界

在桌面端选择一个世界，打开 **调参 → 打开模拟沙盒**。先选席位策略和种子，再建立观察局。单步推进只结算一个物理步。连续推进在两个已结算边界之间停顿，暂停不会回滚已提交动作。

- 全局审计展示有向网络、资源、动作门禁、事件级信号和状态差。箭头表示潜在方向，具体是否送达以事件追踪为准。信息层的值是声明的基础发现率乘存在感和触达倍率。自定义发现钩子的实测概率不由这张图估计。
- 切到单席视角，服务端重新投影到这个席位的可见字段、接收记录和记忆窗口。该接口不返回全局状态或其他席位的菜单。观察者已经能够接触真值，因此不能再作为盲测被试。
- 选历史边界，点“从这步改一手”，从这一步之前的前缀接管一名当时行动的参与人。提交一步后其他决策由原策略重新计算。原局保持不变。同一个种子保留未受影响的随机坐标。改换动作 ID 会改变该事件自身的随机坐标。
- 导出的计划只包含初始参数、种子和待比较的策略。无头评测重新开始，不继承观察、人工干预或剧本进度。已下载的重放只用于复盘。网页可读取本地 `summary.json`，不会上传文件或执行文件内的指令。

## 可以直接验证的最小组合

把下面内容保存为 `probe.yaml`。这个测试世界没有剧情、美术或外部模型。两个席位、一个共享存量、一条有向边和一条耗时路径分别是独立配置。

```yaml
rounds: 4
actors:
  a: {budget: {time: 5}}
  b: {budget: {time: 2}}
edges:
  - {source: a, target: b, detection: 1, disclosure: 0}
actions:
  - {id: claim, cost: {time: 1}}
blueprint:
  actions:
    notify:
      owners: [a]
      cost: {time: 1}
      variants:
        - {id: near, audience: [b], signal: 1, add: {sent: 1}}
  space:
    places: [east, west]
    initial: {a: east, b: east}
    paths:
      - {id: walk, source: east, target: west, duration: 2, cost: {time: 1}}
runtime:
  compact_plans: true
  initial_state: {open_now: 1, sent: 0, stock: 3, left: 0, right: 0}
  visible_fields: {a: [sent], b: [right]}
  systems:
    fields: {open_now: {kind: flag}, stock: {minimum: 0}}
    networks:
      relay: [{source: a, target: b, field: open_now}]
    routes:
      notify_near: {network: relay, colocated: true}
    transfers:
      - {actor: a, action: claim, source: stock, target: left, amount: 2, allocation: proportional}
      - {actor: b, action: claim, source: stock, target: right, amount: 2, allocation: proportional}
    objectives: {a: [left, sent], b: [right]}
    estimates:
      hint: {owner: b, source: a, prior: 0, evidence: {"⊥": 1}, gain: 0.5}
ui:
  title: 机制验真
  actions: {claim: 申请两份, notify_near: 当面通知, a_walk: 甲向西走, b_walk: 乙向西走}
```

再把下面内容保存为 `checks.yaml`。动作和状态采用物理步编号。每个断言都在真实运行时中执行。未指定策略的席位沿用规则，未覆盖的后续步骤会自动跑完。

```yaml
seed: 20261215
steps:
  - actions: {a: [claim, notify_near], b: [claim]}
    received: {b: [[a, "⊥"]]}
    state: {left: 1.5, right: 1.5, stock: 0, sent: 1}
  - actions: {a: [a_walk]}
    legal: {a: [a_walk]}
  - blocked: {a: [a_walk]}
    state: {loc_a: 2}
  - state: {loc_a: 1}
```

在仓库根目录运行以下命令。

```sh
python -m megumi_studio.tools.worldcheck probe.yaml --case checks.yaml
python -m megumi_studio.tools.worldcheck probe.yaml --case checks.yaml --json
```

命令行默认按公网限制检查。只为自己信任的本地钩子使用 `--trusted-local`。已设置的公网环境变量仍然有效。命令失败时返回非零退出码。`legal` 和 `blocked` 在提交之前检查，`received` 和 `state` 在提交之后检查。指定收件人的列表必须与该步实际收到的发送方与符号多重集完全相同。没有察觉的事件不产生收件条目。`not_seen_on_path` 只说明本次轨迹未见可用，不证明所有路径都不可达。

## 可独立启用的机制

| 声明 | 实际语义 |
| --- | --- |
| `blueprint.actions.<族名>` | 声明 owners、默认 cost 和明确列出的 variants。编译为稳定的 族名_变体名。单项可覆盖 cost、signal，指定 audience、require 下限与按实例累加的 add。mutex 互斥不同变体。同组的多个 owners 也是该组成员。受众不能替代 edges。 |
| `runtime.compact_plans` | 仅向人或模型传递可选原子、成本、互斥组和顺序。动作按声明顺序提交，重复动作逐项付费，静默独占。SDK 可用 env.next_actions(picks) 扩展。需要完整分布时用动态规划计数并按标准顺序取样。超出计算工作区会显式报错，不缩减动作集。 |
| `blueprint.space` | paths 为有向路径，可限定 travelers。移动一律付行动成本。编译器给移动者增加可再生的 travel_slot，每步仅能选择一个目的地。出发当步按步初位置送达。duration 为 1 的路径在该步提交时抵达。更长路径进入 in_transit，在出发步加 duration 的步初抵达。时间不足以抵达时不开放出发。其他活动是否允许在途中进行由作者决定。 |
| `runtime.systems.entities` | 实体 ID 到类型名称，不占用座位。actors 也可作网络节点。fields 对 initial_state 的数值声明 minimum、maximum，或声明 flag、enum、ref。enum 和 ref 的 labels 按零起点编码。ref 必须引用实体或席位。多维状态使用多个具名字段，不引入隐性偏好。 |
| `networks` 和 `routes` | 同一对实体可分属不同有向网络。每条弧用常量 weight 或动态 field。值严格大于 threshold 才通行。动作的 network 路由与原有受众取交集，colocated 还要求双方在同一地点且不在途中。关系失效不改变发送人的合法菜单。 |
| `discovery` 和 `shared_expression` | 同一事件的发现可独立、共享均匀数 common，或双接收者反向采样 opposed。后者按稳定身份排序，只适用于每位发起方至多两条出边。shared_expression 列出的发起方共用一次表达抽样，要求对外表达核相同。传播和解码仍按接收者抽样。 |
| `runtime.availability.<动作>.received` | 例如 `{sender: a, symbols: ["⊥"], within: 2}`。按最终送达符号、物理步时限与私人记忆窗口的交集判断。不能引用未察觉的事件。涉及对方隐情的尝试应在结算时查验。 |
| `runtime.effects[].per_event` | 只接受单个动作和立即 add。按实际执行次数累加。默认效果继续按该步是否出现触发一次。 |
| `runtime.systems.transfers` | 按动作实例发起申请。when 读取步初状态。proportional 同比配给，priority 按降序优先级、稳定身份和事件编号整笔接受或跳过。所有申请共同读取期初存量，本步入账不可循环套用。申请失败仍支付行动成本。同一库存不得混用分配规则或通过 effects 直接改写。 |
| `processes` | 每条规则拥有一个初值为 0 的独占 timer。start 启动，到期步末按该步开头的 require 复查，写 success 或 failure。到期前或到期当步的 cancel 优先。运行中重复启动不会重置期限。并发写冲突报错。 |
| `estimates` | 仅对 owner 计算。从 prior 开始，按已授权窗口内 source 的每条 evidence 更新为“旧值 + gain ×（证据值 − 旧值）”。可由本席 reactions 的 estimate_min 使用。没有统一心理尺度。 |
| `objectives` | 将终局状态字段按给定顺序输出为席位收益向量。与 payoffs 的策略偏好独立。跨席位均值只对玩家共有的字段计算。 |

例如，以下片段在两个物理步后复查，允许中途取消。所列动作与字段必须先在世界里声明。

```yaml
runtime:
  initial_state: {timer: 0, ready: 0, delivered: 0}
  systems:
    processes:
      - start: begin
        cancel: withdraw
        timer: timer
        duration: 2
        require: {ready: 1}
        success: {delivered: 1}
        failure: {delivered: -1}
```

## 求解与规模边界

精确枚举的局部求解器仍需要一整行收益。紧凑模式下，显式枚举超过 10,000 个组合或累计 250,000 个动作项会拒绝求解。动态规划在 50,000 个活动或缓存状态、500,000 次工作循环附近停止并报错。随机计划数量超过单次浮点抽样精度也会报错。上述限制属于查询的计算资源边界，手动增量组合不依赖全表查询。

Advisor 在紧凑模式下只评估单项或当前计划。它不估计动态路由、争用分配或流程到期的收益。复杂机制的比较应使用实际分叉或无头配对评测，详见 [Benchmark](https://github.com/qy-777/megumi-benchmark)。
