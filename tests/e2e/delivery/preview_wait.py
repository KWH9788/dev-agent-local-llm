"""Wait for the localhost preview listener to actually close after a stop request."""
import socket
import time
from urllib.parse import urlsplit


def wait_closed(url,timeout=90):
    parsed=urlsplit(url)
    deadline=time.monotonic()+timeout
    while True:
        try:
            with socket.create_connection((parsed.hostname,parsed.port),timeout=3):pass
        except ConnectionRefusedError:
            return
        except TimeoutError:
            pass
        assert time.monotonic()<deadline,'Preview endpoint remained open after stop'
        time.sleep(.1)
