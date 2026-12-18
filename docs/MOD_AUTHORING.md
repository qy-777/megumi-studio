# MEGUMI Studio Mod 编写规范

需要把动作拆成可复用的变体、设置移动和多层网络、处理多人争用同一份库存，或固定种子检验收到的信号时，参见[模拟沙盒与机制验真](SIMULATION_LAB.md)。其中的两个 YAML 可直接用于自动化测试。

## 推荐起步：一个 YAML 文件

把下列内容保存为 **`signal_lab.yaml`**，拖进 Studio 的「Mod 库」。也可以直接把文件放进本地 `~/.megumi_studio/worlds/`，点击「热重载 Mod 列表」。文件名去掉扩展名就是世界 ID，用英文字母开头，最多 32 位，可包含数字和下划线。支持 UTF-8 的 `.yaml` 和 `.yml`。文件名保持不变，方便朋友重放同一份战报。

```yaml
rounds: 2
actors:
  sender: {budget: {slot: 1}, actions: [send]}
  reader: {budget: 0, actions: [idle]}
actions:
  - {id: send, cost: {slot: 1}, signal: 1}
  - {id: idle, cost: {slot: 0}, signal: null}
edges: [{source: sender, target: reader, detection: 1}]
noise: [1, 1, 1]
controls: {visibility: 1, verification: 0, audit: 0}
runtime: {allow_saves: true}
ui:
  title: 单文件试验
  layout_preset: chat_feed
  action_tags: {send: broadcast}
  tuning:
    controls:
      vision: {label: 内容可见度, path: controls.visibility, default: 1}
```

扮演 sender，第一步发信消耗唯一的 slot，下一步只能静默。reader 可以看到信号但没有发信资源。把可见度调到 0，reader 只能看见接触。删除整个 `ui` 段仍能运行。删除 `runtime` 这一行即可关闭存档。不要再套一层 `world:`；同一份文件只写一个 YAML 文档，不用锚点、别名或重复键。

在仓库根目录，直接把相对路径或绝对路径交给 SDK。以下代码使用与网页相同的编译与重放校验。

```python
from megumi import World, history_fingerprint
from megumi.policies import HumanSeat

world = World.load("signal_lab.yaml")
game = world.session(20261215, seats={"sender": HumanSeat()})
list(game.events(auto=True))
list(game.events(actions={0: ("send",)}, auto=True))
assert world.observe(game, "sender").legal == ["idle"]
list(game.events(actions={0: ("idle",)}, auto=True))
assert history_fingerprint(world.replay(world.export(game))) == history_fingerprint(game.line.history)
```

### 分享与导入

- **单文件**。直接分享原 YAML，或用「导出 YAML」把当前调参写为新默认值。用旧战报重放时保留当时的文件和选项次序，改动默认值会改变配置摘要。
- **本地验真**。在仓库根目录执行 `python -m megumi_studio validate signal_lab.yaml` 查看字段接线，执行 `python -m megumi_studio smoke signal_lab.yaml` 完成脚本席位一局并重放核对指纹。默认启用沙箱，受信任的本地扩展可加 `--trusted-local`。环境变量强制沙箱时此选项无效。仅使用规则席位，无需模型密钥。
- **ZIP**。SDK 和上述命令支持直接传入数据压缩包的路径，内存解码，不解压代码。单文件导出的 ZIP 根目录只含 `signal_lab.yaml`。也可将 `world.yaml`（或 `scenario.yaml`）与 `ui.yaml` 放在 ZIP 根目录，压缩包文件名作为 ID。不要同时提供两个 UI 来源。原有 `.megumi` 和含清单的目录包仍可用。依赖图片或定制网页的 Mod 请保留原资源包。
- **HTTP**。向 `POST /api/worlds/import` 发送文件原始字节，并设 `X-Filename: signal_lab.yaml` 或 `X-Filename: signal_lab.zip`。也可发送 JSON 的 `filename` 和 Base64 编码的 `content`。向 `POST /api/worlds/export` 发送 `{"template":"signal_lab","format":"zip"}`，格式可选 `yaml`、`zip`、`megumi`。导入遇到不同内容的同名世界会拒绝覆盖，更新本地文件后请热重载。
- **公网沙箱**。只接收纯数据，不安装 Python 或自定义脚本。上传和存档由当前浏览器的临时会话隔离，服务重启、Cookie 丢失或会话淘汰后失效。不要把临时会话作为唯一备份。

### 本地可选 Python 扩展

只在可信环境运行自己审阅过的 Python。与 `signal_lab.yaml` 并排放置 `signal_lab.py`，默认使用其中的 `resolve(events, ctx)`。如果只需要纯数据，确保没有同名 Python 文件。共享的 `hooks.py` 需要显式引用，避免同目录多个独立世界互相影响。也可把下面两行放在 YAML 顶层，指定同目录的文件和入口。

```yaml
hooks: rules.py
engine: {resolver: "hooks:resolve"}
```

```python
# rules.py
from megumi.kernel.defaults import StandardResolver
from megumi.kernel.protocols import StatePatch

def resolve(events, ctx):
    return (*StandardResolver()(events, ctx), StatePatch({"last_step": ctx.t}))
```

