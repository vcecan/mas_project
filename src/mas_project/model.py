"""LoadBalancingModel: creates the agents, runs them step by step and keeps the event log.

Run (or debug) a whole simulation from the repo root:  uv run python -m mas_project.model
"""
import mesa
from cryptography.fernet import Fernet

from mas_project.agents import HelperAgent, ProcessorAgent
from mas_project.dataset import Document, load_documents
from mas_project.dispatcher import DispatcherAgent
from mas_project.distributor import DistributorAgent
from mas_project.messages import Mailbox
from mas_project.tasks import MAX_TASK_COST, make_workload


class LoadBalancingModel(mesa.Model):
    def __init__(self, n_processors: int = 6, n_tasks: int = 30, min_capacity: int = 3, max_capacity: int = 10,
                 deadline_steps: int = 3, cfp_timeout: int = 2, strategy: str = "cfp_helpers",
                 helper_ops: int = 8, helper_capacity: int = 4,
                 seed: int | None = None, documents: list[Document] | None = None):
        super().__init__(rng=seed)
        if cfp_timeout < 2:
            raise ValueError("cfp_timeout must be >= 2: a reply to a CFP arrives 2 steps after it is sent")
        if min_capacity * deadline_steps < MAX_TASK_COST:
            raise ValueError(f"min_capacity * deadline_steps must be >= {MAX_TASK_COST}, the biggest task")
        if helper_ops < MAX_TASK_COST:
            raise ValueError(f"helper_ops must be >= {MAX_TASK_COST}, the biggest task")
        self.helper_ops = helper_ops            # ops one helper can do in total
        self.helper_capacity = helper_capacity  # ops one helper does per step
        self.helpers: list[HelperAgent] = []    # every helper ever created
        self.deadline_steps = deadline_steps
        self.cfp_timeout = cfp_timeout
        self.strategy = strategy
        self.key = Fernet.generate_key()
        self.mailbox = Mailbox(lambda: self.steps)
        self.events: list[tuple[int, str, str]] = []
        self.task_queue: list = []              # tasks waiting for a processor or helper; the Dispatcher fills it
        self.queue_history: list[int] = []      # len(task_queue) after each step

        self.workload = make_workload(n_tasks, self.random, documents if documents is not None else load_documents())
        self.processors = [ProcessorAgent(self, self.random.randint(min_capacity, max_capacity))
                           for _ in range(n_processors)]
        processor_ids = [p.unique_id for p in self.processors]
        self.distributor = DistributorAgent(self, self.workload, processor_ids)
        self.dispatcher = DispatcherAgent(self, processor_ids)
        self.dispatcher_id = self.dispatcher.unique_id

    def log(self, agent: mesa.Agent, text: str) -> None:
        self.events.append((self.steps, agent.name, text))

    def step(self) -> None:
        self.distributor.step()
        self.dispatcher.step()
        self.agents_by_type[ProcessorAgent].shuffle_do("step")
        if HelperAgent in self.agents_by_type:
            self.agents_by_type[HelperAgent].shuffle_do("step")
        self.queue_history.append(len(self.task_queue))
        self.running = sum(len(w.done) for w in [*self.processors, *self.helpers]) < len(self.workload)


def print_run(model: LoadBalancingModel, max_steps: int = 200) -> None:
    """Run the model; after every step print what happened and the status of every agent."""
    shown = 0
    while model.running and model.steps < max_steps:  # max_steps: safety stop in case of a bug
        model.step()
        print(f"\n===== step {model.steps} =====")
        for _, who, text in model.events[shown:]:
            print(f"{who:<12} {text}")
        shown = len(model.events)
        print("--- status")
        for agent in model.agents:
            print(f"{agent.name:<12} {agent.status()}")
    print(f"\nfinished after {model.steps} steps")
    for agent in [model.distributor, model.dispatcher, *model.processors, *model.helpers]:
        print(f"{agent.name:<12} {agent.status()}")


if __name__ == "__main__":
    print_run(LoadBalancingModel(seed=7))
