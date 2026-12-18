# Mod 与模板开发指南

MEGUMI Studio 的“模板（Template）”是开箱即用的声明式预设，“Mod”是可带自定义逻辑与热重载的本地世界扩展。核心关系：**先用声明把世界搭出来，不够表达再挂自定义函数**。本文是权威约定，配套架构见 [`ARCHITECTURE.md`](ARCHITECTURE.md)，引擎语义见 [`ENGINE.md`](ENGINE.md)。

## 1. 目录结构

```
your_world_mod/
├── scenario.yaml           # 世界声明：参与人 / 回合 T / 动作 / 边 / controls（初始余额、资源维度）
├── ui.yaml                 # 展示与调参面板（仅开放安全滑块与中文标签）
├── manifest.json           # name / title / engine 声明 / ui 声明
├── hooks.py                # 可选：自定义泛化函数（成本/增益/信号/过滤/冲击/发现/信道/偏好/策略）
├── ui/                     # 可选：高度自定义游戏界面
│   ├── manifest.json       # 声明式外观 + custom 开关 + entry
│   ├── index.js            # 自定义组件脚本（可选，custom=true 时按需加载）
│   └── style.css           # 可选附加样式
└── README.md               # 玩法、参数含义与实验假设
```

内置只读模板在 `megumi_studio/templates/<world_id>/`；本地可写 Mod 在用户数据目录 `worlds/<world_id>/`。通过 **Mod 库 → 克隆模板** 生成，修改后点 **热重载 Mod 列表** 生效。克隆会自动写入带注释的 `hooks.example.py`（默认不启用）和 `ui/` 示例骨架。

## 2. 四步开发骨架

1. **写声明（scenario.yaml / ui.yaml）**。先写清参与人集合、回合 T、资源向量维度与初始余额 b_i0、各主体动作及基础消耗 c_i、价值信号 V_ij。建议先跑通短回合版本再扩规模。
2. **挂钩子（hooks.py，按需）**。仅当默认参数化函数表达不了机制时才写代码：
   - 特殊汇报扣减 / 越级成本 / 动态结算 → `cost` / `gain`；
   - 特定可见规则（只看近 k 期、角色留痕）→ `info`（信息过滤 Φ_it）；
   - 非对称误读 / 披露吸收 / 多人联动 → `channel` / `discovery`；
   - 区分客观结果 U_i 与主观偏好 s_i → 分别实现 `objective` / `preference`，不要拼成一个标量。
3. **暴露调参项（ui.yaml）**。只把值得在 Tune 滑块调节的参数暴露出来（噪声强度、披露率、预算倍率、阈值），写清中文名称与合理范围，不把内部底层常数全扔给玩家。
4. **体检与试玩**。点热重载，再到“世界体检（开启契约检查）”，确认无违规、无死动作、无非法分布，最后在“体验 (Play)”走一局并复盘。

## 3. 引擎钩子声明（manifest.json.engine）

```json
{
  "name": "my_world",
  "engine": {
    "cost": "hooks:my_cost",
    "channel": "hooks:my_channel",
    "preference": "hooks:my_preference",
    "interventions": [
      {"op": "override_discovery", "p": {"0,1": 0.5}, "meta": {"why": "demo"}}
    ]
  }
}
```

每个槽位可填写：内置短名（`static` / `window` / `symmetric` 等）、`"hooks:<函数名>"`（指向 hooks.py 中的可调用对象）、或 `"module.path:attr"`（延迟导入）。`interventions` 是按顺序组合的 `do()` 算子，可带 `scope`（`t_from` / `t_to` / `actors` / `pairs`）与 `meta`，用于反事实对比。详见 [`ENGINE.md`](ENGINE.md) 的槽位契约。

**类型与量纲**：`cost` / `gain` 返回非负 `ResourceVec`；`channel` 返回非负且行和为 1 的分布；`info` 返回 `InfoSet` 且只基于当前及历史合法记录（严禁偷看未来期次）；`preference` 是决策标量，与多维 `objective` 解耦。运行时契约守卫会检查并把违规定位到 `模块.函数@槽位:t[N]`。

## 4. 可选自定义游戏界面

默认 `Play` 界面零配置可用；不写自定义 UI 时行为与官方模板完全一致。两种扩展方式可单独或组合使用：

### 4.1 声明式外观（无需代码）

`ui/manifest.json`：