保留默认结算，追加一个状态值。钩子字段只接受同目录普通文件名和已知槽位的 `hooks:函数名`。使用 `runtime.parser: hook` 时按第 6 节提供对应函数。单文件的配置摘要包含钩子源码 SHA-256；源码变动后需重新开局。要复核带 Python 结算的战报，使用上面的本地 SDK 和相同源码。网页战报导入不执行外部 Python。不要通过网页上传钩子，即使压成 ZIP 也不会安装。

### 模板选择是否开放存档

在已有 `runtime` 里加 `allow_saves: true`。默认关闭。启用后每个世界默认一个进度位。增加 `save_slots: 3` 可分开存放三份进度。只有声明 `allow_takeover: true` 才能在读取时改用当前座位类型。用「推进一轮」并完成所有座位的当步选择，点击「保存进度」。重新进入同一世界后点「读取进度」。本地保存到 Studio 用户数据库。未结算的动作、挂起的父局和待回接的子局不能单独存档。

使用 `POST /api/seats/save` 的 `{"session_id":"…"}` 和 `POST /api/seats/load` 的 `{"template":"signal_lab"}`。两者可附加 `slot`（从 1 开始）。允许接管时，读取请求可附带完整的 `seats` 映射。读档创建新会话，校验配置、断点、物理历史、预算和延迟队列。不会保存模型密钥、系统提示词、原始对话或独白。读档恢复历史观测符号，继续调用模型前需重新配置。存档含已执行动作和世界状态，不要公开用户数据库。

## 1. 给创作者与生成模型的交付约定

> 默认只生成一个可运行的 `<id>.yaml`，展示或调参写入可选的顶层 `ui`。下文目录示例供进阶扩展使用。仅在可信本地扩展确有必要时添加 `manifest.json` 和 `hooks.py`。不要把密钥、真实私密资料、任意 Python 表达式或未落地字段写进 YAML。说明玩家能观察什么、每个动作消耗什么、什么条件使它不可用。给出一条能被证伪的验收预期。未经运行，标为“待验证”。

选择一条路径即可。

| 目标 | 文件 | 检查方式 |
|---|---|---|
| 最小世界 | `signal_lab/world.yaml` | 第 2 节 |
| 群组、资源与分阶段 | 用第 3 节整文件替换第 2 节 | 第 7 节 |
| 增加叙事与调参 | 在第 3 节目录添加第 5 节的 `ui.yaml` | 第 7 节的三次观测 |
| 延迟改变关系值 | 仅在本地添加第 6 节两个文件 | 检查下一物理步的状态 |
| 分享可导入的压缩包 | 桌面端按其导出协议生成 | 在干净目录重新导入，不要直接压缩开发目录 |

目录名和一般标识符使用正则 `^[a-zA-Z][a-zA-Z0-9_]{0,31}$`。中文显示名放在 UI。进阶目录版放入 `~/.megumi_studio/worlds/` 下的独立子目录。SDK 可直接读取绝对路径。两份世界文件同时存在时 `scenario.yaml` 优先，修改另一份不会生效。避免 YAML 别名、重复键和未加引号的 `on`、`off`、`yes`、`no`。解析器限制每份文档不超过 32,000 字符。

## 2. 最小可运行世界

**signal_lab/world.yaml**

```yaml
rounds: 1
actors:
  sender: {budget: 1}
  reader: {budget: 0}
edges:
  - {source: sender, target: reader, detection: 1}
noise: [1, 1, 1]
controls: {visibility: 1, verification: 0, audit: 0}
```

在仓库根目录执行，按实际情况调整目录路径。

```python
from megumi import World
from megumi.policies import HumanSeat

world = World.load("signal_lab")
game = world.session(20261215, seats={"sender": HumanSeat()})
list(game.events(auto=True))
assert "send" in world.observe(game, "sender").legal
list(game.events(actions={0: ("send",)}, auto=True))
print(world.export(game).to_json())
```

这个最小例子由人或外部策略选择发送。若想让规则席自动发言，在 sender 上设 `send: 1` 或声明条件策略。只写预算时，默认发送倾向为零。没有 `focus` 仍可使用 SDK。

| 项目 | 当前约束与默认 |
|---|---|
| 必填 | `rounds` 为正整数，`actors` 至少一个角色，每人有 `budget`。默认无边。边含 `source`、`target`、`detection`，禁止自环和重复边。默认三层无噪声、可披露、核实及抽查率为零 |
| 可省 | `send` 默认为 0。给出 `focus` 时必须引用已存在的同向边。缺省 `runtime`、`ui.yaml` 和模型配置仍可运行 |
| 默认动作 | 省略动作定义时生成 `send`、`check`、`idle`。默认成本分别为 [1,1]、[3,3]、[0,0]。发送与核实均发出 1，静默无内容 |
| 旧式标量预算 | 0–200 的整数。正预算缺省注意力为 3 × rounds，零预算缺省注意力为 0。可额外指定 `attention`。旧式成本是两个非负整数 |
| 动作空间 | 顶层 `actions` 可自定义，当前列表最多 13 个定义。角色未写 `actions` 时继承整个动作池。显式给出可选 ID，避免把专属动作意外开放给别人 |
| 收益 | SDK 在非终局返回零向量，终局交付客观向量。默认 CountObjective 统计该角色出边上的仅接触与未发现次数。自定义偏好、默认 Studio 得分和客观向量有不同含义 |

