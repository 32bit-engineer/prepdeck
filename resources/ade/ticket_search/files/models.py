from dataclasses import dataclass


@dataclass(frozen=True)
class Agent:
    name: str
    team: str


@dataclass(frozen=True)
class Ticket:
    id: int
    customer_name: str
    subject: str
    body: str
    created: int           # seconds
    team: str = "support"
    private: bool = False  # complaints about staff and the like: other teams must not learn that it exists
