from conftest import FakeModel

from mas_project.distributor import DistributorAgent
from mas_project.tasks import Task

P1, P2, P3 = 101, 102, 103


def test_acts_only_in_step_1(model):
    d = DistributorAgent(model, [Task(0, "matrix", 3, 50)], [P1])
    for step in (1, 2, 3):
        model.steps = step
        d.step()
    model.steps = 4
    assert len(model.mailbox.receive(P1)) == 1  # one ASSIGN; everything after it is the dispatcher's job


def test_random_assignment_seeded():
    maps = []
    for _ in range(2):
        model = FakeModel()
        d = DistributorAgent(model, [Task(i, "matrix", 3, 50) for i in range(20)], [P1, P2, P3])
        model.steps = 1
        d.step()
        maps.append({pid: [t.id for t in ts] for pid, ts in d.assigned.items()})
    assert maps[0] == maps[1]
    assert sorted(i for ids in maps[0].values() for i in ids) == list(range(20))  # every task exactly once