## 3. 可直接运行的分阶段世界

**signal_lab/world.yaml**，整文件替换。发送者拥有两格发言资源，接收者只观察。每个逻辑回合先发言，随后接收者读取结果并静默。

```yaml
rounds: 2
actors:
  sender:
    budget: {cash: 0, slot: 2}
    actions: [announce, deny]
    scoring_role: environment
    policy:
      "∅": {announce: 1}
  reader:
    budget: {cash: 0, slot: 0}
    actions: [idle]
    scoring_role: player
actions:
  - {id: announce, cost: {slot: 1}, signal: 1}
  - {id: deny, cost: {slot: 1}, signal: 0}
  - {id: idle, cost: {slot: 0}, signal: null}
edges:
  - {source: sender, target: reader, detection: 1, disclosure: 1}
noise: [1, 1, 1]
controls: {visibility: 1, verification: 0, audit: 0}
runtime:
  groups: {room: [sender, reader]}
  channels: {announce: [room], deny: [room]}
  mutex: [[announce, deny]]
  phases:
    - {id: speak, active: [sender]}
    - {id: listen, active: [reader]}
  dialogue: true
  memory_window: 1
  initial_state: {trust_sr: 0.4, previous_trust: 0}
  continuation: {trust_sr: previous_trust}
```

### 角色、身份与控制权

- `actors` 声明世界中的角色。人类、模型、求解器和规则策略由会话单独绑定。座位 API 值为 `human`、`llm`、`solver`、`cfr`、`script`、`random`。不要把这些值填进角色的 `policy`。
- `scoring_role` 取 `player`（默认）、`environment` 或 `observer`。它只控制统计归类。要让某人只能观察，显式限制为 `actions: [idle]`。环境席也可由人类或 LLM 控制。M2 没有 `playable` 字段。
- 角色改名时保留原 `stable_actor_id`。例如把 sender 改成 herald，写 `herald: {stable_actor_id: sender, budget: 1}`，同步更新边、成员、阶段及 UI 的引用。仅改显示名时只改 UI。
- 规则表使用带引号的 `"∅"`、`"⊥"`、`"0"`、`"1"`。每行只引用本角色动作，权重合为 1。规则席按可用单动作抽样，组合菜单不会自动生成组合策略。默认脚本按符号优先级选一行，不自动区分消息来源。需要逐来源推理时使用私有投影或自定义策略。

### 资源、合法性与结算

按资源名合并维度，缺项为零。每次提交前，所有动作的成本之和必须逐项不超过当前剩余预算。资源消耗跨物理步结转。要模拟每轮刷新，明确写增益或结算规则。

- `slot: 2` 加 `cost: {slot: 1}` 允许一次提交两个同类动作，或分两次提交。交易力为零也能发言。预算写 0 并不会自动获得发言权。
- 非静默动作至少一个维度严格正消耗。免费静默用 `id: idle`、`signal: null`、全零成本，单独提交。使用其他名字时加 `idle: true`。缺少免费静默时编译器会补，若完整 UI 手写动作名，需覆盖补入的 ID。
- `runtime.mutex` 表达不同动作互斥。不可做的动作从该席动作集中去掉，或在可信本地用 `feasible` 实现条件约束。把成本改得很高仍可能在资源充足时执行。
- 元组按动作声明顺序枚举。外部策略选 `env.legal_actions()` 中的完整元组。`action_mask()` 仅作单动作提示。待选组合的预估内存超过 32 MiB 会整次拒绝。以最小有意义的资源单位建模，别用百万单位模拟“无限”。
- 同一席同一步组合发送不同信号时，每个事件分别读取发送方的动作。示例中的互斥组是剧情规则。旧版混合信号战报若依赖首动作取值，需用原版本重放，不能跳过指纹校验。需要先后表达相反内容时拆成两个阶段。每个角色每步只有一条原始台词，默认只可能附在第一事件上。

### 信息、信念与时间

