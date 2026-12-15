import threading

from iMolpro import registry_warmup


def test_wait_without_start_returns_at_once(monkeypatch):
    monkeypatch.setattr(registry_warmup, '_thread', None)
    registry_warmup.wait()


def test_wait_blocks_until_the_queries_are_done(monkeypatch):
    import pymolpro
    release, calls = threading.Event(), []
    monkeypatch.setattr(pymolpro, 'procedures_registry', lambda: (release.wait(10), calls.append('p')))
    monkeypatch.setattr(pymolpro, 'registry', lambda name: calls.append(name))
    monkeypatch.setattr(registry_warmup, '_thread', None)
    registry_warmup.start()
    registry_warmup.start()  # a second start is ignored
    waiter = threading.Thread(target=registry_warmup.wait)
    waiter.start()
    waiter.join(0.2)
    assert waiter.is_alive() and not calls  # still waiting for the first query
    release.set()
    waiter.join(10)
    assert not waiter.is_alive()
    assert calls == ['p', 'dfunc']  # one after the other, each once


def test_a_failing_query_does_not_break_wait(monkeypatch):
    import pymolpro

    def fail():
        raise RuntimeError('no molpro')

    monkeypatch.setattr(pymolpro, 'procedures_registry', fail)
    monkeypatch.setattr(registry_warmup, '_thread', None)
    registry_warmup.start()
    registry_warmup.wait()
