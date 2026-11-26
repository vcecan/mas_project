import statistics

import numpy as np
import pytest
from cryptography.fernet import Fernet, InvalidToken

from mas_project.dataset import Document
from mas_project.tasks import Task
from mas_project.work import decrypt, encrypt, execute


@pytest.fixture
def key():
    return Fernet.generate_key()


@pytest.mark.parametrize("text", ["hello world", "", "é ü 中文"])
def test_encrypt_roundtrip(key, text):
    assert decrypt(encrypt(text, key), key) == text


def test_wrong_key_rejected(key):
    with pytest.raises(InvalidToken):
        decrypt(encrypt("secret", key), Fernet.generate_key())


def test_matrix_result_shape(key):
    assert "-> 60x60" in execute(Task(0, "matrix", 2, 60), key)


def test_stats_values(key):
    samples = np.random.default_rng(3).normal(50, 10, 4500)  # same recipe execute uses for task id 3
    line = execute(Task(3, "stats", 5, 4500), key)
    assert f"mean {statistics.mean(samples):.2f}" in line
    assert f"median {statistics.median(samples):.2f}" in line


def test_execute_returns_line_for_each_kind(key):
    doc = Document(0, "Book", 1, "some text")
    for task in [Task(0, "encrypt", 1, doc), Task(1, "matrix", 1, 50), Task(2, "stats", 1, 1000)]:
        line = execute(task, key)
        assert isinstance(line, str) and line


def test_unknown_kind_rejected(key):
    with pytest.raises(ValueError):
        execute(Task(0, "matix", 1, 50), key)