- `noise: [1,1,1]` 表示表达、传播、解码均保真。二元对称层取 0 会翻转符号。边可配置 `matrices: [null, [[0.9, 0.1], [0.2, 0.8]], null]`，这会替换传播层，行表示输入 0、1，列表示输出 0、1，每行和为 1。顶层 `signal_count: K` 指定内容字母表大小，默认 2。信号取整数 0 至 K−1，各矩阵须为 K 阶方阵，接触缺失由编译器追加。倍率按原比例缩放非对角项。多值内容没有隐含大小关系，默认座位偏好仅奖励 1 正确送达，其他效用需显式定义。
- 默认发现率是 `edge.detection × sender.presence × controls.reach`。发现后，披露率由 `edge.disclosure × controls.visibility` 编译到含 ⊥ 的转移核。接收方 `contact_only: true` 强制仅见接触。无需另写访问位。
- ∅ 表示无观测记录，⊥ 表示看到了接触但没有内容，0 和 1 都是已解码的内容。开启对话也不保证有文字。默认只把准确解码的首事件台词给对应接收者，失真、缺失与未发现均不透传原文。
- 默认私有事件发给声明的出边目标。群组通过 `runtime.groups` 和 `runtime.channels` 关联动作。确保发送方属于对应群组，并为预期接收者声明边。群组决定资格，发现与解码仍按信道计算。
- 省略 `phases` 时同步行动。阶段表每轮重复，阶段内同时提交。例中 2 轮 × 2 阶段 = 4 个物理步。延迟事件、断点和战报用从 0 开始的物理步。不要把 `active_actors` 写成世界根键。可信 Python 的 `Session(..., active_actors=fn)` 接受以 ctx 为输入的调度函数。
- `runtime.memory_window: null` 默认全量。K 表示前 K 个逻辑轮及本轮已完成的阶段，0 仍可看到本轮早先的发言。`summary: counts` 会额外透露更早的私有符号计数。严格遗忘实验应省略它。`theory.memory_window` 影响旧路径或默认脚本选行，不等同于模型投影窗口。
- 可选 `runtime.observation: [resources, channel]`。资源与相关边矩阵只在需要时发给模型。启用 `objective` 另需可信的 `observe_objective` 投影。不要把完整世界状态直接交给角色。
- `runtime.execution_noise` 是执行端改选其他合法组合的概率。它与三层内容噪声独立。按实际动作结算，比较意图动作与实际动作时看决策记录。
- `runtime.dialogue: true` 才启用自由文本。默认 `parser: passthrough`。规则映射可用 `parser: rules` 和 `rules: {"更正": deny}`，映射后仍检查动作合法性。可信本地才可考虑 `hook` 或 `model`。

## 4. 私有目标与信念探针

以下是**合并片段**，不要重复定义顶层 actors 或 runtime。把对应字段加入第 3 节已有映射。不要在公开模板使用真实秘密。

```yaml
actors:
  sender:
    hidden_objectives:
      - {id: trust, prompt: "你希望对方认可来源。", payoff_state: trust_sr}
runtime:
  belief_probe:
    trust_guess: {metric: mae, state: trust_sr}
```

- 目标由稳定座位身份和独立随机阶段抽取。prompt 注入拥有者的决策输入。payoff_state 指向可计算的终局数值，缺省时目标只有提示效果。
- API 会返回模板内容。知道模板和种子的人也可能重建分配。不要把隐藏目标池、初始真值或机密文本当作服务器秘密。完整报告和分享图要单独审查。
- 探针只向决策者声明问题及估计格式，真实值在动作结算前取自状态。SDK 使用 `env.step("idle", beliefs={"trust_guess": 0.6})`。Brier 输入二元事件概率，Log Loss 输入按类别排列、和为 1 的概率向量，MAE 输入数值。缺失估计或真值不计分，报告有效样本数。
- 对话输入、模型提示词、摘要器、关系矩阵与复盘卡各自有可见范围。不要从全知对象重新拼接私有历史。剧本身份、隐藏目标、模型配置和授权密钥分开管理。

## 5. UI、调参与复盘

**signal_lab/ui.yaml**，配合第 3 节的世界文件。

```yaml
title: 信号实验
intro: 发送者发声，接收者记录。
roles: {sender: 发送者, reader: 接收者}
actions: {announce: 发布, deny: 澄清, idle: 静默}
metrics: {score: 得分, reserve: 余量, violation: 违规, alert: 预警}
sliders: {visibility: 透明度, verification: 核实, audit: 抽查}
values: ["澄清", "发布"]
layout_preset: chat_feed
theme: {primary: "#235665", accent: "#B04439", mode: light}
terminology: {turn: 轮, resource: 额度, action: 选择}
action_tags: {announce: broadcast, deny: production, idle: unclassified}
hud_metrics: [resources, round]
review_cards: [misreading_chains, effort_ledger]
narrative:
  background: 有人发布消息，另一人只收到自己能看到的部分。
  rounds: {1: 发布消息, 2: 核对收到的内容}
  contrast_card: true
relationships:
  title: 关系记录
  keys:
    sender: {reader: trust_sr}
tuning:
  master_seed: 20261215
  controls:
    clarity:
      label: 披露程度
      path: edges.0.disclosure
      min: 0
      max: 1
      step: 0.1
      default: 1
    traces:
      label: 允许发现
      path: edges.0.detection
      min: 0
      max: 1
      step: 1
      default: 1
  presets:
    只见接触: {clarity: 0, traces: 1}
    看不到接触: {traces: 0}
endings:
  - {title: 额度用尽, metric: remaining, op: eq, value: 0}
```

**可安全删减的方式**

1. 完全删除 ui.yaml。加载器生成默认角色名、动作名和基础界面。
2. 仅保留 `narrative`、`relationships`、`tuning`、`endings` 中的一部分。例如文件只写 `narrative: {background: "一次通知，两份记录。"}`。
3. 需要同时使用外观协议与叙事时，使用上面的完整文件。第 2 种精简文件也可叠加 layout_preset 等协议字段，加载器自动补齐标签。若只写外观协议，提供全部六个协议键。

**界面规则**