```json
{
  "custom": false,
  "theme": {"accent": "#137766", "font": "system-ui", "background": "#f5f6f2"},
  "labels": {"inbox": "线索板", "moves": "本轮可做的事"},
  "hidden": ["resources"],
  "hud": ["score", "reserve"]
}
```

- `theme`：主题色 / 字体 / 背景氛围，作为 CSS 变量注入 Studio 根节点；
- `labels`：重命名默认面板术语（可用键：`inbox` / `moves` / `resources` / `turn` / `feedback` / `roster`）；
- `hidden`：隐藏指定默认面板；
- `hud`：重点指标展示位（最多 6 项）。

### 4.2 自定义 UI 组件（支持代码扩展）

设 `custom: true` 并指定 `entry`（默认 `index.js`）。组件通过全局注册接入：

```js
window.MegumiUI = { mount(ctx){ /* 用 DOM API 渲染到 ctx.root */ }, unmount(){} }
```

`ctx` 标准上下文契约（由 Studio 在每次渲染时刷新）：

| 字段 | 含义 |
| --- | --- |
| `round` / `rounds` / `done` / `phase` | 当前回合与阶段（`lobby`/`match`/`report`） |
| `roles` / `u` | 角色集合与 ui.yaml 解析结果（公开术语） |
| `view` / `inbox` / `resources` / `feedback` | 各主体公开/私有可见状态（当前玩家视图） |
| `actions` | 当前玩家可选行动（含 `legal` / `cost` / `label` / `reason`） |
| `submit(action)` / `start()` | 提交动作 / 开始对局的标准回调 |
| `view` 与 `result` | 历史时间线（逐回合日志）与复盘数据 |
| `describe(v)` / `labels(k)` | 观测符号与动作标签解析 |
| `useDefault()` | 主动切回默认界面 |

组件用 `ctx.submit(actionId)` 提交动作，`ctx.start()` 开局；上下文对象在整个会话中保持稳定，字段随进度刷新，因此可在 `mount` 时安全捕获回调。

**安全与热重载隔离**：服务端只做路径/大小/格式校验，从不执行 UI 脚本；浏览器在隔离作用域内 `new Function` 执行。语法错误或运行时异常会被捕获，显示诊断并自动切回默认 `Play`，不影响核心仿真与存档。点“热重载 Mod 列表”会同步刷新 UI 资源。界面底部提供“切回默认体验界面 / 启用自定义界面”一键开关。

### 4.2.1 排错

- 自定义界面没出现：检查 `ui/manifest.json` 的 `custom` 是否为 `true`、`entry` 是否指向存在的文件，且 `/api/worlds/ui?template=<id>` 返回 `available: true`、`diagnostics: []`。
- 脚本报错：界面顶部 `role=alert` 会显示定位信息；点“切回默认体验界面”恢复。诊断同样出现在 `/api/worlds/ui` 的 `diagnostics` 中。
- 资源过大或路径不合法：`entry` 必须是 `ui/` 下单个文件名，文件 ≤ 120 KB，仅 `.js/.json/.css/.md`。

## 5. 避坑清单

- 别把时间线偷看塞进过滤函数：过滤只能基于当前及历史合法记录。
- 别让同信息集出现不同合法动作却不暴露条件：可用动作受余额影响时，确保状态进入信息集或合法动作掩码。
- 别把概率分布写歪：自定义转移注意非负与归一化，交给契约守卫兜底。
- 别把自定义逻辑写进只读内置模板：先克隆到本地 Mod 再改。
- 自定义 UI 严禁访问 `window.pywebview` 等桌面私有桥接，只能用标准 fetch / DOM 与本文上下文契约。

## 6. 发布与投稿

用 Mod 库的“导出当前配置为 .megumi”打包（含 `ui/` 与资源时一并带上），或按 [`CONTRIBUTING_TEMPLATES.md`](CONTRIBUTING_TEMPLATES.md) 复制到 `megumi_studio/templates/` 发起 PR。导出包大小上限 2 MB，单文件 200 KB；`ui/` 单文件上限 120 KB。

## 7. 自检

```sh
.venv/bin/python -m pytest -q
cd studio/web && npm run build
node check.mjs http://127.0.0.1:8000
```

`check.mjs` 覆盖：Mod 克隆与热重载、自定义 UI 配置/主题/脚本挂载、经标准上下文提交动作、一键回退，以及坏脚本被隔离后默认对局仍可完成。
