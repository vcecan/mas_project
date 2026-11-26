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
    done = sorted(t.id for p in model.processors for t in p.done)
    assert done == [t.id for t in model.workload]


def test_same_seed_same_events(docs):
    assert run(seed=42, documents=docs).events == run(seed=42, documents=docs).events


def test_rejects_too_short_cfp_timeout(docs):
    with pytest.raises(ValueError):
        LoadBalancingModel(cfp_timeout=1, documents=docs)