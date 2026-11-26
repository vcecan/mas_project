"""The workload: tasks of three kinds, each with a cost in operations (1 to MAX_TASK_COST)."""
import math
import random
from dataclasses import dataclass, field

from mas_project.dataset import Document

KINDS = ("encrypt", "matrix", "stats")
# One operation = encrypting 100 KB / 50 rows of a square matrix product / 1000 samples of statistics
UNIT = {"encrypt": 100, "matrix": 50, "stats": 1000}
SIZE_RANGE = {"matrix": (50, 400), "stats": (1000, 8000)}  # documents bring their own size
MAX_TASK_COST = 8  # 800 KB chunks / 100 = 400 / 50 = 8000 / 1000 = 8


@dataclass
class Task:
    id: int
    kind: str          # one of KINDS
    cost: int          # operations needed, 1..MAX_TASK_COST
    payload: Document | int = field(repr=False)  # the document, the matrix size n, or the sample count


def cost_of(kind: str, size: float) -> int:
    """Operations needed for a task of this kind and size (KB, matrix side n, or sample count)."""
    return max(1, math.ceil(size / UNIT[kind]))

def make_workload(n_tasks: int, rng: random.Random, documents: list[Document]) -> list[Task]:
    """n_tasks random tasks; the same rng seed always gives the same workload."""
    tasks = []
    for i in range(n_tasks):
        kind = rng.choice(KINDS)
        if kind == "encrypt":
            payload = rng.choice(documents)
            size = payload.size_kb
        else:
            payload = size = rng.randint(*SIZE_RANGE[kind])
        tasks.append(Task(i, kind, cost_of(kind, size), payload))
    return tasks

def ops(tasks: list[Task]) -> int:
    """Total cost of a list of tasks, in operations."""
    return sum(t.cost for t in tasks)