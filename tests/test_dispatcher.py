from conftest import FakeModel

from mas_project.dispatcher import DispatcherAgent, allocate
from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, CFP, DONE, OVERLOAD, PROPOSE, REFUSE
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


def overload(model, strategy, excess):
    """The processors report their excess; the dispatcher reads it in step 1."""
    model.strategy = strategy
    d = DispatcherAgent(model, [P1, P2])
    model.dispatcher_id = d.unique_id
    for pid, reported in excess.items():
        model.mailbox.send(pid, d.unique_id, OVERLOAD, reported)
    at_step(model, 1, d)
    return d


def refuse_round(model, d, round_id):
    for pid in (P1, P2):
        model.mailbox.send(pid, d.unique_id, REFUSE, None, round_id)


def test_late_propose_ignored(model):
    model.strategy = "cfp"
    d = DispatcherAgent(model, [P1, P2, P3])
    model.mailbox.send(P1, d.unique_id, OVERLOAD, tasks(5, 3))   # step 0
    at_step(model, 1, d)                                          # opens round 1, deadline 3
    model.mailbox.send(P2, d.unique_id, PROPOSE, 8, 1)            # step 1 -> on time
    at_step(model, 2, d)
    at_step(model, 3, d)                                          # deadline: closes without P1 and P3
    model.mailbox.send(P3, d.unique_id, PROPOSE, 8, 1)            # step 3 -> too late
    at_step(model, 4, d)
    assert [costs(m.content) for m in received(model, P2, ACCEPT_PROPOSAL)] == [[5, 3]]
    assert received(model, P3, ACCEPT_PROPOSAL) == []
    assert any("late reply" in text for _, _, text in model.events)


def test_excess_joins_the_queue_and_everyone_is_asked(model):
    overload(model, "cfp", {P1: tasks(5, 3)})
    assert costs(model.task_queue) == [5, 3]
    cfps = [m for pid in (P1, P2) for m in received(model, pid, CFP)]
    assert [(m.receiver, m.content) for m in cfps] == [(P1, 8), (P2, 8)]


def test_biggest_first_to_proposers_rest_waits_and_next_round_opens(model):
    d = overload(model, "cfp", {P1: tasks(5, 3, 2)})
    model.mailbox.send(P1, d.unique_id, PROPOSE, 6, 1)
    model.mailbox.send(P2, d.unique_id, PROPOSE, 4, 1)
    at_step(model, 2, d)
    assert [costs(m.content) for m in received(model, P1, ACCEPT_PROPOSAL)] == [[5]]
    assert [costs(m.content) for m in received(model, P2, ACCEPT_PROPOSAL)] == [[3]]
    assert costs(model.task_queue) == [2] and d.rounds == 2 and model.helpers == []


def test_cfp_strategy_never_creates_helpers(model):
    d = overload(model, "cfp", {P1: tasks(8)})
    refuse_round(model, d, 1)
    at_step(model, 2, d)
    assert costs(model.task_queue) == [8] and model.helpers == []


def test_all_full_gives_one_task_per_helper_up_to_the_limit(model):
    model.max_helpers = 3
    d = overload(model, "cfp_helpers", {P1: tasks(8, 5, 3, 2)})
    refuse_round(model, d, 1)
    at_step(model, 2, d)
    assert len(model.helpers) == 3
    assert [costs(received(model, h.unique_id, ASSIGN)[0].content) for h in model.helpers] == [[8], [5], [3]]
    assert costs(model.task_queue) == [2] and d.helper_ops == 16


def test_a_helper_that_got_free_takes_the_next_task(model):
    model.max_helpers = 1
    d = overload(model, "cfp_helpers", {P1: tasks(8, 5)})
    refuse_round(model, d, 1)
    at_step(model, 2, d)                                   # helper gets [8]; round 2 opens
    helper = model.helpers[0]
    model.mailbox.send(helper.unique_id, d.unique_id, DONE, 8)
    refuse_round(model, d, 2)
    at_step(model, 3, d)
    assert len(model.helpers) == 1 and model.task_queue == []
    assert [costs(m.content) for m in received(model, helper.unique_id, ASSIGN)] == [[8], [5]]


def test_max_helpers_zero_means_none(model):
    model.max_helpers = 0
    d = overload(model, "cfp_helpers", {P1: tasks(8)})
    refuse_round(model, d, 1)
    at_step(model, 2, d)
    assert model.helpers == [] and costs(model.task_queue) == [8]


def test_random_strategy_never_calls_for_proposals(model):
    d = overload(model, "random", {P1: tasks(5)})
    at_step(model, 2, d)
    assert [costs(m.content) for m in received(model, P1, ACCEPT_PROPOSAL)] == [[5]]
    assert d.rounds == 0


def test_random_strategy_does_not_queue_or_ask(model):
    overload(model, "random", {P1: tasks(5)})
    assert model.task_queue == [] and received(model, P2, CFP) == []
