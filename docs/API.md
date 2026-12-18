# Studio HTTP 接口

在仓库根目录运行 `python -m uvicorn server.app:app --app-dir studio --host 127.0.0.1`。
浏览器访问 `http://127.0.0.1:8000/docs` 可查请求格式。原科研演示 WSGI 端点仅保留在测试夹具中。

## 执行契约

- 以 `GET /api/templates` 枚举世界，`POST /api/validate` 检查声明，`POST /api/lint` 返回 `wiring` 与实测诊断。
- `/api/seats/start` 和 `/api/seats/advance` 支持完整世界。简明的 `/api/play/*` 是静态世界的单人视图。两者由同一个 Session 结算。
- 批量预览只对二元、静态、无扩展的世界使用向量化。该路径按发送者、接收者、层、轮和轨迹取样。扩展世界用逐局会话，客户端读取 `engine`。坐标和指纹迁移前的精确数值可用 `studio-pre-m3` 标签复核。
- 身份标识包括规则、有效参数、座位顺序与声明式扩展。战报检查配置哈希，物理指纹还覆盖事件、信道轨迹与结算状态。战报和存档应配套使用相同语义版本。
- `local_best_response` 与 `local_cfr_plus` 座位基于公开信道规则下的单步收益，不读取对手隐藏历史。产品教学参考的确定策略搜索另用训练流选解和配对评估，结果不构成全局均衡证书。

## Studio 引擎扩展端点（`studio/server`）

桌面端 FastAPI 另提供引擎语义端点，供自定义 Mod 的钩子与反事实使用（详见 [`MOD_TEMPLATE_GUIDE.md`](MOD_TEMPLATE_GUIDE.md)）：

| 方法 / 路径 | 说明 |
|---|---|
| `POST /api/simulate` | 静态批量返回 SimulationBundle，扩展世界返回 engine 摘要与样本指纹 |
| `POST /api/lint` | 世界体检；`contract_check=true` 时执行引擎守卫，违规定位到 `模块.函数@槽位:t[N]` |
| `POST /api/engine/counterfactual` | 从 `from_step` 起按 `interventions`（do 算子）重放，返回逐人后悔 Δs 与分叉步；无 engine 声明且无干预时返回 422 |
| `GET /api/worlds/ui?template=<id>` | 返回声明式外观（theme/labels/hidden/hud）、自定义 UI 脚本与诊断，服务端不执行脚本 |
| `POST /api/worlds/reload` | 热重载后重扫所有 Mod 的引擎契约与 UI 资源 |

自定义 UI 脚本只在浏览器内 `try/catch` 隔离执行；语法或运行时错误会给出清晰诊断并一键切回默认 `Play` 界面，核心仿真与存档不受影响。

## 产品化端点（沙箱 / 战报 / 遥测 / UI 协议）

`MEGUMI_SANDBOX_MODE=1` 启动服务后：禁止执行 `hooks.py` 与任何 `module:attr`（仅白名单内置默认函数），并对 `max_turns=12`、`max_episodes=64`、`max_solver_iters=200` 与 `request_timeout_s=8` 施加硬上限；越界返回结构化 `400`（超限）或 `403`（外部代码）`detail`，而不是静默降级。`GET /api/health` 回传 `sandbox` 与 `limits`。

| 方法 / 路径 | 说明 |
|---|---|
| `POST /api/replay/export` | 真实跑一局，导出 `ReplayBundle`（world_id、配置哈希、master_seed、干预列表、玩家动作序列）+ `fingerprint` + 上帝视角 `telemetry` |
| `POST /api/replay/import` | 导入 `bundle`，按坐标 CRN 复现整局历史，回传同构 `fingerprint` / `review` / `telemetry` |
| `POST /api/replay/counterfactual` | `at_step` 分叉 + `actions` / `interventions` 覆盖，返回 `TimelineDiff`（ΔU_i、Δs_i、首次分叉回合、观测差异点） |
| `GET /api/ui/schema` | 声明式 UI 协议字典：布局预设、主题键、动作标签、必填字段与 `expected_example` |
| `POST /api/lint` | 增加 `format="llm_fix"` 与 `ui_protocol`；修复包含 `file` / `field_path` / `error_code` / `violated_invariant` / `expected_example` |

遥测为纯只读后处理：`extract_misreading_chains` 给出 `真值 -> out -> base -> in -> 接收者观测` 与 `accurate` / `distorted` / `content_missing(⊥)` / `unobserved(∅)` / `relayed` 标注；`extract_effort_ledger` 按 `action_tags` 汇总资源消耗占比与「内耗占比」。

### M3 score semantics

The preview's focus-edge score measures fidelity against the emitted signal after
a possible sender distortion. Seat utility compares each receiver's observation
against the original action signal, averaging across outgoing events per step.
Neither score treats missing content as zero. Both use the same realized events.
