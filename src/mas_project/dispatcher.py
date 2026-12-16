"""DispatcherAgent: fixes the overloads left by the random split.

One round covers every overload known at that moment: send a CFP to the other processors, wait for replies (at most cfp_timeout steps),
give the excess to the proposers. What nobody could take goes to new HelperAgents ("cfp_helpers")
or back to the overloaded processor as a backlog ("cfp"). "cfp_helpers" is the method of the assignment.
Optional, off by default (repeat_cfp=True): with "cfp" a processor that still holds a backlog sends a new OVERLOAD
(MAS09: "the manager can wait until a busy potential contractor is free"). With "random" nothing is moved.

Needs from the model: mailbox, cfp_timeout, strategy, helper_ops, helper_capacity, helpers, steps, log(agent, text).
"""
import math
from dataclasses import dataclass, field

import mesa

from mas_project.agents import HelperAgent
from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, BACKLOG, CFP, DONE, OVERLOAD, PROPOSE, REFUSE, REJECT_PROPOSAL, Message
from mas_project.tasks import Task, ops

@dataclass
class Round:
    """One open CFP round."""
    id: int                  # sent as conversation_id, so late replies can be recognised
    overloads: dict[int, list[Task]]  # overloaded processor id -> its excess
    waiting: set[int]        # processors that haven't replied yet
    deadline: int            # step at which we stop waiting
    offers: dict[int, int] = field(default_factory=dict)  # processor id -> free ops it offered


def allocate(tasks: list[Task], offers: dict[int, int]) -> tuple[dict[int, list[Task]], list[Task]]:
    """Biggest task first, to the proposer with the most room left.
    Returns (tasks per proposer, only proposers that got something) and the leftover tasks."""
    room = dict(offers)
    batches: dict[int, list[Task]] = {}
    leftover = []
    for task in sorted(tasks, key=lambda t: t.cost, reverse=True):
        best = max(room, key=room.get, default=None)
        if best is not None and room[best] >= task.cost:
            batches.setdefault(best, []).append(task)
            room[best] -= task.cost
        else:
            leftover.append(task)
    return batches, leftover


def pack(tasks: list[Task], size: int) -> list[list[Task]]:
    """Split tasks into groups of at most `size` ops (one per helper): biggest first, into the first group with room."""
    groups: list[list[Task]] = []
    for task in sorted(tasks, key=lambda t: t.cost, reverse=True):
        for group in groups:
            if ops(group) + task.cost <= size:
                group.append(task)
                break
        else:
            groups.append([task])
    return groups


