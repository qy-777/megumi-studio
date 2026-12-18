# Studio 作者与播放器契约

## 一个世界，多个读法

单文件作者仍可只写世界规则。目录作者使用 world.yaml 和可选的 ui.yaml。两份根文件都支持 modules，文件名相对 Mod 根目录。下面是可直接拆分的例子。

```yaml
# world.yaml
rounds: 2
modules: [parts/seats.yaml, parts/actions.yaml]
```

```yaml
# parts/seats.yaml
definitions:
  small: {slot: 1}
actors:
  first: {budget: {$ref: small}, actions: [say, idle]}
  second: {budget: {slot: 0}, actions: [idle]}
edges: [{source: first, target: second, detection: 1}]
runtime: {renewable: [slot]}
```

```yaml
# parts/actions.yaml
actions:
  - {id: say, cost: {slot: 1}, signal: 1}
  - {id: idle, cost: {slot: 0}, signal: null}
```

- 模块仅允许 parts/ 内的 YAML。映射按声明顺序合并，数组由一个文件完整定义。保留角色与动作声明顺序，同名叶子、重复路径、递归引用、软链接和目录穿越会被拒绝。每份根文件最多引用 64 个模块，展开后仍受 32,000 字符限制。
- definitions 的作用域是该份根文件。引用只能是单独一个 $ref 字段，值为同域定义名。不能指向 URL、Python 或另一份配置。定位错误时先看模块路径、字段路径和 #定义名。跨字段约束可能列出多个来源。
- UI 文案直接写在 ui.yaml。通用外观放在 protocol 下，例如 `protocol: {layout_preset: desk_panel, theme: {accent: '#925b34'}}`。原有顶层写法和 ui/protocol.yaml 仍通过同一个校验器。重复或冲突声明应在源文件中消除。
- 分享用的 ZIP 可携带模块。内置导出会展开配置，适合复现和分享。若要协同编辑，请一并保存原始分件目录。链接子局要另带对应的世界目录。

## 权限与回放

世界能力决定运行入口。会话控制器将私有记录、合法菜单、资源余量与公开文案投影为只读 PlayerView。逐句阅读、查看历史和排列计划均不触发决策。引擎收到的是合法菜单中原有的完整组合，包含重复动作及规范顺序。选择一个动作后，只有可扩展为合法组合的项仍然可选。

可见事件用物理步、稳定发件人和该接收者可见的同源序号定位。漏看的事件不占序号。仅知接触时只能显示已授权的场合、参与人和缺失说明。收到的信号以接收值查词典，禁止从真值或其他信道拼出私聊。完整账本和反事实属于终局复盘。多人同屏的交接提示只用于避免误看，无法防止设备持有人主动检查本地数据。

同一物理配置的界面变化不会改变物理历史指纹。重放仍校验已安装的协议、世界配置、角色顺序和物理钩子。在界面切换阅读偏好不会改动安装配置。直接修改已安装的 layout_preset 会使旧存档拒绝载入。修改调参值会改变实际的世界规则。

## Ink 离线工作流

在 megumi_studio/web 下执行 `npm ci`。可信作者在 megumi_studio/authoring/council.ink 编排开场和回合文字。用命名段 opening_席位ID、round_数字，段尾使用 Ink 的 END 跳转。输出不允许悬而未决的选项，玩家选择完全由 MEGUMI 合法菜单提供。

```shell
node ink-scenes.mjs ../authoring/council.ink ../templates/council_1627/parts/prose.yaml
node ink-scenes.mjs ../authoring/council.ink ../templates/council_1627/parts/prose.yaml --check
```

只分发生成的纯 YAML。Ink 属于开发依赖。浏览器构建检查依赖图并拒绝引入 Ink 编译器或运行时。服务器、SDK 和重放均无需 Node。

## M4.2 舞台槽位