- `layout_preset` 取 classic、chat_feed 或 desk_panel。外观协议另有 theme、terminology、action_tags、hud_metrics、review_cards。action_tags 值限 production、verify、defense、broadcast、relay、unclassified。按语义标注，避免把未标注消耗当成零内耗。网页另读 `ui/protocol.yaml` 的优先级更高，SDK 读取根 ui.yaml 的标签。建议单一来源。
- 完整 UI 的 roles 和 actions 必须与世界中的 ID 集合完全匹配。metrics 必须含且仅含 score、reserve、violation、alert，sliders 可省略，values 有 signal_count 个显示名。这些旧版展示字段不定义科研奖励。
- `tuning.controls` 支持 slider、switch。默认滑块要求 label、path、default。switch 只指向已有布尔值，默认和预设使用 0 或 1。不要把同一路径绑给两个控件。master_seed 是 tuning 下的独立字段。预设引用控件 ID，界面会应用 default，SDK 调用时显式传 settings。
- 可用路径包括 `edges.0.detection`、`edges.0.disclosure`、`edges.0.noise_scale.1`、`noise.0`、`controls.visibility`、`actors.sender.presence`。noise_scale 是非对角错误概率倍率。命名预算的嵌套路径、select、multi_select 与 effects 目前不支持。避免调整边顺序后忘记更新路径。
- relationships.keys 的行列是角色 ID，值是终局 state 中的标量键。它只负责显示，未定义的键显示破折号。不要把私人目标或未公开真值绑定到表格。第 3 节关系值默认固定为 0.4，只有另加结算逻辑才变化。
- endings 取第一条匹配，op 为 lt、gt、eq。当前增强复盘的 score 读首席得分，remaining 为首席剩余各维之和，internal_fraction 来自全局资源账单。首席未必是玩家，异质资源相加也缺少统一单位。示例中只有 slot 可用。严谨比较请读取 SDK 逐维数据。
- 反差卡需要有效独白和可匹配的消息。纯规则席可能没有导出按钮。hud_metrics 与 review_cards 在经典界面目前主要显示名称，增强座位界面走独立复盘组件。协议通过不保证出现自定义实时图表。
- 固定阶段局中，当前回合叙事按从 1 开始的物理步索引。示例第 2 条旁白对应首个 listen 阶段。移动端优先短标题、短动作名、少量控件，窄屏检查长文本、矩阵横滚和触控操作。不要依赖悬停、桌面私有桥或本机路径。

## 6. 可信本地的延迟结算

仅在需要改变状态时添加。不要把以下文件放入公网试玩包。

**signal_lab/manifest.json**

```json
{"name":"signal_lab","engine":{"resolver":"hooks:settle"}}
```

**signal_lab/hooks.py**

```python
from megumi.kernel.defaults import StandardResolver
from megumi.kernel.protocols import ScheduleEffect, StatePatch

def settle(events, ctx):
    effects = list(StandardResolver()(events, ctx))
    if ctx.t == 0 and any(e.action_id == "announce" for e in events):
        effects.append(ScheduleEffect(
            trigger_t=ctx.t + 1,
            effect=StatePatch({"trust_sr": 0.8}),
        ))
    return tuple(effects)
```

这里先保留标准成本和增益，再追加一次延迟写入。首步发布后，下一物理步开始时 trust_sr 更新为 0.8。在同一阶段的联合结算中，`ctx.actions` 只保留每席首个动作。逐项结算应遍历 events。不要修改传入的 History、预算字典或世界对象。

| 扩展位置 | 可实现的规则 |
|---|---|
| active_actors | 每步哪些角色行动 |
| feasible | 在预算之外声明冷却、资格等合法性条件 |
| resolver | 联合结算，保留或显式接管默认扣费 |
| visibility | 哪些有向接收者有机会发现事件 |

结算可返回 ResourceDelta、StatePatch、ScheduleEffect、AttachIntervention、Terminate。ResourceDelta 调资源，StatePatch 更新状态，二者相互独立。延迟任务必须落在仍会执行的物理步内。相同输入应产生相同结果，避免系统时钟、无种子随机数或外部网络参与结算。

**本地和公网的边界**

- `MEGUMI_SANDBOX_MODE=1` 下加载目录时，只要存在 hooks.py 就可能被拒绝，即使未声明入口。禁止动态 module:attr、外部 Python 和现场传入的回调。仅使用允许的内置能力和纯数据。不要给沙箱包加空 hooks.py。
- 公网座位接口拒绝外部模型与模型解析器。模型桥也阻断相应网络调用。受信任的本地 Python 能执行宿主代码，装载前审查。应用内沙箱不能代替宿主网络策略。
- 当前沙箱默认上限为 12 个物理步、64 局、200 次求解迭代，受超时保护的请求预算为 8 秒。少量逻辑回合也可能因 phases 超限。具体入口按实际限制检查，勿将整个批量任务视为单个网页请求。
- 单文件和纯数据 ZIP 见开篇。旧版标准 .megumi 包根目录有 manifest.json、scenario.yaml、ui.yaml。保留本地全量源码。自定义 Python 不随普通导入包自动恢复。公开前用新目录验证导出再导入，检查 UI、动作标签、调参与资源行为。

## 7. 用最小实验检查真实接线

使用第 3、5 节文件，先不要添加 hooks.py。仓库根目录执行下列代码。它只调用本地规则和 SDK。

