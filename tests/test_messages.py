import pytest

from mas_project.messages import ASSIGN, CFP, PROPOSE, Mailbox


@pytest.fixture
def clock():
    return [4]  # the current step; a test moves time with clock[0] = 5


@pytest.fixture
def box(clock):
    return Mailbox(lambda: clock[0])


def test_not_delivered_same_step(box, clock):
    box.send(1, 2, ASSIGN, "work")
    assert box.receive(2) == []
    clock[0] = 5
    assert [m.content for m in box.receive(2)] == ["work"]


def test_fifo_order(box, clock):
    for content in ["a", "b", "c"]:
        box.send(1, 2, CFP, content)
    clock[0] = 5
    assert [m.content for m in box.receive(2)] == ["a", "b", "c"]


def test_receive_removes(box, clock):
    box.send(1, 2, ASSIGN)
    clock[0] = 5
    assert len(box.receive(2)) == 1
    assert box.receive(2) == []


def test_isolated_inboxes(box, clock):
    box.send(1, 2, PROPOSE, 4)
    clock[0] = 5
    assert box.receive(3) == []
    assert len(box.receive(2)) == 1


def test_this_steps_mail_waits(box, clock):
    box.send(1, 2, ASSIGN, "old")
    clock[0] = 5
    box.send(1, 2, ASSIGN, "new")  # sent during step 5 -> readable at 6
    assert [m.content for m in box.receive(2)] == ["old"]
    clock[0] = 6
    assert [m.content for m in box.receive(2)] == ["new"]


def test_unknown_performative_rejected(box):
    with pytest.raises(ValueError):
        box.send(1, 2, "PROPSE")