"""How agents talk: FIPA-ACL style messages and the mailbox that carries them.

Rule: a message sent during step t can be read from step t+1 on, so every exchange takes visible time.
"""
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable

ASSIGN = "ASSIGN"                    # distributor/dispatcher -> processor/helper: here is your work
REPORT_OK = "REPORT_OK"              # processor -> dispatcher: everything fits
OVERLOAD = "OVERLOAD"                # processor -> dispatcher: these tasks don't fit
CFP = "CFP"                          # dispatcher -> processors: who can take N extra ops?
PROPOSE = "PROPOSE"                  # processor -> dispatcher: I have N ops free
REFUSE = "REFUSE"                    # processor -> dispatcher: I'm full
ACCEPT_PROPOSAL = "ACCEPT_PROPOSAL"  # dispatcher -> processor: take these tasks
REJECT_PROPOSAL = "REJECT_PROPOSAL"  # dispatcher -> processor: not needed this time
DONE = "DONE"                        # helper -> dispatcher: finished my tasks
BACKLOG = "BACKLOG"                  # dispatcher -> overloaded processor: nobody can take these now, keep them
PERFORMATIVES = {ASSIGN, REPORT_OK, OVERLOAD, CFP, PROPOSE, REFUSE, ACCEPT_PROPOSAL, REJECT_PROPOSAL, DONE, BACKLOG}


@dataclass(frozen=True)
class Message:
    sender: int
    receiver: int
    performative: str
    content: Any                 # tasks, an op count, or None, depending on the performative
    sent_step: int
    conversation_id: int | None  # one per CFP round; lets the dispatcher spot a late reply to an old round



class Mailbox:
    def __init__(self, clock: Callable[[], int]):
        """clock returns the current step; the model passes `lambda: self.steps`."""
        self._clock = clock
        self._inboxes: dict[int, list[Message]] = defaultdict(list)
        self.sent = 0  # messages sent so far

    def send(self, sender: int, receiver: int, performative: str, content: Any = None,
             conversation_id: int | None = None) -> Message:
        if performative not in PERFORMATIVES:
            raise ValueError(f"unknown performative {performative!r}")
        msg = Message(sender, receiver, performative, content, self._clock(), conversation_id)
        self._inboxes[receiver].append(msg)
        self.sent += 1
        return msg

    def receive(self, agent_id: int) -> list[Message]:
        """Take every message for agent_id sent before the current step, oldest first."""
        now = self._clock()
        inbox = self._inboxes[agent_id]
        self._inboxes[agent_id] = [m for m in inbox if m.sent_step >= now]  # this step's mail waits
        return [m for m in inbox if m.sent_step < now]