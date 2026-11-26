from mas_project.agents import ProcessorAgent
from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, CFP, OVERLOAD, PROPOSE, REFUSE, REPORT_OK, Message
from mas_project.tasks import Task

DISTRIBUTOR = 0  # the fake model's distributor_id: tests send as id 0 and read its inbox

def model():
    return FakeModel()

def tasks(*costs):
    return [Task(i, "matrix", c, 50) for i, c in enumerate(costs)]  # small matrices: fast


def exchange(model, to, performative, content=None, conversation_id=None):
    """Send one message, run one step, return the replies the distributor gets."""
    model.mailbox.send(DISTRIBUTOR, to, performative, content, conversation_id)
    model.step()
    model.steps += 1  # replies sent this step are readable from the next
    return model.mailbox.receive(DISTRIBUTOR)


def test_keeps_what_fits_reports_excess(model):
    p = ProcessorAgent(model, capacity=2)  # limit 6
    replies = exchange(model, p.unique_id, ASSIGN, tasks(4, 3, 2))
    assert [t.cost for t in p.queue] == [4, 2]
    assert [(m.performative, [t.cost for t in m.content]) for m in replies] == [(OVERLOAD, [3])]


def test_report_ok_when_fits(model):
    p = ProcessorAgent(model, capacity=2)
    replies = exchange(model, p.unique_id, ASSIGN, tasks(3, 3))
    assert [m.performative for m in replies] == [REPORT_OK]


def test_propose_remaining(model):
    p = ProcessorAgent(model, capacity=2)
    p.queue = tasks(2)
    replies = exchange(model, p.unique_id, CFP, 5, conversation_id=7)
    assert [(m.performative, m.content, m.conversation_id) for m in replies] == [(PROPOSE, 4, 7)]


def test_refuse_when_full(model):
    p = ProcessorAgent(model, capacity=2)
    p.queue = tasks(6)
    replies = exchange(model, p.unique_id, CFP, 5, conversation_id=7)
    assert [(m.performative, m.conversation_id) for m in replies] == [(REFUSE, 7)]


def test_executes_capacity_per_step(model):
    p = ProcessorAgent(model, capacity=3)
    p.queue = tasks(2, 2)
    model.step()
    assert [t.id for t in p.done] == [0]
    assert p.queued_ops == 1  # 1 op of the second task left


def test_accept_proposal_adds_tasks(model):
    p = ProcessorAgent(model, capacity=10)
    before = p.remaining
    p.handle(Message(DISTRIBUTOR, p.unique_id, ACCEPT_PROPOSAL, tasks(3, 2), 0, None))
    assert p.remaining == before - 5