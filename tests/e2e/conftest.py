import concurrent.futures

import pytest

from tests.e2e.harness import Server


@pytest.fixture(scope="session")
def servers(tmp_path_factory):
    """A and B share a JWT secret (as two copies run from one .env would); C has a short refresh token; D has no JWT_SECRET (the stored one is used)."""
    tmp = tmp_path_factory.mktemp("e2e")
    made = {
        "a": Server(tmp, "a", access=3, refresh=120),
        "b": Server(tmp, "b", access=3, refresh=120),
        "c": Server(tmp, "c", access=2, refresh=7),
        "d": Server(tmp, "d", access=600, refresh=120, secret=""),
    }
    for n, s in made.items():
        s.add_user(f"{n}@example.test")
    made["b"].add_user("victim@example.test")
    try:
        for s in made.values():
            s.start()
        with concurrent.futures.ThreadPoolExecutor(len(made)) as pool:
            list(pool.map(lambda s: s.wait(), made.values()))
        yield made
    finally:
        for s in made.values():
            s.stop()
