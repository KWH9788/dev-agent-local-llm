"""Queue waits retain idle windows while finding new work promptly."""
import unittest
from unittest.mock import Mock,patch

from dev_agent.platform.shared.worker_poll import poll


class WorkerPollTests(unittest.TestCase):
    @patch('dev_agent.platform.shared.worker_poll.time.sleep')
    def test_legacy_one_shot_never_waits(self,sleep):
        find=Mock(return_value='')
        self.assertEqual(poll(find,idle_seconds=9),'')
        find.assert_called_once_with()
        sleep.assert_not_called()

    @patch('dev_agent.platform.shared.worker_poll.time.sleep')
    def test_ready_work_returns_without_waiting(self,sleep):
        find=Mock(return_value='queued-id')
        self.assertEqual(poll(find,idle_seconds=9,wait=True),'queued-id')
        find.assert_called_once_with()
        sleep.assert_not_called()

    def test_late_work_is_found_within_half_a_second(self):
        clock=[0.0]
        def sleep(delay):clock[0]+=delay
        def find():return 'queued-id' if clock[0]>=1.2 else ''
        with patch('dev_agent.platform.shared.worker_poll.time.monotonic',side_effect=lambda:clock[0]), \
             patch('dev_agent.platform.shared.worker_poll.time.sleep',side_effect=sleep):
            self.assertEqual(poll(find,idle_seconds=9,wait=True),'queued-id')
        self.assertGreaterEqual(clock[0],1.2)
        self.assertLessEqual(clock[0],1.7)

    def test_empty_queue_keeps_both_idle_windows(self):
        for budget in (6,9):
            with self.subTest(budget=budget):
                clock=[0.0]
                def sleep(delay):clock[0]+=delay
                with patch('dev_agent.platform.shared.worker_poll.time.monotonic',side_effect=lambda:clock[0]), \
                     patch('dev_agent.platform.shared.worker_poll.time.sleep',side_effect=sleep):
                    self.assertIsNone(poll(lambda:None,idle_seconds=budget,wait=True))
                self.assertEqual(clock[0],budget)

    def test_slow_queries_consume_the_wait_window(self):
        clock=[0.0]
        def sleep(delay):clock[0]+=delay
        def find():clock[0]+=1;return None
        with patch('dev_agent.platform.shared.worker_poll.time.monotonic',side_effect=lambda:clock[0]), \
             patch('dev_agent.platform.shared.worker_poll.time.sleep',side_effect=sleep):
            self.assertIsNone(poll(find,idle_seconds=9,wait=True))
        self.assertLessEqual(clock[0],11)

    @patch('dev_agent.platform.shared.worker_poll.time.sleep')
    def test_errors_are_not_retried_or_hidden(self,sleep):
        find=Mock(side_effect=RuntimeError('database unavailable'))
        with self.assertRaisesRegex(RuntimeError,'database unavailable'):
            poll(find,idle_seconds=9,wait=True)
        find.assert_called_once_with()
        sleep.assert_not_called()
