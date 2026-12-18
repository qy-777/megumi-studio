"""Annotated, safe-by-default scaffolding written into new / cloned Mods.

Nothing here executes at import time and none of the generated hooks are active
by default: ``hooks.example.py`` is inert until a Mod author deliberately
renames it to ``hooks.py`` and declares slots in ``manifest.json.engine``.
Likewise ``ui/index.js`` is only loaded when ``manifest.json.ui.custom = true``
and the file passes the front-end sandbox. The goal is to lower the learning
curve without ever changing default behaviour.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

HOOKS_EXAMPLE = '''\
# MEGUMI Mod 自定义钩子示例（默认不启用）
# 用法：
#   1) 把本文件重命名为 hooks.py；
#   2) 在 manifest.json 里声明要覆盖的槽位，例如：
#      "engine": {
#        "cost":      "hooks:my_cost",
#        "channel":   "hooks:my_channel",
#        "preference":"hooks:my_preference",
#        "interventions": [
#          {"op": "override_discovery", "p": {"0,1": 0.5}, "meta": {"why": "demo"}}
#        ]
#      }
#      }
#   "engine.events" 还能开启同时多动作与广播，例如：
#      "events": {"simultaneous": true, "max_bundle": 2,
#                 "scopes": {"send": "broadcast"}, "receipt_visible": true,
#                 "bundle_policy": "hooks:my_bundles",
#                 "interventions": {"noiseless_out": [{"set": "channel",
#                                    "value": "hooks:my_channel"}]}}
# 所有函数都应保持纯函数：只依赖参数与统一 StepContext，不要读系统时间/网络，
# 不要修改传入参数。返回类型必须与 docs/MOD_DEV_GUIDE.md 的契约卡严格一致，
# 否则世界体检会抛出带 loc=模块.函数@槽位:t[N] 的 ContractViolation。

from megumi.kernel.protocols import (CONTACT, AttachIntervention, InfoSet, ResourceDelta,
                              ResourceVec, ScheduleEffect, StatePatch,
                              VisibilityPlan)
from megumi.kernel.defaults import BudgetFeasible, ScopeVisibility, StandardResolver


def my_cost(a_i, H_t, i, t):
    """cost 槽位：返回非负、维度正确的 ResourceVec（组合总消耗由内核硬校验）。"""
    return ResourceVec((1.0, 1.0))


def my_preference(H_T, i, objective=None):
    """preference 槽位：决策标量 s_i，与多维 objective U_i 解耦。"""
    return 0.0


def my_filter(H_t, i, t):
    """info 槽位：只基于当前及历史合法记录；严禁偷看未来期次。"""
    return InfoSet(observations=(), actor=i, t=t)


def my_channel(u, H_t, a_t, xi_t, i, j, layer, rng):
    """channel 槽位：每层输出非负且行和为 1 的分布（守卫会检查）。"""
    return {CONTACT: 1.0}


# --- 阶段栅栏槽位（只在 engine 里声明了对应键时才被调用） -------------------

def my_active(ctx):
    """active_actors 槽位：返回本期可行动主体集合，实现非对称节奏。"""
    return frozenset(ctx.bindings.actors)


def my_feasible(ctx, actor):
    """feasible 槽位：动态可行域 A_i(W_t, H_t, b_it)，可读冷却等黑板状态。"""
    return BudgetFeasible()(ctx, actor)


def my_bundles(I_it, legal_mask, ctx):
    """bundle_policy：键必须来自 ctx.legal_bundles，输出行和为 1。"""
    bundles = list(ctx.get("legal_bundles") or [()]) or [()]
    return {bundles[ctx.t % len(bundles)]: 1.0}


def my_resolver(events, ctx):
    """resolver：唯一副作用来源，只能返回 5 种封闭 Effect。

    下面演示延迟泄漏与局内 do() 挂载；默认结算保持经典零回归。
    """
    out = list(StandardResolver()(events, ctx))
    library = ctx.bindings.meta.get("intervention_library", {})
    for ev in events:
        if ev.action_id == "send":
            out.append(ScheduleEffect(trigger_t=ctx.t + 2,
                                      effect=StatePatch({"leaked_at": ctx.t + 2})))
    for op in library.get("noiseless_out", ()):
        out.append(AttachIntervention(op, ctx.t + 1, ctx.t + 2, "noiseless_out"))
    return tuple(out)


def my_visibility(events, ctx):
    """visibility 槽位：动态可见度；receipts 是二阶回执，绝不改 y_ij。"""
    return ScopeVisibility()(events, ctx)
'''

UI_MANIFEST_EXAMPLE = '''\
{
  "custom": false,
  "entry": "index.js",
  "theme": {
    "accent": "#137766",
    "font": "system-ui",
    "background": "#f5f6f2"
  },
  "labels": {
    "inbox": "我的收件箱",
    "moves": "本轮可做的事"
  },
  "hidden": [],
  "hud": ["score", "reserve"]
}
'''

UI_INDEX_EXAMPLE = '''\
// MEGUMI 可选自定义 Play 组件示例（默认不启用）。
// 启用：把同目录 manifest.json 的 "custom" 改为 true，并热重载。
// 契约：全局注册 window.MegumiUI = { mount(ctx), unmount() }。
// ctx 由主程序注入，包含：
//   round, rounds, done, phase, actor, resources, inbox, actions,
//   submit(actionId), useDefault(reason), history, replay, labels(u, actor)
// 组件只能用 DOM API 渲染到 ctx.root；严禁访问 window.pywebview 等私有桥接。
(function () {
  "use strict";
  window.MegumiUI = {
    mount: function (ctx) {
      var root = ctx.root;
      var h = document.createElement('h2');
      h.textContent = '自定义界面 · 第 ' + ctx.round + '/' + ctx.rounds + ' 轮';
      var btn = document.createElement('button');
      btn.textContent = '使用默认界面';
      btn.onclick = function () { ctx.useDefault('作者选择'); };
      root.appendChild(h);
      root.appendChild(btn);
    },
    unmount: function () {}
  };
})();
'''

README_EXAMPLE = '''\
# 本地 Mod 扩展说明

- `hooks.example.py`：重命名为 `hooks.py` 并在 `manifest.json.engine` 声明后生效。
  默认不执行任何自定义逻辑，行为与官方模板一致。
- `ui/`：可选自定义 Play 界面。把 `ui/manifest.json` 的 `custom` 改为 `true`
  并热重载即可启用；`theme`/`labels`/`hidden`/`hud` 是无代码的声明式外观配置。
- 修改后点「热重载 Mod 列表」，再到「世界体检」开启契约检查确认无违规。
- 零源码依赖的完整字段字典、钩子契约卡与体检排错表见 `docs/MOD_DEV_GUIDE.md`；
  自定义 UI 与 `.megumi` 包格式见 `docs/MOD_TEMPLATE_GUIDE.md`。
'''


def ensure_scaffold(folder: str | Path, *, hooks: bool = True,
                    ui: bool = True) -> Dict[str, bool]:
    """Write missing scaffold files into a Mod folder; never overwrite existing.

    Returns a mapping of relative path -> created? for testability.
    """
    root = Path(folder)
    created: Dict[str, bool] = {}
    if hooks:
        target = root / "hooks.example.py"
        created["hooks.example.py"] = not target.exists()
        if not target.exists():
            target.write_text(HOOKS_EXAMPLE, encoding="utf8")
    if ui:
        ui_dir = root / "ui"
        ui_dir.mkdir(parents=True, exist_ok=True)
        for name, body in (("manifest.json", UI_MANIFEST_EXAMPLE),
                           ("index.js", UI_INDEX_EXAMPLE)):
            target = ui_dir / name
            created[f"ui/{name}"] = not target.exists()
            if not target.exists():
                target.write_text(body, encoding="utf8")
    target = root / "README.md"
    created["README.md"] = not target.exists()
    if not target.exists():
        target.write_text(README_EXAMPLE, encoding="utf8")
    return created


__all__ = ["ensure_scaffold", "HOOKS_EXAMPLE", "UI_MANIFEST_EXAMPLE",
           "UI_INDEX_EXAMPLE", "README_EXAMPLE"]
