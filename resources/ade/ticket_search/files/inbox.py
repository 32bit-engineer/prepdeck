from typing import List

from models import Agent, Ticket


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
        """The tickets that fit what the agent typed. With nothing typed the page shows its normal list."""
        raise NotImplementedError("the search is not built yet")
