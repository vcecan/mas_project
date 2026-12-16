from mas_project.agents import ProcessorAgent
from mas_project.messages import ACCEPT_PROPOSAL, ASSIGN, BACKLOG, CFP, OVERLOAD, PROPOSE, REFUSE, REPORT_OK, Message
from mas_project.tasks import Task

DISPATCHER = 0  # the fake model's dispatcher_id: tests send as id 0 and read its inbox

def model():
    return FakeModel()

def tasks(*costs):
    return [Task(i, "matrix", c, 50) for i, c in enumerate(costs)]  # small matrices: fast


def exchange(model, to, performative, content=None, conversation_id=None):
    """Send one message, run one step, return the replies the dispatcher gets."""
    model.mailbox.send(DISPATCHER, to, performative, content, conversation_id)
    model.step()
    model.steps += 1  # replies sent this step are readable from the next
    return model.mailbox.receive(DISPATCHER)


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
    p.handle(Message(DISPATCHER, p.unique_id, ACCEPT_PROPOSAL, tasks(3, 2), 0, None))
    assert p.remaining == before - 5


def test_backlog_is_reported_again(model):
    """A processor that got a backlog back sends what is over its limit as a new OVERLOAD (repeated CFP)."""
    model.repeat_cfp = True
    p = ProcessorAgent(model, capacity=2)  # limit 6
    p.queue = tasks(2, 2)
    replies = exchange(model, p.unique_id, BACKLOG, [Task(5, "matrix", 4, 50), Task(6, "matrix", 3, 50)])
    overloads = [m for m in replies if m.performative == OVERLOAD]
    assert [[t.cost for t in m.content] for m in overloads] == [[3]]
    assert p.queued_ops <= p.limit and p.overloads_sent == 1


def test_no_repeat_when_disabled(model):
    model.repeat_cfp = False
    p = ProcessorAgent(model, capacity=2)
    replies = exchange(model, p.unique_id, BACKLOG, tasks(4, 4, 4))
    assert replies == [] and p.queued_ops > p.limit


def test_status_shows_limit_and_overloads(model):
    p = ProcessorAgent(model, capacity=2)
    exchange(model, p.unique_id, ASSIGN, tasks(4, 3, 2))
    text = p.status()
    assert "limit 6 op" in text and "excess at start 3 op" in text and "1 OVERLOAD sent" in text
