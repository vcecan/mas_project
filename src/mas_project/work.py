"""The real work behind each task: Fernet encryption, a NumPy matrix product, or descriptive statistics.

No Mesa or agents here, so every kind of work can be tested on its own.
"""
import numpy as np
from cryptography.fernet import Fernet

from mas_project.tasks import Task

def encrypt(text: str, key: bytes) -> bytes:
    return Fernet(key).encrypt(text.encode("utf-8"))


def decrypt(token: bytes, key: bytes) -> str:
    return Fernet(key).decrypt(token).decode("utf-8")


def execute(task: Task, key: bytes) -> str:
    """Do the task's real work and return one line for the event log."""
    rng = np.random.default_rng(task.id)  # matrices/samples come from the task id: same seed, same numbers
    if task.kind == "encrypt":
        doc = task.payload
        token = encrypt(doc.text, key)
        return f"encrypted {doc.title} (part {doc.part}): {doc.size_kb:.0f} KB -> {len(token) / 1024:.0f} KB"
    if task.kind == "matrix":
        n = task.payload
        c = rng.random((n, n)) @ rng.random((n, n))
        return f"multiplied two {n}x{n} matrices -> {c.shape[0]}x{c.shape[1]}, trace {np.trace(c):.2f}"
    if task.kind == "stats":
        samples = rng.normal(50, 10, task.payload)  # simulated measurements around 50 ± 10
        p5, median, p95 = np.percentile(samples, [5, 50, 95])
        return (f"{len(samples)} samples: mean {samples.mean():.2f}, stdev {samples.std(ddof=1):.2f}, "
                f"median {median:.2f}, p5 {p5:.2f}, p95 {p95:.2f}")
    raise ValueError(f"unknown task kind {task.kind!r}")