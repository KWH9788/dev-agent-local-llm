"""Queue waits keep polling, stop on work and preserve failure signals."""
import unittest
from unittest.mock import Mock, patch

from dev_agent.shared.worker_poll import poll


class WorkerPollTests(unittest.TestCase):
    @patch('dev_agent.shared.worker_poll.time.sleep')
    def test_legacy_one_shot_never_waits(self, sleep):
        find=Mock(return_value='')
        self.assertEqual(poll(find,interval=3),'')
        find.assert_called_once_with()
        sleep.assert_not_called()

    @patch('dev_agent.shared.worker_poll.time.sleep')
    def test_ready_work_returns_without_waiting(self, sleep):
        find=Mock(return_value='queued-id')
        self.assertEqual(poll(find,interval=3,wait=True),'queued-id')
        find.assert_called_once_with()
        sleep.assert_not_called()

    @patch('dev_agent.shared.worker_poll.time.sleep')
    def test_new_work_returns_at_next_poll(self, sleep):
        find=Mock(side_effect=['',None,'queued-id'])
        self.assertEqual(poll(find,interval=3,wait=True),'queued-id')
        self.assertEqual(find.call_count,3)
        self.assertEqual([c.args for c in sleep.call_args_list],[(3,),(3,)])

    @patch('dev_agent.shared.worker_poll.time.sleep')
    def test_empty_queue_is_bounded_for_both_intervals(self, sleep):
        for interval in (2,3):
            with self.subTest(interval=interval):
                sleep.reset_mock()
                find=Mock(return_value=None)
                self.assertIsNone(poll(find,interval=interval,wait=True))
                self.assertEqual(find.call_count,4)
                self.assertEqual([c.args for c in sleep.call_args_list],[(interval,)]*3)

    @patch('dev_agent.shared.worker_poll.time.sleep')
    def test_errors_are_not_retried_or_hidden(self, sleep):
        find=Mock(side_effect=RuntimeError('database unavailable'))
        with self.assertRaisesRegex(RuntimeError,'database unavailable'):
            poll(find,interval=3,wait=True)
        find.assert_called_once_with()
        sleep.assert_not_called()
