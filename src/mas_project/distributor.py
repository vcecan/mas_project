"""DistributorAgent: hands out all tasks at random, then fixes overloads one at a time.

For each overload: send a CFP to the other processors, wait for replies (at most cfp_timeout steps),
give the excess to the proposers, and hand back what nobody could take.

Needs from the model: mailbox, cfp_timeout, strategy, steps, random, log(agent, text).
"""
from dataclasses import dataclass, field

import mesa

from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, CFP, OVERLOAD, PROPOSE, REFUSE, REJECT_PROPOSAL, Message
from mas_project.tasks import Task, ops

@dataclass
class Round:
    """One open CFP round, for one overloaded processor."""
    id: int                  # sent as conversation_id, so late replies can be recognised
    processor_id: int        # the overloaded processor
    tasks: list[Task]        # its excess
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


class DistributorAgent(mesa.Agent):
    def __init__(self, model: mesa.Model, workload: list[Task], processor_ids: list[int]):
        super().__init__(model)
        self.name = "Distributor"
        self.workload = workload
        self.processor_ids = list(processor_ids)
        self.assigned: dict[int, list[Task]] = {}               # the initial random split
        self.pending_overloads: list[tuple[int, list[Task]]] = []  # waiting for their round, oldest first
        self.round: Round | None = None
        self.rounds = 0
        self.redistributed_ops = 0

    def step(self) -> None:
        if self.model.steps == 1:
            self.assign_randomly()
        for msg in self.model.mailbox.receive(self.unique_id):
            self.handle(msg)
        if self.round and (not self.round.waiting or self.model.steps >= self.round.deadline):
            self.close_round()
        if self.round is None and self.pending_overloads:
            self.open_round(*self.pending_overloads.pop(0))

    def assign_randomly(self) -> None:
        self.assigned = {pid: [] for pid in self.processor_ids}
        for task in self.workload:
            self.assigned[self.random.choice(self.processor_ids)].append(task)
        self.model.log(self, f"assigning {len(self.workload)} tasks ({ops(self.workload)} op) at random")
        for pid, tasks in self.assigned.items():
            self.model.mailbox.send(self.unique_id, pid, ASSIGN, list(tasks))

    def handle(self, msg: Message) -> None:
        if msg.performative == OVERLOAD:
            if self.model.strategy == "random":
                self.give_back(msg.sender, msg.content)  # baseline: no balancing at all
            else:
                self.pending_overloads.append((msg.sender, msg.content))
        elif msg.performative in (PROPOSE, REFUSE):
            r = self.round
            if r is None or msg.conversation_id != r.id or msg.sender not in r.waiting:
                self.model.log(self, f"late reply from Processor {msg.sender} ignored")
                return
            r.waiting.discard(msg.sender)
            if msg.performative == PROPOSE:
                r.offers[msg.sender] = msg.content

    def open_round(self, processor_id: int, tasks: list[Task]) -> None:
        self.rounds += 1
        others = [pid for pid in self.processor_ids if pid != processor_id]
        self.round = Round(self.rounds, processor_id, tasks, set(others), self.model.steps + self.model.cfp_timeout)
        self.model.log(self, f"round {self.rounds}: Processor {processor_id} has {ops(tasks)} op too many, "
                             f"CFP to {len(others)} processors")
        for pid in others:
            self.model.mailbox.send(self.unique_id, pid, CFP, ops(tasks), self.rounds)

    def close_round(self) -> None:
        r, self.round = self.round, None
        batches, leftover = allocate(r.tasks, r.offers)
        for pid in r.offers:
            if pid in batches:
                self.redistributed_ops += ops(batches[pid])
                self.model.log(self, f"round {r.id}: {ops(batches[pid])} op -> Processor {pid}")
                self.model.mailbox.send(self.unique_id, pid, ACCEPT_PROPOSAL, batches[pid], r.id)
            else:
                self.model.mailbox.send(self.unique_id, pid, REJECT_PROPOSAL, None, r.id)
        if leftover:
            self.give_back(r.processor_id, leftover)

    def give_back(self, processor_id: int, tasks: list[Task]) -> None:
        """Nobody can take these: the overloaded processor keeps them as a backlog past its limit."""
        self.model.log(self, f"no room elsewhere: Processor {processor_id} keeps {ops(tasks)} op as backlog")
        self.model.mailbox.send(self.unique_id, processor_id, ACCEPT_PROPOSAL, tasks)