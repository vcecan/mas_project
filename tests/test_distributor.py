from conftest import FakeModel

from mas_project.distributor import DistributorAgent, allocate
from mas_project.messages import ACCEPT_PROPOSAL, CFP, OVERLOAD, PROPOSE, REFUSE
from mas_project.tasks import Task

P1, P2, P3 = 101, 102, 103  # processor ids; no real processors needed, the tests reply for them


def tasks(*costs):
    return [Task(i, "matrix", c, 50) for i, c in enumerate(costs)]


def costs(task_list):
    return [t.cost for t in task_list]


def at_step(model, step, agent):
    model.steps = step
    agent.step()


def received(model, pid, performative):
    """Messages of one type in pid's inbox (moves time on so this step's mail is readable)."""
    model.steps += 1
    return [m for m in model.mailbox.receive(pid) if m.performative == performative]


def test_allocate_biggest_first_to_most_room():
    batches, leftover = allocate(tasks(5, 3, 2), {P1: 6, P2: 4})
    assert {pid: costs(b) for pid, b in batches.items()} == {P1: [5], P2: [3]}
    assert costs(leftover) == [2]


def test_allocate_offers_too_small():
    batches, leftover = allocate(tasks(5, 6), {P1: 3, P2: 4})
    assert batches == {}
    assert costs(leftover) == [6, 5]


def test_allocate_no_offers():
    batches, leftover = allocate(tasks(2, 1), {})
    assert batches == {} and costs(leftover) == [2, 1]


def test_random_assignment_seeded():
    maps = []
    for _ in range(2):
        model = FakeModel()
        d = DistributorAgent(model, tasks(*[3] * 20), [P1, P2, P3])
        at_step(model, 1, d)
        maps.append({pid: [t.id for t in ts] for pid, ts in d.assigned.items()})
    assert maps[0] == maps[1]
    assert sorted(i for ids in maps[0].values() for i in ids) == list(range(20))  # every task exactly once


def test_late_propose_ignored(model):
    d = DistributorAgent(model, [], [P1, P2, P3])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5, 3))   # step 0
    at_step(model, 2, d)                                          # opens round 1, deadline 4
    model.mailbox.send(P2, d.unique_id, PROPOSE, 8, 1)            # step 2 -> on time
    at_step(model, 3, d)
    at_step(model, 4, d)                                          # deadline: closes without P3
    model.mailbox.send(P3, d.unique_id, PROPOSE, 8, 1)            # step 4 -> too late
    at_step(model, 5, d)
    assert [costs(m.content) for m in received(model, P2, ACCEPT_PROPOSAL)] == [[5, 3]]
    assert received(model, P3, ACCEPT_PROPOSAL) == []
    assert any("late reply" in text for _, _, text in model.events)


def test_one_overload_at_a_time(model):
    d = DistributorAgent(model, [], [P1, P2, P3])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(4))
    model.mailbox.send(P2, d.unique_id, OVERLOAD, tasks(4))
    at_step(model, 1, d)                                          # round 1 for P1
    at_step(model, 2, d)
    for pid in (P2, P3):
        model.mailbox.send(pid, d.unique_id, REFUSE, None, 1)     # step 2
    at_step(model, 3, d)                                          # all replied: round 1 closes, round 2 opens
    cfps = [m for pid in (P1, P2, P3) for m in received(model, pid, CFP)]
    assert sorted((m.conversation_id, m.sent_step, m.receiver) for m in cfps) == [
        (1, 1, P2), (1, 1, P3), (2, 3, P1), (2, 3, P3)]


def test_leftover_goes_back_to_overloaded_processor(model):
    d = DistributorAgent(model, [], [P1, P2])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5))
    at_step(model, 1, d)
    model.mailbox.send(P2, d.unique_id, PROPOSE, 2, 1)
    at_step(model, 2, d)
    at_step(model, 3, d)
    assert [costs(m.content) for m in received(model, P1, ACCEPT_PROPOSAL)] == [[5]]


def test_random_strategy_never_calls_for_proposals(model):
    model.strategy = "random"
    d = DistributorAgent(model, [], [P1, P2])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5))
    at_step(model, 1, d)
    at_step(model, 2, d)
    assert [costs(m.content) for m in received(model, P1, ACCEPT_PROPOSAL)] == [[5]]
    assert d.rounds == 0