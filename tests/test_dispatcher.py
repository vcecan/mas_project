from conftest import FakeModel

from mas_project.dispatcher import DispatcherAgent, allocate, pack
from mas_project.messages import ACCEPT_PROPOSAL, CFP, DONE, OVERLOAD, PROPOSE, REFUSE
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


def test_late_propose_ignored(model):
    d = DispatcherAgent(model, [P1, P2, P3])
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


def test_one_round_for_all_overloads(model):
    d = DispatcherAgent(model, [P1, P2, P3])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(4))
    model.mailbox.send(P2, d.unique_id, OVERLOAD, [Task(10, "matrix", 5, 50)])
    at_step(model, 1, d)
    cfps = [m for pid in (P1, P2, P3) for m in received(model, pid, CFP)]
    assert [(m.receiver, m.content) for m in cfps] == [(P3, 9)]  # overloaded processors are not asked


def test_helpers_when_everyone_is_overloaded(model):
    model.strategy = "cfp_helpers"
    d = DispatcherAgent(model, [P1, P2])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(8))
    model.mailbox.send(P2, d.unique_id, OVERLOAD, [Task(10, "matrix", 5, 50)])
    at_step(model, 1, d)
    at_step(model, 2, d)
    assert [h.assists for h in model.helpers] == [P1, P2]  # nobody to ask


def test_leftover_goes_back_to_overloaded_processor(model):
    d = DispatcherAgent(model, [P1, P2])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5))
    at_step(model, 1, d)
    model.mailbox.send(P2, d.unique_id, PROPOSE, 2, 1)
    at_step(model, 2, d)
    at_step(model, 3, d)
    assert [costs(m.content) for m in received(model, P1, ACCEPT_PROPOSAL)] == [[5]]


def test_random_strategy_never_calls_for_proposals(model):
    model.strategy = "random"
    d = DispatcherAgent(model, [P1, P2])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5))
    at_step(model, 1, d)
    at_step(model, 2, d)
    assert [costs(m.content) for m in received(model, P1, ACCEPT_PROPOSAL)] == [[5]]
    assert d.rounds == 0


def test_pack_respects_helper_size():
    groups = pack(tasks(8, 5, 3, 2), 8)
    assert [costs(g) for g in groups] == [[8], [5, 3], [2]]


def test_leftover_creates_enough_helpers(model):
    model.strategy = "cfp_helpers"
    d = DispatcherAgent(model, [P1, P2])
    model.dispatcher_id = d.unique_id
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(8, 5, 3, 2))
    at_step(model, 1, d)
    model.mailbox.send(P2, d.unique_id, REFUSE, None, 1)
    at_step(model, 2, d)
    assert [h.assists for h in model.helpers] == [P1, P1, P1]
    assert received(model, P1, ACCEPT_PROPOSAL) == []
    while any(not h.done or h.queue for h in model.helpers):
        for h in list(model.helpers):
            if h in model.agents:
                h.step()
        model.steps += 1
        assert model.steps < 20
    assert sorted(t.id for h in model.helpers for t in h.done) == [0, 1, 2, 3]
    assert all(h not in model.agents for h in model.helpers)  # removed when finished
    assert len(received(model, d.unique_id, DONE)) == 3


def test_replies_with_room_need_no_helpers(model):
    model.strategy = "cfp_helpers"
    d = DispatcherAgent(model, [P1, P2])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5))
    at_step(model, 1, d)
    model.mailbox.send(P2, d.unique_id, PROPOSE, 5, 1)
    at_step(model, 2, d)
    assert model.helpers == []
    assert [costs(m.content) for m in received(model, P2, ACCEPT_PROPOSAL)] == [[5]]
