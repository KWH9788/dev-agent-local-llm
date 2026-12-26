"""Bound empty queue polling without repeating the worker's module initialization."""
import time


def poll(find, *, idle_seconds, wait=False):
    value = find()
    if value or not wait:
        return value
    deadline = time.monotonic()+idle_seconds
    while True:
        remaining = deadline-time.monotonic()
        if remaining<=0:
            return value
        time.sleep(min(.5,remaining))
        value = find()
        if value:
            return value
