import mesa
import pytest
from cryptography.fernet import Fernet

from mas_project.messages import Mailbox


class FakeModel(mesa.Model):
    """Just the attributes the agents read from the model, nothing else."""

    def __init__(self):
        super().__init__(rng=1)
        self.deadline_steps = 3
        self.cfp_timeout = 2
        self.strategy = "cfp"
        self.repeat_cfp = False
        self.max_helpers = None
        self.helper_power = None
        self.processors = []
        self.queue_requests = 0
        self.dispatcher_id = 0
        self.helper_ops = 8
        self.helper_capacity = 4
        self.helpers = []
        self.key = Fernet.generate_key()
        self.mailbox = Mailbox(lambda: self.steps)
        self.events = []

    def log(self, agent, text):
        self.events.append((self.steps, agent.name, text))

    def step(self):
        self.agents.do("step")


@pytest.fixture
def model():
    return FakeModel()