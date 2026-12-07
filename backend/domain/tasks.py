"""Dispatch actual worker jobs from the facade screening queue."""
from core.errors import DomainError
from domain.screenings import calculate


def run(conn, kind, payload):
    if kind == "screen_facade":
        return calculate(conn, payload["code"], payload["minutes"])
    raise DomainError(422, "Unknown facade worker job")
