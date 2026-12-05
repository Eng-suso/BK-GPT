"""H0.5: un turno alla volta per conversazione, anche fra processi."""

import gc
import uuid

from backend.services import thread_lock
from backend.services.thread_lock import ThreadLock, get_thread_lock


def _thread_id() -> str:
    return f"test-{uuid.uuid4().hex}"


def test_same_process_second_turn_waits_and_fails():
    lock = get_thread_lock(_thread_id())
    assert lock.acquire(timeout=1)
    try:
        assert not get_thread_lock(lock.thread_id).acquire(timeout=0.1)
    finally:
        lock.release()


def test_another_process_cannot_take_the_same_thread():
    # Due istanze distinte sono due processi: niente lock in comune nel
    # processo, resta solo quello di Postgres.
    thread_id = _thread_id()
    first, second = ThreadLock(thread_id), ThreadLock(thread_id)

    assert first.acquire(timeout=1)
    try:
        assert not second.acquire(timeout=0.5)
    finally:
        first.release()

    assert second.acquire(timeout=1)
    second.release()


def test_different_threads_do_not_block_each_other():
    first, second = ThreadLock(_thread_id()), ThreadLock(_thread_id())

    assert first.acquire(timeout=1)
    assert second.acquire(timeout=1)
    first.release()
    second.release()


def test_unused_locks_do_not_stay_in_memory():
    thread_id = _thread_id()
    lock = get_thread_lock(thread_id)
    del lock
    gc.collect()

    assert thread_id not in thread_lock._LOCKS


def test_without_database_the_process_lock_still_works(monkeypatch):
    def broken():
        raise RuntimeError("database giu'")

    monkeypatch.setattr(thread_lock, "_engine", broken)
    lock = ThreadLock(_thread_id())

    assert lock.acquire(timeout=1)
    assert not lock._local.acquire(blocking=False)
    lock.release()
    assert lock.acquire(timeout=1)
    lock.release()
