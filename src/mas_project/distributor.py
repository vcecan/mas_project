"""DistributorAgent: hands out all tasks at random (or, with the "queue" strategy, puts them in one shared queue). Fixing the overloads is the DispatcherAgent's job.

Needs from the model: mailbox, steps, random, log(agent, text).
"""
import mesa

from mas_project.messages import ASSIGN
from mas_project.tasks import Task, ops


class DistributorAgent(mesa.Agent):
    def __init__(self, model: mesa.Model, workload: list[Task], processor_ids: list[int]):
        super().__init__(model)
        self.name = "Distributor"
        self.workload = workload
        self.processor_ids = list(processor_ids)
        self.assigned: dict[int, list[Task]] = {}  # the initial random split

    def step(self) -> None:
        if self.model.steps == 1 and self.model.strategy == "queue":
            self.model.shared_queue.extend(self.workload)
            self.model.log(self, f"put {len(self.workload)} tasks ({ops(self.workload)} op) in the shared queue")
        elif self.model.steps == 1:
            self.assign_randomly()

    def status(self) -> str:
        if self.model.strategy == "queue":
            return f"shared queue: {len(self.model.shared_queue)} tasks left"
        return f"assigned {sum(len(t) for t in self.assigned.values())} tasks"

    def assign_randomly(self) -> None:
        self.assigned = {pid: [] for pid in self.processor_ids}
        for task in self.workload:
            self.assigned[self.random.choice(self.processor_ids)].append(task)
        self.model.log(self, f"assigning {len(self.workload)} tasks ({ops(self.workload)} op) at random")
        for pid, tasks in self.assigned.items():
            self.model.mailbox.send(self.unique_id, pid, ASSIGN, list(tasks))
