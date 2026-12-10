"""ProcessorAgent and HelperAgent: the agents that do the work.

A processor executes `capacity` ops per step and accepts work it can finish within `deadline_steps`,
so its limit is capacity x deadline_steps. Work beyond the limit is reported to the dispatcher.
A helper takes a fixed, small number of ops once, then removes itself.

Needs from the model: mailbox, dispatcher_id, deadline_steps, key, log(agent, text).
"""
import mesa

from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, CFP, DONE, OVERLOAD, PROPOSE, REFUSE, REJECT_PROPOSAL, REPORT_OK
from mas_project.messages import Message
from mas_project.tasks import Task, ops
from mas_project.work import execute



class WorkerAgent(mesa.Agent):
    """An agent with a queue of tasks; executes `capacity` ops per step."""
    role = "Worker"

    def __init__(self, model: mesa.Model, capacity: int):
        super().__init__(model)
        self.name = f"{self.role} {self.unique_id}"
        self.capacity = capacity      # ops executed per step
        self.queue: list[Task] = []   # accepted, not finished; queue[0] is in progress
        self.done: list[Task] = []
        self.progress = 0             # ops already spent on queue[0]

    @property
    def queued_ops(self) -> int:
        return ops(self.queue) - self.progress

    def status(self) -> str:
        return (f"{self.capacity} op/step, queue {len(self.queue)} tasks ({self.queued_ops} op), "
                f"done {len(self.done)} tasks ({ops(self.done)} op)")

    def work(self) -> None:
        """Spend up to `capacity` ops on the queue, front first; a task runs for real when its last op is spent."""
        budget = self.capacity
        while self.queue and budget:
            task = self.queue[0]
            spent = min(task.cost - self.progress, budget)
            self.progress += spent
            budget -= spent
            if self.progress == task.cost:
                self.queue.pop(0)
                self.progress = 0
                self.done.append(task)
                self.model.log(self, f"T{task.id} done: {execute(task, self.model.key)}")


class ProcessorAgent(WorkerAgent):
    role = "Processor"
    excess_ops = 0  # ops it could not keep from the initial assignment (sent as OVERLOAD)

    @property
    def limit(self) -> int:
        """Ops it may hold: what it can finish within the deadline."""
        return self.capacity * self.model.deadline_steps

    @property
    def remaining(self) -> int:
        return self.limit - self.queued_ops

    def step(self) -> None:
        for msg in self.model.mailbox.receive(self.unique_id):
            self.handle(msg)
        if self.model.strategy == "queue" and self.model.steps >= 2:
            self.pull()
        self.work()

    def pull(self) -> None:
        """Queue strategy: take tasks from the front of the shared queue while the next one fits."""
        taken = []
        queue = self.model.shared_queue
        while queue and queue[0].cost <= self.remaining:
            task = queue.pop(0)
            self.queue.append(task)
            taken.append(task)
        if taken:
            self.model.log(self, f"took {len(taken)} tasks ({ops(taken)} op) from the shared queue, "
                                 f"queue {self.queued_ops}/{self.limit} op")

    def handle(self, msg: Message) -> None:
        if msg.performative == ASSIGN:
            self.on_assign(msg.content)
        elif msg.performative == CFP:
            self.on_cfp(msg)
        elif msg.performative == ACCEPT_PROPOSAL:
            self.queue.extend(msg.content)
            self.model.log(self, f"took {len(msg.content)} extra tasks ({ops(msg.content)} op), "
                                 f"queue {self.queued_ops}/{self.limit} op")
        elif msg.performative == REJECT_PROPOSAL:
            self.model.log(self, "offer not needed")

    def on_assign(self, tasks: list[Task]) -> None:
        """Keep every task that still fits, in order; report the rest."""
        excess = []
        for task in tasks:
            if task.cost <= self.remaining:
                self.queue.append(task)
            else:
                excess.append(task)
        self.model.log(self, f"got {len(tasks)} tasks, kept {self.queued_ops}/{self.limit} op")
        self.excess_ops = ops(excess)
        if excess:
            self.model.log(self, f"OVERLOADED by {ops(excess)} op")
            self.model.mailbox.send(self.unique_id, self.model.dispatcher_id, OVERLOAD, excess)
        else:
            self.model.mailbox.send(self.unique_id, self.model.dispatcher_id, REPORT_OK)

    def on_cfp(self, msg: Message) -> None:
        if self.remaining > 0:
            self.model.log(self, f"CFP for {msg.content} op -> PROPOSE {self.remaining} op")
            self.model.mailbox.send(self.unique_id, msg.sender, PROPOSE, self.remaining, msg.conversation_id)
        else:
            self.model.log(self, f"CFP for {msg.content} op -> REFUSE, full")
            self.model.mailbox.send(self.unique_id, msg.sender, REFUSE, None, msg.conversation_id)


class HelperAgent(WorkerAgent):
    """Takes part of one processor's excess: at most max_ops in total. Reports DONE, then removes itself."""
    role = "Helper"

    def __init__(self, model: mesa.Model, capacity: int, max_ops: int, assists: int):
        super().__init__(model, capacity)
        self.name = f"Helper {len(model.helpers) + 1}"  # numbered from 1, not by Mesa's unique_id
        self.max_ops = max_ops
        self.assists = assists  # id of the processor it helps
        self.model.log(self, f"created to help Processor {assists}, can do {max_ops} op")

    def step(self) -> None:
        for msg in self.model.mailbox.receive(self.unique_id):
            if msg.performative == ASSIGN:
                self.queue.extend(msg.content)
                self.model.log(self, f"took {len(msg.content)} tasks ({self.queued_ops}/{self.max_ops} op)")
        self.work()
        if self.done and not self.queue:
            self.model.log(self, f"finished {ops(self.done)} op, removing itself")
            self.model.mailbox.send(self.unique_id, self.model.dispatcher_id, DONE, ops(self.done))
            self.remove()