两套示例都可在开局或局中切换简洁、逐句阅读、决策桌面。保留同一会话、同一视角和未提交的计划。声明了 stage 的模板默认逐句阅读，使用 `protocol.layout_preset: desk_panel` 时默认打开决策桌面。无 stage 时仍用原有轻量界面。

| 内容 | 修改位置 | 读取规则 |
| --- | --- | --- |
| 大厅封面 | ui.yaml 的 stage.cover | 也用作缺少分场背景时的后备 |
| 分场背景 | parts/scenes.yaml 的 stage.backgrounds | 键为从 1 开始的逻辑轮数 |
| 人像 | parts/cast.yaml 的 stage.faces | 键为席位 ID |
| 发言表情 | parts/cast.yaml 的 stage.reactions | 按说话者和接收者实际收到的符号取图，未发现的事件不参与选图 |
| 自己的状态差分 | parts/scenes.yaml 的 stage.poses | 席位 → 该席可读字段 → 字符串取值 → 文件名。编译时拒绝未授权字段 |
| 待办 | parts/scenes.yaml 的 stage.tasks | 按逻辑轮列出公开事项，不查询其他席位行动 |
| 报告和私信 | parts/scenes.yaml 的 stage.routes | kind 可为 report 或 private，分栏只作用于已收到的事件 |
| 行动与反馈 | parts/choices.yaml | actions、stage.notes、stage.reminders、stage.resources |
| 终局 | parts/endings.yaml | 只有复盘期才核对真实行动和信道轨迹 |

在模板旁建 assets 文件夹，直接放入 JPG、PNG 或 WebP 文件。文件名以英文字母开头，主名不超过 49 个英文字母、数字、连字符或下划线。单图不超过 12,000,000 字节。缺少差分时回退默认头像，缺少头像时显示角色名。个人替换图也可放到应用显示的 portraits 目录。公网沙箱不读个人目录，压缩包上传另受包大小和纯数据限制。

- afterglow/assets/ 可放 room.png、screening.webp、hallway.webp、midnight.webp。状态变更用 tomoya_relief.webp 和 megumi_relief.webp。角色全表见 [立绘指南](AFTERGLOW.md)。
- council_1627/assets/ 可放 river.webp、hall.webp、ferry.webp、bank.webp、dawn.webp，人物按 regent.webp、clerk.webp、guard.webp、envoy.webp 命名。
- 只替换图片时，在大厅刷新图片。编辑 YAML 后热重载模板。使用 Ink 的段落请改 .ink 源文件后重新编译，避免下次覆盖手改的 prose.yaml。
- 未配置实际插图时可直接验收。逐句阅读页用上一句、下一句或直接看选项。决策桌面点候选行动添加，点已选项撤回。费用按服务端本轮返回的资源向量显示，规划合法后才可整体提交。

## 可选挂载与事件回应

已有 `stage` 的座位剧本可以用下列字段增加阅读方式。省略 `presentation` 仍用原有舞台。下面的 ID 必须替换成本剧本实际的席位和动作。

```yaml
stage:
  presentation:
    title: 入局
    renderer: folio
    sections:
      核对: [ask, check]
    annotations: {"1": "未签名", "⊥": "仅知往来"}
    cues:
      - actor: reader
        sender: writer
        symbols: ["1", "⊥"]
        prompt: 原件在哪里？
        actions: [ask, check]
  fragments: {1: "末页没有签押。"}
```

`folio` 让玩家点选往来记录、过滤回应、组合行动。按声明顺序命中第一条提示，只在当前合法菜单中筛选。分栏不增加可选动作。收件文本按可见路线、发送人和接收符号查找。找不到对应发言时才使用 `fragments` 和通用符号表。未发现不显示，接触痕迹只用获准的见证文本。读信、切换阅读方式和草拟计划不提交动作。子局优先继承父局阅读方式，未挂载的子局回落到自身布局。

### 本地自定义舞台

可信本地剧本可改用 `renderer: extension`，在 Mod 根目录放置 `ui/manifest.json` 与 `ui/index.js`。前者内容为 `{"custom":true,"entry":"index.js"}`。后者可用以下最小挂载验证草稿通信。

