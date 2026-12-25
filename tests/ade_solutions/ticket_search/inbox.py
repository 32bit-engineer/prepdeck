from typing import List

from models import Agent, Ticket
from text import fold


class Inbox:
    def __init__(self):
        self._tickets = []

    def add(self, ticket: Ticket) -> None:
        self._tickets.append(ticket)

    def list_for(self, agent: Agent) -> List[Ticket]:
        """Everything this agent may see, newest first."""
        seen = [t for t in self._tickets if not t.private or t.team == agent.team]
        return sorted(seen, key=lambda t: t.created, reverse=True)

    def search(self, agent: Agent, typed_text: str) -> List[Ticket]:
        words = fold(typed_text).split()
        found = []
        for ticket in self.list_for(agent):
            text = fold(f"{ticket.customer_name} {ticket.subject} {ticket.body}")
            if all(word in text for word in words):
                found.append(ticket)
        return found
