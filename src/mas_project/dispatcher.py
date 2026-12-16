"""DispatcherAgent: fixes the overloads left by the random split.

The excess reported by overloaded processors goes into `model.task_queue`. While the queue is not empty the dispatcher
runs CFP rounds back to back: ask every processor for room, wait for the replies (at most cfp_timeout steps), give the
biggest tasks to the proposers. In "cfp_helpers" what no processor could take goes to helpers: one task each,
an idle helper first, a new one while fewer than max_helpers exist. In "cfp" it just stays in the queue.
With "random" nothing is moved: the excess goes straight back.

Needs from the model: mailbox, cfp_timeout, strategy, task_queue, max_helpers, helper_capacity, helpers, steps, log(agent, text).
"""
from dataclasses import dataclass, field

import mesa

from mas_project.agents import HelperAgent
from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, CFP, DONE, OVERLOAD, PROPOSE, REFUSE, REJECT_PROPOSAL, Message
from mas_project.tasks import Task, ops


@dataclass
class Round:
    """One open CFP round."""
    id: int                  # sent as conversation_id, so late replies can be recognised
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


class DispatcherAgent(mesa.Agent):
    def __init__(self, model: mesa.Model, processor_ids: list[int]):
        super().__init__(model)
        self.name = "Dispatcher"
        self.processor_ids = list(processor_ids)
        self.round: Round | None = None
        self.rounds = 0
        self.idle_helpers: list[int] = []  # ids of helpers that reported DONE, oldest first
        self.redistributed_ops = 0  # ops moved to other processors
        self.helper_ops = 0  # ops given to helpers

    def step(self) -> None:
        for msg in self.model.mailbox.receive(self.unique_id):
            self.handle(msg)
        if self.round and (not self.round.waiting or self.model.steps >= self.round.deadline):
            self.close_round()
        if self.round is None and self.model.task_queue:
            self.open_round()

    def handle(self, msg: Message) -> None:
        if msg.performative == OVERLOAD:
            if self.model.strategy == "random":
                self.give_back(msg.sender, msg.content)  # baseline: no balancing at all
            else:
                self.model.task_queue.extend(msg.content)
        elif msg.performative == DONE:
            self.idle_helpers.append(msg.sender)
            self.model.log(self, f"Helper {msg.sender} finished {msg.content} op, free again")
        elif msg.performative in (PROPOSE, REFUSE):
            r = self.round
            if r is None or msg.conversation_id != r.id or msg.sender not in r.waiting:
                self.model.log(self, f"late reply from Processor {msg.sender} ignored")
                return
            r.waiting.discard(msg.sender)
            if msg.performative == PROPOSE:
                r.offers[msg.sender] = msg.content

    def open_round(self) -> None:
        """Ask every processor whether it has room for the queued tasks."""
        self.rounds += 1
        queue = self.model.task_queue
        self.round = Round(self.rounds, set(self.processor_ids), self.model.steps + self.model.cfp_timeout)
        self.model.log(self, f"round {self.rounds}: {ops(queue)} op ({len(queue)} tasks) in the queue, "
                             f"CFP to {len(self.processor_ids)} processors")
        for pid in self.processor_ids:
            self.model.mailbox.send(self.unique_id, pid, CFP, ops(queue), self.rounds)

    def close_round(self) -> None:
        r, self.round = self.round, None
        batches, leftover = allocate(self.model.task_queue, r.offers)
        for pid in r.offers:
            if pid in batches:
                self.redistributed_ops += ops(batches[pid])
                self.model.log(self, f"round {r.id}: {ops(batches[pid])} op -> Processor {pid}")
                self.model.mailbox.send(self.unique_id, pid, ACCEPT_PROPOSAL, batches[pid], r.id)
            else:
                self.model.mailbox.send(self.unique_id, pid, REJECT_PROPOSAL, None, r.id)
        self.model.task_queue[:] = leftover
        if self.model.strategy == "cfp_helpers":
            self.assign_to_helpers()

    def assign_to_helpers(self) -> None:
        """Queued tasks no processor could take, biggest first, one per helper: an idle one, else a new one while the limit allows."""
        for task in list(self.model.task_queue):
            if self.idle_helpers:
                helper_id = self.idle_helpers.pop(0)
            elif len(self.model.helpers) < self.model.max_helpers:
                helper = HelperAgent(self.model, self.model.helper_capacity)
                self.model.helpers.append(helper)
                helper_id = helper.unique_id
            else:
                return
            self.model.task_queue.remove(task)
            self.helper_ops += task.cost
            self.model.log(self, f"no room at the processors: T{task.id} ({task.cost} op) -> Helper {helper_id}")
            self.model.mailbox.send(self.unique_id, helper_id, ASSIGN, [task])

    def give_back(self, processor_id: int, tasks: list[Task]) -> None:
        """Strategy random: the overloaded processor keeps its excess as a backlog past its limit."""
        self.model.log(self, f"no balancing: Processor {processor_id} keeps {ops(tasks)} op as backlog")
        self.model.mailbox.send(self.unique_id, processor_id, ACCEPT_PROPOSAL, tasks)

    def status(self) -> str:
        return (f"{self.rounds} rounds, queue {len(self.model.task_queue)} tasks ({ops(self.model.task_queue)} op), "
                f"moved {self.redistributed_ops} op to processors, "
                f"{self.helper_ops} op to {len(self.model.helpers)} helpers")
