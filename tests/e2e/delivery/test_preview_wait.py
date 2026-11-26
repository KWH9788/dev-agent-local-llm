"""Actual loopback listeners cannot be mistaken for completed preview shutdown."""
import socket
import threading
import time
import unittest
from unittest.mock import patch

from preview_wait import wait_closed


class PreviewWaitTests(unittest.TestCase):
    def listener(self):
        server=socket.socket()
        server.bind(('127.0.0.1',0));server.listen()
        return server,'http://127.0.0.1:'+str(server.getsockname()[1])

    def test_closed_listener_returns(self):
        server,url=self.listener();server.close()
        wait_closed(url)

    def test_waits_until_an_open_listener_closes(self):
        server,url=self.listener()
        timer=threading.Timer(.05,server.close)
        begin=time.monotonic();timer.start()
        try:
            wait_closed(url)
            self.assertGreaterEqual(time.monotonic()-begin,.05)
        finally:server.close();timer.join()

    def test_open_listener_cannot_pass(self):
        server,url=self.listener()
        try:
            with self.assertRaisesRegex(AssertionError,'remained open'):wait_closed(url,timeout=.05)
        finally:server.close()

    def test_connect_timeout_cannot_pass(self):
        with patch('preview_wait.socket.create_connection',side_effect=TimeoutError), \
             patch('preview_wait.time.monotonic',side_effect=[0,1]), \
             self.assertRaisesRegex(AssertionError,'remained open'):
            wait_closed('http://127.0.0.1:18089',timeout=.1)

    def test_other_network_errors_are_not_shutdown_success(self):
        with patch('preview_wait.socket.create_connection',side_effect=OSError('network error')), \
             self.assertRaisesRegex(OSError,'network error'):
            wait_closed('http://127.0.0.1:18089')


if __name__=='__main__':unittest.main(verbosity=2)