```js
window.MegumiUI = {
  mount(ctx) {
    const button = document.createElement('button')
    const action = ctx.view.legal[0]
    button.textContent = action.map(id => ctx.view.labels[id]).join(' + ')
    button.onclick = () => ctx.propose(action)
    ctx.root.replaceChildren(button)
  },
  update(ctx) {
    ctx.root.title = ctx.picks.map(id => ctx.view.labels[id]).join(' + ')
  }
}
```

该接口只面向座位会话。扩展接收当前席位 `PlayerView` 的副本和草稿，不获得会话句柄、后台世界、密钥、真值、终局战报或提交函数。每次换席、换轮重新挂载，组件内状态只做表现。宿主按合法动作多重集验证提案，保留最终提交和服务器复核。独立 iframe 使用 MessageChannel，禁止父页面 DOM 访问与远程脚本加载。只安装来源可信的本地代码。公网沙箱关闭自定义脚本，脚本缺失或失败时仍可用宿主阅读和提交。

作者可用已有的开源 inkjs 编译工具 `megumi_studio/web/ink-scenes.mjs` 将 `opening_<seat>` 和 `round_<n>` 线性段落生成 YAML。Ink 不持有局内状态，分支选择与信道抽样归属同一座位会话。示例见 [九席疑案](COUNCIL_1627.md)。

### 可选条件信道

```yaml
signal_count: 3
noise: [0.95, 0.9, 1]
theory:
  noise_prior: [0, 0.5, 0.5]
runtime:
  initial_state: {fog: 0}
  channel_modifiers:
    - target: writer
      peer: reader
      layer: out
      when: {fog: 1}
      fidelity_scale: 0.3
      weights: [0, 0.5, 0.5]
```

`noise_prior` 与全局显式三矩阵互斥。给定概率向量 r，保留系数 p 的第 i 行为 p·eᵢ + (1−p)·r。边上的显式矩阵优先。未给 r 时沿用原对称误读分布。

每个条件使用上一步已结算状态，第一步读初值。out、base 的 target 为发送者，in 为接收者，peer 可选。多条匹配按声明顺序依次应用。对角概率乘以 `fidelity_scale`，释放的质量按排除原符号后的相对权重分摊，缺省均分。权重向量与符号数等长且至少两项为正。条件不改发现率、⊥ 概率、意图、花费或随机坐标。受扰不保证一定误读。观察者无权看到条件字段时不会收到相应调制参数。自定义信道钩子和声明式调制互斥。

## 同场、私谈与回信

`runtime.social` 可省略。以下片段引用世界中已声明的席位、动作和可见字段。

```yaml
runtime:
  social:
    positions: {host: room_host, guest: room_guest, witness: room_witness}
    meetings:
      consult: {require: [guest], private: true}
    requests:
      consult: {sender: guest, within: 2, answers: [1], partial: [0]}
```

- `positions` 授权登记席位在同地点相互看见。以步初位置为准。本人须能看见自己的位置字段。未登记者不会出现在名单中，也不参与在场门禁。不要把需要隐身的旁听者登记为公开在场人。
- `require` 要求指定人在场。`private` 额外要求无其他公开在场人。位置条件与预算、时间等门禁取交集。秘密旁听、传递范围与失真仍由信道设置，独处不保证通信绝对保密。
- 只在本席记忆窗口内追踪每类最近一次发出的要求。`within` 按物理步计，从下一步起算。仅指定发件人后续送达的符号算回应，接触痕迹不算。等待期间不重复发送。逾期可重发。为防普通通信被误当回执，建议单独分配回复符号。回信口径不保证事实已经兑现。
- `stage.presentation.immersive: true` 默认从剧场开局，单项计划也要确认。见闻簿与回复筛选只改变阅读状态。人物立绘用 `faces`，徽章用 `badges`。挂载同一世界的不同视图不会重置当步草稿。
