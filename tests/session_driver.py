"""Drive real S1 human turns and observe the SDK results in Studio integration tests."""
from megumi import World
from megumi.policies.seats import HumanSeat
from megumi.kernel.plans import PlanSpace
from megumi_studio.registry import folder_for


class SessionDriver:
    def __init__(self, path, role, evaluate):
        self.world = World.load(folder_for(path))
        self.bindings = self.world.bindings
        if not evaluate:
            from dataclasses import replace
            self.bindings = self.bindings.replace(objective=None, preference=None)
            self.world = replace(self.world, bindings=self.bindings)
        self.digest = self.world.config_hash
        self.actor = tuple(self.world.rules.actors).index(role)
        self.role = role

    def reset(self, seed=20261215):
        self.game = self.world.session(seed, seats={self.role: HumanSeat()})
        self._advance()

    def _advance(self, **kwargs):
        self.menu = ()
        obs = {}
        for event in self.game.events(auto=True, **kwargs):
            if event["event"] == "waiting":
                obs = event["info"]
                self.menu = (PlanSpace.restore(event["plan_space"]) if "plan_space" in event
                             else tuple(map(tuple, event["legal"])))
        return obs

    def legal_actions(self):
        return self.menu

    def next_actions(self, picks):
        if isinstance(self.menu, PlanSpace):
            return self.menu.extend(picks)
        from collections import Counter
        return tuple(action for action in self.bindings.actions
                     if any(Counter((*picks, action)) <= Counter(row) for row in self.menu))

    def step(self, action):
        ids = (action,) if isinstance(action, str) else tuple(action)
        if ids not in self.menu:
            raise ValueError("action outside legal menu")
        obs = self._advance(actions={self.actor: ids})
        done = self.game.state == "FINISHED"
        objective = self.bindings.objective
        result = objective(self.game.line.history, self.actor) if objective else ()
        info = {}
        if done and objective:
            info["private_payoff"] = self.game.private_payoff(self.actor, self.game.line.history)
        return obs, result if done else (0.,)*len(result), done, False, info

    def replay(self):
        return self.game.report(self.world.id, self.digest)["bundle"]

    def close(self):
        self.game.control("abort")


def make(path, role, evaluate=True):
    return SessionDriver(path, role, evaluate)
