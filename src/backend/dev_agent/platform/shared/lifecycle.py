"""Shared lifecycle hook registry so upstream engines never import downstream engines."""

from __future__ import annotations

_initializers: list = []
_lock_recoveries: list = []
_execution_listeners: list = []


def register_initializer(fn) -> None:
    if fn not in _initializers:
        _initializers.append(fn)


def run_initializers(db) -> None:
    for fn in _initializers:
        fn(db)


def register_lock_recovery(fn) -> None:
    if fn not in _lock_recoveries:
        _lock_recoveries.append(fn)


def run_lock_recoveries(db) -> None:
    for fn in _lock_recoveries:
        fn(db)


def register_execution_listener(fn) -> None:
    if fn not in _execution_listeners:
        _execution_listeners.append(fn)


def notify_execution_finished(db, run) -> None:
    for fn in _execution_listeners:
        fn(db, run)
