import pytest

from mas_project.agents import HelperAgent
from mas_project.messages import ASSIGN, DONE
from mas_project.tasks import Task

DISPATCHER = 0


def task(i, cost):
    return Task(i, "matrix", cost, 50)


def test_does_one_task_reports_done_and_stays_idle(model):
    h = HelperAgent(model, capacity=4)
    model.mailbox.send(DISPATCHER, h.unique_id, ASSIGN, [task(1, 6)])
    for _ in range(3):
        model.step()
    done = [m for m in model.mailbox.receive(DISPATCHER) if m.performative == DONE]
    assert [t.id for t in h.done] == [1] and len(done) == 1 and done[0].content == 6
    assert h.idle and h in model.agents


def test_second_task_while_busy_is_an_error(model):
    h = HelperAgent(model, capacity=4)
    h.queue = [task(1, 6)]
    model.mailbox.send(DISPATCHER, h.unique_id, ASSIGN, [task(2, 3)])
    model.steps += 1
    with pytest.raises(ValueError):
        h.step()
