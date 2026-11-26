"""LoadBalancingModel: creates the agents, runs them step by step and keeps the event log.

Run (or debug) a whole simulation from the repo root:  uv run python -m mas_project.model
"""
import mesa
from cryptography.fernet import Fernet

from mas_project.agents import ProcessorAgent
from mas_project.dataset import Document, load_documents
from mas_project.distributor import DistributorAgent
from mas_project.messages import Mailbox
from mas_project.tasks import make_workload


class LoadBalancingModel(mesa.Model):
    def __init__(self, n_processors: int = 6, n_tasks: int = 30, min_capacity: int = 3, max_capacity: int = 10,
                 deadline_steps: int = 3, cfp_timeout: int = 2, strategy: str = "cfp_helpers",
                 seed: int | None = None, documents: list[Document] | None = None):
        super().__init__(rng=seed)
        if cfp_timeout < 2:
            raise ValueError("cfp_timeout must be >= 2: a reply to a CFP arrives 2 steps after it is sent")
        self.deadline_steps = deadline_steps
        self.cfp_timeout = cfp_timeout
        self.strategy = strategy
        self.key = Fernet.generate_key()
        self.mailbox = Mailbox(lambda: self.steps)
        self.events: list[tuple[int, str, str]] = []

        self.workload = make_workload(n_tasks, self.random, documents if documents is not None else load_documents())
        self.processors = [ProcessorAgent(self, self.random.randint(min_capacity, max_capacity))
                           for _ in range(n_processors)]
        self.distributor = DistributorAgent(self, self.workload, [p.unique_id for p in self.processors])
        self.distributor_id = self.distributor.unique_id

    def log(self, agent: mesa.Agent, text: str) -> None:
        self.events.append((self.steps, agent.name, text))

    def step(self) -> None:
        self.distributor.step()
        self.agents_by_type[ProcessorAgent].shuffle_do("step")
        self.running = sum(len(p.done) for p in self.processors) < len(self.workload)


if __name__ == "__main__":
    model = LoadBalancingModel(seed=7)
    shown = 0
    while model.running and model.steps < 200:  # 200: safety stop in case of a bug
        model.step()
        for step, who, text in model.events[shown:]:
            print(f"{step:>3}  {who:<12} {text}")
        shown = len(model.events)
    print(f"finished after {model.steps} steps")