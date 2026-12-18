# 同步广播演示 · 盲选齐出

一个不替换默认首页 `saekano_shuraba` 的只读演示模板，用来直观对照「同时多动作 + 动作广播」的写法。

| 机制 | 在本模板里的位置 |
|---|---|
| 同阶段盲选齐出 | `manifest.json` → `engine.events.simultaneous: true`，`hooks.py:demo_bundles` |
| 预算内多动作组合 | `scenario.yaml` 的 `actions[].cost`，`hooks.py` 的 `("whisper","encrypt")` |
| 互斥 / 动态可行域 | `events.mutex`、`hooks.py:demo_feasible`（读 `W_t.state.cooldown`） |
| `private` / `broadcast` / `group` / `ambient` | `events.scopes` 与 `events.groups` |
| 延迟泄漏 `ScheduleEffect` | `hooks.py:demo_resolver`（广播后两期触发 `StatePatch`） |
| 局内加密 `AttachIntervention` | `events.interventions.noiseless_out` + `hooks.py:demo_resolver` |
| 二阶回执开关 | `events.receipt_visible` + `hooks.py:demo_visibility` 的 `receipt_on` 黑板开关 |
| 非对称节奏 | `hooks.py:demo_active`（旁观者只在奇数期行动） |

克隆成自己的本地 Mod：在 Mod 库选择本模板 → 克隆 → 打开目录编辑 → 热重载 → 世界体检开启契约检查 → 体验 (Play)。
完整字段字典、钩子契约卡与排错表见 `docs/MOD_DEV_GUIDE.md`。
