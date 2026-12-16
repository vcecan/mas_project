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


@pytest.mark.parametrize("strategy", ["random", "cfp", "cfp_helpers"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_heavy_load_every_task_once(docs, strategy, seed):
    model = run(seed=seed, documents=docs, strategy=strategy, n_tasks=100)
    assert not model.running
    done = sorted(t.id for w in [*model.processors, *model.helpers] for t in w.done)
    assert done == [t.id for t in model.workload]
    if strategy != "cfp_helpers":
        assert model.helpers == []
    assert len(model.helpers) <= model.max_helpers


def test_heavy_load_creates_helpers(docs):
    model = run(seed=1, documents=docs, n_tasks=100)
    assert model.helpers
    assert sum(t.cost for h in model.helpers for t in h.done) == model.dispatcher.helper_ops


@pytest.mark.parametrize("bad", [{"max_helpers": -1}])
def test_rejects_bad_parameters(docs, bad):
    with pytest.raises(ValueError):
        LoadBalancingModel(documents=docs, **bad)


def test_rejects_too_short_cfp_timeout(docs):
    with pytest.raises(ValueError):
        LoadBalancingModel(cfp_timeout=1, documents=docs)

def test_queue_history_has_one_entry_per_step_and_ends_empty(docs):
    model = run(seed=1, documents=docs, n_tasks=60)
    assert len(model.queue_history) == model.steps and model.queue_history[-1] == 0


def test_rejects_limit_below_biggest_task(docs):
    with pytest.raises(ValueError):
        LoadBalancingModel(min_capacity=2, deadline_steps=3, documents=docs)  # limit 6 < 8


@pytest.mark.parametrize("strategy", ["cfp", "cfp_helpers"])
def test_no_processor_ever_exceeds_its_limit(docs, strategy):
    model = LoadBalancingModel(seed=3, documents=docs, strategy=strategy, n_tasks=100)
    while model.running and model.steps < 300:
        model.step()
        assert all(p.queued_ops <= p.limit for p in model.processors)
    assert not model.running


def test_helpers_are_capped_and_reused(docs):
    model = run(seed=1, documents=docs, n_tasks=100, max_helpers=2)
    assert len(model.helpers) == 2 and any(len(h.done) > 1 for h in model.helpers)


def test_cfp_helpers_without_helpers_still_finishes_and_goes_quiet(docs):
    model = run(seed=1, documents=docs, n_tasks=100, max_helpers=0)
    assert not model.running and not model.helpers
    sent = model.mailbox.sent
    model.step()
    assert model.mailbox.sent == sent