class DispatcherAgent(mesa.Agent):
    def __init__(self, model: mesa.Model, processor_ids: list[int]):
        super().__init__(model)
        self.name = "Dispatcher"
        self.processor_ids = list(processor_ids)
        self.pending_overloads: dict[int, list[Task]] = {}  # processor id -> excess waiting for a round
        self.round: Round | None = None
        self.rounds = 0
        self.redistributed_ops = 0  # ops moved to other processors
        self.helper_ops = 0  # ops given to helpers

    def step(self) -> None:
        for msg in self.model.mailbox.receive(self.unique_id):
            self.handle(msg)
        if self.round and (not self.round.waiting or self.model.steps >= self.round.deadline):
            self.close_round()
        if self.round is None and self.pending_overloads:
            self.open_round()

    def handle(self, msg: Message) -> None:
        if msg.performative == OVERLOAD:
            if self.model.strategy == "random":
                self.give_back(msg.sender, msg.content)  # baseline: no balancing at all
            else:
                self.pending_overloads.setdefault(msg.sender, []).extend(msg.content)
        elif msg.performative == DONE:
            name = next(h.name for h in self.model.helpers if h.unique_id == msg.sender)
            self.model.log(self, f"{name} finished {msg.content} op")
        elif msg.performative in (PROPOSE, REFUSE):
            r = self.round
            if r is None or msg.conversation_id != r.id or msg.sender not in r.waiting:
                self.model.log(self, f"late reply from Processor {msg.sender} ignored")
                return
            r.waiting.discard(msg.sender)
            if msg.performative == PROPOSE:
                r.offers[msg.sender] = msg.content

    def open_round(self) -> None:
        """One CFP for all the overloads known now, sent to the processors that are not overloaded."""
        self.rounds += 1
        overloads, self.pending_overloads = self.pending_overloads, {}
        total = sum(ops(tasks) for tasks in overloads.values())
        others = [pid for pid in self.processor_ids if pid not in overloads]
        self.round = Round(self.rounds, overloads, set(others), self.model.steps + self.model.cfp_timeout)
        self.model.log(self, f"round {self.rounds}: {total} op too many on {len(overloads)} processors, "
                             f"CFP to {len(others)} processors")
        for pid in others:
            self.model.mailbox.send(self.unique_id, pid, CFP, total, self.rounds)

    def close_round(self) -> None:
        r, self.round = self.round, None
        batches, leftover = allocate([t for tasks in r.overloads.values() for t in tasks], r.offers)
        for pid in r.offers:
            if pid in batches:
                self.redistributed_ops += ops(batches[pid])
                self.model.log(self, f"round {r.id}: {ops(batches[pid])} op -> Processor {pid}")
                self.model.mailbox.send(self.unique_id, pid, ACCEPT_PROPOSAL, batches[pid], r.id)
            else:
                self.model.mailbox.send(self.unique_id, pid, REJECT_PROPOSAL, None, r.id)
        rests = {pid: [t for t in tasks if t in leftover] for pid, tasks in r.overloads.items()}
        for pid, rest in rests.items():
            if rest and self.model.strategy == "cfp_helpers":
                self.create_helpers(pid, rest)
            elif rest:
                self.give_back(pid, rest)

    def create_helpers(self, processor_id: int, tasks: list[Task]) -> None:
        """Create enough helpers to cover tasks that no processor has room for.

        Optional limits (benchmark, not in the assignment): with model.max_helpers, at most that many helpers may exist
        at the same time and the tasks that do not fit stay with the processor as a backlog; with model.helper_power,
        a helper works helper_power x the speed of the processor it helps instead of the fixed helper_capacity."""
        groups = pack(tasks, self.model.helper_ops)
        rest: list[Task] = []
        if self.model.max_helpers is not None:
            free = max(0, self.model.max_helpers - sum(h in self.model.agents for h in self.model.helpers))
            groups, rest = groups[:free], [t for g in groups[free:] for t in g]
        if self.model.helper_power is None:
            capacity = self.model.helper_capacity
        else:
            helped = next(p for p in self.model.processors if p.unique_id == processor_id)
            capacity = max(1, math.floor(self.model.helper_power * helped.capacity + 0.5))
        if groups:
            given = [t for g in groups for t in g]
            self.helper_ops += ops(given)
            self.model.log(self, f"no room elsewhere: creating {len(groups)} helpers ({capacity} op/step) for "
                                 f"Processor {processor_id} ({ops(given)} op)")
        for group in groups:
            helper = HelperAgent(self.model, capacity, self.model.helper_ops, processor_id)
            self.model.helpers.append(helper)
            self.model.mailbox.send(self.unique_id, helper.unique_id, ASSIGN, group)
        if rest:
            self.model.log(self, f"helper limit {self.model.max_helpers} reached")
            self.give_back(processor_id, rest)

    def give_back(self, processor_id: int, tasks: list[Task]) -> None:
        """Nobody can take these now: the overloaded processor keeps them as a backlog past its limit."""
        self.model.log(self, f"no room elsewhere: Processor {processor_id} keeps {ops(tasks)} op as backlog")
        self.model.mailbox.send(self.unique_id, processor_id, BACKLOG, tasks)

    def status(self) -> str:
        return (f"{self.rounds} rounds, moved {self.redistributed_ops} op to processors, "
                f"{self.helper_ops} op to {len(self.model.helpers)} helpers")
