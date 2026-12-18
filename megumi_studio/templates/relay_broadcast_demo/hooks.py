"""演示 Mod 的泛函钩子：全部通过统一的 StepContext 读取状态。

这些钩子只在 kernel.py 的五阶段栅栏里被调用：
  demo_active      -> 阶段 2 决定本期可行动主体
  demo_feasible    -> 阶段 2 动态可行域（读 W_t 冷却）
  demo_bundles     -> 阶段 2 盲选动作组合
  demo_resolver    -> 阶段 3 产出 Effect（含延迟泄漏与局内加密）
  demo_visibility  -> 阶段 4 动态可见度与二阶回执开关
  NoiselessOut     -> 局内 AttachIntervention 挂载的 do() 算子
"""
from megumi.kernel.defaults import BudgetFeasible, ScopeVisibility, StandardResolver, SymmetricChannelLayer
from megumi.kernel.protocols import (ABSENT, CONTACT, AttachIntervention, ScheduleEffect,
                              StatePatch, VisibilityPlan)

_BUNDLES = (
    ("whisper", "encrypt"),   # 预算内多动作组合：私信 + 加密
    ("broadcast", "relay"),   # 公开广播 + 氛围转发
    ("encrypt",),
    ("whisper",),
    ("relay",),
    ("idle",),
)


def demo_active(ctx):
    """非对称节奏：旁观者只在奇数期行动（其余期只允许空动作）。"""
    return frozenset(a for a in ctx.bindings.actors if a != 3 or ctx.t % 2 == 1)


def demo_feasible(ctx, actor):
    """A_i(W_t, H_t, b_it)：冷却中的主体只能按兵不动。"""
    mask = BudgetFeasible()(ctx, actor)
    cooldown = ctx.world_state.state.get("cooldown", {})
    if ctx.t < int(cooldown.get(str(actor), -1)):
        return {a: (ok and a == "idle") for a, ok in mask.items()}
    return mask


def demo_bundles(I_it, legal_mask, ctx):
    """盲选齐出：每期由 t 轮转挑一个合法组合，仍是行和为 1 的分布。"""
    allowed = set(ctx.get("legal_bundles") or [()])
    choices = [c for c in _BUNDLES if c in allowed]
    if not choices:
        choices = [()]
    return {choices[ctx.t % len(choices)]: 1.0}


def _scope_of(events, actor, idx):
    for ev in events:
        if ev.actor_id == actor and ev.event_idx == idx:
            return ev.scope
    return "private"


def demo_resolver(events, ctx):
    """动作 -> 效果解耦：默认资源结算 + 延迟泄漏 + 局内加密 + 冷却。"""
    effects = list(StandardResolver()(events, ctx))
    t = ctx.t
    library = ctx.bindings.meta.get("intervention_library", {})
    cooldown = dict(ctx.world_state.state.get("cooldown", {}))
    for ev in events:
        if ev.action_id == "broadcast":
            # 延迟泄漏：两期后自动触发 StatePatch（进入 scheduled 队列）。
            effects.append(ScheduleEffect(trigger_t=t + 2, effect=StatePatch(
                {"leaked_at": t + 2, "leaked_by": ev.actor_id})))
            cooldown[str(ev.actor_id)] = t + 2
        if ev.action_id == "encrypt":
            # 局内加密：把 do(M_out <- I) 挂到 [t+1, t+2]，过期自动失效。
            for op in library.get("noiseless_out", ()):
                effects.append(AttachIntervention(op, t + 1, t + 2, "noiseless_out"))
        if ev.action_id == "relay":
            effects.append(StatePatch({"last_relay": ev.event_id}))
    if cooldown != ctx.world_state.state.get("cooldown", {}):
        effects.append(StatePatch({"cooldown": cooldown}))
    return tuple(effects)


def demo_visibility(events, ctx):
    """动态可见度（可被 W_t 覆写）+ 二阶回执开关，绝不改 y_ij。"""
    plan = ScopeVisibility()(events, ctx)
    receivers = dict(plan.receivers)
    if ctx.world_state.state.get("blackout"):
        receivers = {key: tuple(e for e in idxs
                                if _scope_of(events, key[0], e) != "broadcast")
                     for key, idxs in receivers.items()}
        receivers = {k: v for k, v in receivers.items() if v}
    receipts = plan.receipts if ctx.world_state.state.get("receipt_on", True) else frozenset()
    return VisibilityPlan(receivers=receivers, receipts=receipts)


class NoiselessOut:
    """局内 do() 算子：out 层变成恒等信道，其余层保持原有三层结构。"""

    values = (0, 1)

    def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
        if layer == "out":
            return {CONTACT: 1.0} if u in (CONTACT, ABSENT) else {u: 1.0}
        return SymmetricChannelLayer(values=self.values, accuracy=0.9,
                                     disclosure=0.82).distribution(u, layer)
