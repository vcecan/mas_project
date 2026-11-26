from random import Random

import pytest

from mas_project.dataset import load_documents
from mas_project.tasks import KINDS, MAX_TASK_COST, cost_of, make_workload


@pytest.fixture(scope="module")
def docs():
    return load_documents()  # 18 MB, so load once for the whole file


def test_cost_rules():
    assert cost_of("encrypt", 250) == 3
    assert cost_of("matrix", 120) == 3
    assert cost_of("stats", 4500) == 5
    assert cost_of("encrypt", 0) == 1  # nothing is free
    assert cost_of("matrix", 400) == cost_of("stats", 8000) == MAX_TASK_COST  # the largest sizes hit the cap exactly


def test_costs_within_bounds(docs):
    assert all(1 <= t.cost <= MAX_TASK_COST for t in make_workload(500, Random(1), docs))


def test_same_seed_same_workload(docs):
    a, b = (make_workload(50, Random(7), docs) for _ in range(2))
    assert [(t.kind, t.cost) for t in a] == [(t.kind, t.cost) for t in b]


def test_all_kinds_present(docs):
    assert {t.kind for t in make_workload(300, Random(1), docs)} == set(KINDS)