```python
from megumi import World
from megumi.policies import HumanSeat

for settings, expected in [({}, [1]), ({"clarity": 0}, ["⊥"]), ({"traces": 0}, [])]:
    world = World.load("signal_lab", settings=settings)
    game = world.session(20261215, seats={"reader": HumanSeat()})
    list(game.events(auto=True))
    view = world.observe(game, "reader")
    assert [item[-1] for item in view.info.observations] == expected
    assert view.legal == ["idle"]
    while game.state == "WAITING_HUMAN":
        list(game.events(actions={1: ("idle",)}, auto=True))
    world.replay(world.export(game))

world = World.load("signal_lab")
game = world.session(20261215, seats={"sender": HumanSeat()})
list(game.events(auto=True))
plans = world.observe(game, "sender").plans
assert ["announce", "announce"] in plans
assert ["announce", "deny"] not in plans
list(game.events(actions={0: ("deny",)}, auto=True))
assert list(game.line.history[0].event_observations.values()) == [0]
```

对精简 UI，只有保留相应 tuning 声明后才能传入该控件的 settings。若只写了第 2 节世界，使用第 2 节检查。

**如何读检查结果**

- 每次只改一个条件。全保真、全发现、全披露时得到 1。只关披露得到 ⊥，只关发现为空记录。单独澄清得到 0。四种记录必须彼此可区分。
- 要测防泄漏，用相同种子替换两段原始台词，比较未获内容者的模型请求。检查消息、摘要、信念问题、行动菜单和错误信息。M1 的 `test_private_noninterference_and_barrier` 和 M2 的 `test_owner_only_model_inputs_and_missing_probe` 提供回归样例。
- 可用 `/api/lint` 的 `format: llm_fix` 读取 file、field_path、error_code、violated_invariant、expected_example。命名资源与 runtime 世界采用真实座位菜单检查，锁死率按该席实际获得的决策机会计算。
- 跨任务评测计划在独立的 [Benchmark 仓库](https://github.com/qy-777/megumi-benchmark) 中验证。

### 弹性席位与联动选项

把下列内容并入 ui.yaml，替换 `witness` 为世界中的一个可选角色。选项顺序属于配置契约，改变顺序后需要重新生成开局码。

```yaml
tuning:
  controls:
    attendance:
      kind: multi_select
      path: active_seats
      label: 可选席位
      options: [witness]
      default: 1
    mode:
      kind: select
      label: 消息范围
      options: [简报, 全文]
      default: 0
      effects:
        简报: {controls.visibility: 0.3, controls.reach: 0.8}
        全文: {controls.visibility: 1, controls.reach: 1}
  presets:
    两人密谈: {attendance: 0, mode: 0}
```

- `select` 从 0 编号。每个选项对应一组数值写入，可用空字典保留原值。不同控件不能写同一路径。倍率与边编号都以原图为准，写入后再裁剪。
- `multi_select` 的第 i 项用数值的第 i 位表示，最低位对应第一项。两个可选席位全开用 3，全关用 0。未列出的角色始终保留。至少保留一条有效边。清空群组后频道仍关闭，空阶段保留物理时间。关系面板同步隐藏退出角色。自定义钩子使用稳定身份，不依赖裁剪前的数组下标。
- 在体验页座位区展开「开局码」。MG1 校验物理配置哈希和有序稳定身份，记录世界 ID、当前覆盖参数、参战角色顺序、各座位类型，提示词需手动勾选才分享。它是可解码文本，禁止粘贴密钥。接收者先安装相同版本，检查提示词并自行配置模型。载入不发起推理，战报和断点另行保存。

## 8. 重放、接力和反事实

### 确定性重放

| 格式 | 应保留 | 导入限制 |
|---|---|---|
| v1 | world_id、config_hash、master_seed、interventions、actions，可选 episode_id | 旧格式省略 version，手填 `version: 1` 会成为未知字段 |
| v2 | 基础字段及 version=2、initial、settings、overrides、fingerprint | 新坐标可带 rng_version=2，信念分析可带 analysis。保留生成器给出的原字段，旧 v2 不要补写新坐标版本 |
| v3 | M2.5 | 有跨世界补丁时自动生成。校验 transfers、final_state_hash 和 chain_hash，单局沿用 v2 |

- `actions` 中每行是 `[物理步, 稠密角色下标, [实际动作ID...]]`。禁止重复坐标、缺行、越界角色和未知动作。重放检查实际动作序列。角色顺序变更后不能直接移植旧动作行。
- 配置摘要和 v2 物理指纹均为 32 位小写十六进制。master_seed 按无符号 64 位范围校验，episode_id 按 32 位范围检查。v2 的 initial、settings、overrides 分别是最多 128 项的有限数值字典。initial 的键受声明限制。内嵌 interventions 最多 64 条，当前只接受声明式 clamp_budget。不要手写 Python 干预。
- 物理历史摘要覆盖动作、观测、事件、预算、回执和结算效果等。台词、独白、探针附件、延迟和密钥不属于物理历史指纹。不要给顶层加 `messages`、`thought`、`latency_ms` 等字段。analysis 可以包含主观估计和损失，公开前审查。initial 也可能含敏感数值。
- 保留原世界、UI、manifest、钩子源码和运行时版本。目录版配置哈希不替代 Python 源码校验。重放使用解析和执行后的动作，不重新请求模型。调用模型重新决策是一条新轨迹。同物理指纹不证明隐藏状态、原始文字或模型决策过程完全相同。
- 当前 `Session.resume(bundle, at_step, seats)` 重放已有战报并取 `history[:at_step]`。必须满足 `0 <= at_step < len(history)`。自定义目录需传原 bindings、ops、config_hash。能恢复历史符号，不能从物理战报还原原句，也不能把未结束的活动会话直接当成完整战报。
- SDK 的 `reset` 默认开新局。Benchmark 的 resume 按已完成的 case 恢复任务，计划、世界或运行时摘要变更时应换输出目录。已完成 case 不重复，未提交的外部调用可能重新计费。

### M2 已能使用的同模板接力

第 3 节的 `runtime.continuation: {trust_sr: previous_trust}` 表示“上一局状态键 → 下一局初值键”。先完成一局，再在同一服务会话内选择“继承状态开启下一局”，或向 `/api/seats/start` 提交与前局相同的模板、原配置哈希对应的文件和 `previous` 会话 ID。映射的是数值状态。不会自动继承玩家的资源向量、聊天、模型授权或旧目标。固定种子可能再次抽到同一目标。

### M2.5 跨世界接力

以下分别合并到两个 world.yaml 的 runtime 内。两个世界使用独立角色、资源和物理时钟。字段方向是「目标键 → 来源规则」。

```yaml
# 父局
runtime:
  initial_state: {coins: 4}
  exports: [coins]
  imports: {coins: {min: 0, max: 8}}
  links:
    - id: meeting
      target: child
      enter: {available: {from: coins}}
      return: {coins: {from: change, op: add}}
```

```yaml
# child/world.yaml
runtime:
  initial_state: {change: -2}
  imports: {available: {min: 0, max: 8}}
  exports: [change]
```

- 省略 `return` 时，只能从已结束的父局进入子局。写 `return: {}` 表示允许返回且不改值。填写规则时，`set` 覆盖目标值，`add` 和 `scale` 需要已有数值。例中子局读到 4，回接后父局剩 2。映射仅修改世界数值状态，不替换预算、角色、授权、台词或历史。
- 在父局用“推进一轮”停在已结算的物理步，选择进入目标世界。子局完成后带回结果或放弃。挂起期间父局时钟、待触发效果和随机坐标不动。越界拒绝整次写入。浏览器同一时间只保留一层回接，刷新前应完成交接并下载各局战报。
- API 在 `/api/seats/start` 传目标 template、目标 seats、parent_id 和 link_id，种子由父局坐标派生。对子局的 session_id 调用 `POST /api/seats/return`，取消时附 `cancel: true`。成功返回按事件去重。取消不退还模型调用额度。
- Python 入口为 `megumi.runtime.chain.Chain.start(game, world_id, config_hash, link_id, seats, target=child_path)`。推进 `flow.child` 后调用 `flow.finish()` 或 `flow.cancel()`。断点保存 `flow.checkpoint` 与 `flow.child.checkpoint(flow.link.target, flow.child_config)` 的 model_dump_json。用 `Chain.reopen` 传入两个断点和两套座位恢复。本地自定义路径还要用 parent_args 和 child_args 指定编译结果。断点包含历史动作和初始状态，只用于可信本地恢复。
- v3 战报冻结实际写入值。反事实继续使用已实现的补丁，重新计算子局须显式再跑接力。摘要用于一致性检查，不能认证来源。默认单局 Benchmark 不会自动进入下一个世界。

## 9. LLM 创作防错指南

| 常见错误 | 正确写法或排查方法 |
|---|---|
| 给纯观察者硬塞 1 单位预算 | `budget: 0` 并限制 `actions: [idle]`。能发声就给 `budget: {slot: 1}`，对应 `cost: {slot: 1}` |
| 用 `cost: {slot: 0}, signal: 1` 发免费消息 | 改为正成本。编译器报 `positive resource cost required except explicit idle`。不要把发言伪装成静默 |
| 写 `max_actions_per_turn`、`allow_duplicate` 或依赖旧 max_bundle | 通过预算和成本控制数量。互斥用 `mutex: [[announce, deny]]`。越界组合在 SDK 报 `action outside legal menu`，在结算检查可报 `bundle_over_budget` |
| 设巨额预算再让系统枚举 | 组合数随可重复动作种类和预算快速增加。出现 `legal menu exceeds materialization memory` 时调整资源计量粒度或行动表达 |
| 把角色下标、显示名、全局事件序号当永久身份 | 保持稳定角色 ID 与动作 ID。M2 组合事件编号由动作 ID 和该动作在本次提交中的出现序号派生。重复动作之间仍以出现顺序区分 |
| 以为固定种子能消除所有差别 | 保持局号、物理步、阶段划分、角色与目标身份、动作及出现序号可比。增删角色可能改变行为和合法菜单。比较共享坐标的随机数，不要求整个世界结果相同 |
| 把 `noise: [0,0,0]` 当无噪声，或把 ⊥ 编码成 0 | 全保真用 [1,1,1]。仅接触用 `detection: 1` 与 `disclosure: 0`，并保证发送者存在感和通达率均为 1。已知零内容用 `signal: 0` |
| 使用 `send: "announce"` 或把 `focus` 指向反向边 | send 是数值倾向，动作 ID 放在 actions 或 policy。focus 可省略。若填写，必须存在同向边 |
| 用 `active_actors: [a,b]` 表示先后出招 | 使用 `runtime.phases` 的多条 `{id, active}`，同一 active 列表中的成员同步行动 |
| 认为 `theory` 中能通过校验的每个字段都在座位模式生效 | 默认座位编译走独立发现，支持 matrices 与脚本的 memory_window、silence_as_neg。非默认 joint_det_corr、meta_fp、source_attrition、open_exit、time_weight 会在座位编译时报错。旧向量路径保留原有接口。 |
| 只要保密就给原句打上 ⊥ 标签，或把真值加进摘要 | 接收者 text 必须为空。摘要只消费已有私有信息。全知记录与其他席位的历史、目标、信念、独白不得进入当前决策输入 |
| 认为改了 UI 字段就改变世界 | 关系表只显示状态。滑块应真实改变参数。完整 UI 缺键会报 `Field required`，重名或保留路径会报 `reserved name or duplicate tuning path` |
| 在 v2 战报添加剧情字段、回接指针或任意钩子 | 保留生成器格式。出现 `unknown field(s)`、`config hash mismatch`、`replay divergence` 时依次检查版本、文件、随机坐标与物理效果 |
| 把模型 Key 写入 persona、提示词、模板、存档或错误截图 | 仅用请求授权字段或受控环境变量。SDK 压测读取提供方环境变量。导出前对报告、日志、图片、附件逐一检查 |
| 认为插入 `module:attr` 后所有平台都能执行 | 公网会拒绝动态声明。纯 YAML 作为跨端版本，可信 Python 版单独分发。不要依赖沙箱替代隐私授权 |
| 把局部 CFR+ 参考分称为已验证的均衡 | 明确选择 local_cfr_plus 或 local_best_response。当前 validated_cfr_plus 无独立证据时拒绝运行。缺失指标保留缺失 |

## 10. 发布前自检

- [ ] 只有一个生效的世界文件。没有模板别名、未知键、无效角色引用和硬编码密钥。
- [ ] 无 UI、无模型也能跑到底。规则席能按预期发声。每个动作至少有一个可验证的合法或非法情形。
- [ ] 零预算、重复动作、恰好用尽、越界、互斥、不同信号组合都测过。没有依赖旧数量上限。
- [ ] 验证 ∅、⊥、0、1。比较两份仅隐藏台词不同的私有请求。未授权的摘要、公开关系表、模型提示和分享图不含真值。
- [ ] 记录稳定身份、物理步、种子、局号、记忆窗口、探针、执行噪声和模型预算。分支共享部分保持原坐标。
- [ ] 战报导出再导入，验证物理指纹并另查关键终局状态。重放不请求模型。旧局接管与任务续跑分别检查。
- [ ] 有接力时检查来源授权、目标边界、回接时点和 v3 重放。离线版、公网版、压缩包分别检查，窄屏可读、可操作。
- [ ] 研究报告区分客观向量与个人偏好，注明有效样本数、观察席统计口径、未生效的开关与缺失结果。

## 附录 · 维护者复核索引

| 经验 | 代码与回归 |
|---|---|
| 默认值与旧模板 | `megumi/schemas/__init__.py`、`megumi/runtime/files.py`、`tests/test_runtime_m1.py::test_minimal_world_and_tuning_rejection` |
| 成本与资源 | `megumi/kernel/events.py`、`guards.py`、`tests/test_benchmark_m2.py::test_hard_resource_not_count`、`test_reject_unfunded_signal`、`test_named_fractional_budget_and_mutex` |
| 稳定坐标 | `megumi/kernel/rng.py`、`events.py`、`test_stable_coordinates`。验证、执行和目标抽取分别使用阶段 10、11、12 |
| 私有投影与接管 | `megumi/runtime/dialogue.py`、`contracts.py`、`megumi/runtime/session.py`、`test_phase_private_probe_and_resume`、`test_owner_only_model_inputs_and_missing_probe` |
| 回放与接力 | `megumi/replay/bundle.py`、`megumi_studio/server/seats.py`、`test_groups_rules_and_v2`、`test_tuning_and_continuation` |
| 沙箱与跨端 | `megumi/kernel/sandbox.py`、`megumi/schemas/ui_schema.py`、`megumi_studio/web/narrative.jsx`、`test_model_parser_budget_and_sandbox`、`test_no_server_sdk_cli` |
| 统计隔离 | `megumi_benchmark/runner.py`、`metrics.py`、`test_resume_and_plan_drift`、`test_interactive_parity` |

历史参照依次为 `2caea09`、`2dc87da`、`46b20e1` 与 M2 工作树。旧版 `docs/LLM_MOD_PROMPT.md` 中关于 send、focus 必填及动作池固定的要求已过时。按本草案生成后，最终以目标版本的实际解析、私有投影、结算与重放结果验收。
