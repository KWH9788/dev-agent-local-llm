"""Bound empty queue polling without repeating the worker's module initialization."""
import time


def poll(find, *, interval, wait=False):
    for attempt in range(4 if wait else 1):
        if attempt:
            time.sleep(interval)
        value = find()
        if value:
            return value
    return value
