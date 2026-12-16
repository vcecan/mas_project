import pytest

from mas_project.dataset import load_documents
from mas_project.model import LoadBalancingModel


@pytest.fixture(scope="module")
def docs():
    return load_documents()


def run(**params):
    model = LoadBalancingModel(**params)
    while model.running and model.steps < 200:
        model.step()
    return model


def test_runs_to_completion_every_task_once(docs):
    model = run(seed=1, documents=docs)
    assert not model.running
    done = sorted(t.id for w in [*model.processors, *model.helpers] for t in w.done)
    assert done == [t.id for t in model.workload]


def test_same_seed_same_events(docs):
    assert run(seed=42, documents=docs).events == run(seed=42, documents=docs).events


@pytest.mark.parametrize("strategy", ["random", "queue", "cfp", "cfp_helpers"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_heavy_load_every_task_once(docs, strategy, seed):
    model = run(seed=seed, documents=docs, strategy=strategy, n_tasks=100)
    assert not model.running
    done = sorted(t.id for w in [*model.processors, *model.helpers] for t in w.done)
    assert done == [t.id for t in model.workload]
    if strategy != "cfp_helpers":
        assert model.helpers == []
    for h in model.helpers:
        assert sum(t.cost for t in h.done) <= h.max_ops


def test_queue_never_overloads(docs):
    model = LoadBalancingModel(seed=1, documents=docs, strategy="queue", n_tasks=100)
    while model.running and model.steps < 200:
        model.step()
        assert all(p.queued_ops <= p.limit for p in model.processors)
    assert not model.running and model.mailbox.sent == 0 and model.shared_queue == []
    assert model.messages == 2 * model.queue_requests > 0  # each pull counts as request + reply


def test_heavy_load_creates_helpers(docs):
    model = run(seed=1, documents=docs, n_tasks=100)
    assert model.helpers
    assert sum(t.cost for h in model.helpers for t in h.done) == model.dispatcher.helper_ops


@pytest.mark.parametrize("bad", [{"helper_ops": 7}])
def test_rejects_bad_parameters(docs, bad):
    with pytest.raises(ValueError):
        LoadBalancingModel(documents=docs, **bad)


def test_rejects_too_short_cfp_timeout(docs):
    with pytest.raises(ValueError):
        LoadBalancingModel(cfp_timeout=1, documents=docs)

def test_repeated_cfp_moves_backlog_later(docs):
    """With 100 tasks on 6 processors everyone is full at the start, so the first CFP gets no offers.
    Repeating it when processors become free must finish sooner than the one-shot version."""
    once = [run(seed=s, documents=docs, strategy="cfp", n_tasks=100).steps for s in (1, 2, 3)]
    again = [run(seed=s, documents=docs, strategy="cfp", n_tasks=100, repeat_cfp=True).steps for s in (1, 2, 3)]
    assert sum(again) < sum(once)


@pytest.mark.parametrize("max_helpers", [0, 2, 5])
@pytest.mark.parametrize("helper_power", [None, 0.5])
def test_limited_helpers_every_task_once(docs, max_helpers, helper_power):
    model = LoadBalancingModel(seed=1, documents=docs, n_tasks=100, max_helpers=max_helpers, helper_power=helper_power)
    while model.running and model.steps < 500:
        model.step()
        assert sum(h in model.agents for h in model.helpers) <= max_helpers
    assert not model.running
    done = sorted(t.id for w in [*model.processors, *model.helpers] for t in w.done)
    assert done == [t.id for t in model.workload]
    if helper_power is not None:
        speed = {p.unique_id: p.capacity for p in model.processors}
        assert all(h.capacity == max(1, int(0.5 * speed[h.assists] + 0.5)) for h in model.helpers)


@pytest.mark.parametrize("bad", [{"max_helpers": -1}, {"helper_power": 0}])
def test_rejects_bad_helper_limits(docs, bad):
    with pytest.raises(ValueError):
        LoadBalancingModel(documents=docs, **bad)


def test_limited_helpers_take_backlog_when_free(docs):
    """With a helper limit the rest stays with the processor and is announced again, so more helpers mean fewer steps."""
    steps = {mh: sum(run(seed=s, documents=docs, n_tasks=100, max_helpers=mh).steps for s in range(1, 6)) for mh in (0, 10)}
    assert steps[10] < steps[0]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_limited_helpers_rule(docs, seed):
    model = LoadBalancingModel(seed=seed, documents=docs, n_tasks=100, limited_helpers=True)
    assert model.max_helpers == 10 and model.helper_power == 0.5
    while model.running and model.steps < 500:
        model.step()
        assert sum(h in model.agents for h in model.helpers) <= 10
    speed = {p.unique_id: p.capacity for p in model.processors}
    assert all(h.capacity == max(1, int(0.5 * speed[h.assists] + 0.5)) for h in model.helpers)
    done = sorted(t.id for w in [*model.processors, *model.helpers] for t in w.done)
    assert done == [t.id for t in model.workload]


def test_limited_max_helpers_slider(docs):
    model = LoadBalancingModel(seed=1, documents=docs, n_tasks=100, limited_helpers=True, limited_max_helpers=3)
    assert model.max_helpers == 3
    assert LoadBalancingModel(seed=1, documents=docs, limited_max_helpers=3).max_helpers is None  # only with the checkbox
