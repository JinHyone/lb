import unittest
from linebot_app import monitoring

class MonitoringTests(unittest.TestCase):
    def test_counters(self):
        before = monitoring.snapshot()
        monitoring.record_request(200, .01)
        monitoring.record_request(503, .02)
        after = monitoring.snapshot()
        self.assertEqual(after['requests']-before['requests'], 2)
        self.assertEqual(after['errors']-before['errors'], 1)
    def test_job_status(self):
        monitoring.record_job('cleanup', False)
        self.assertFalse(monitoring.snapshot()['jobs']['cleanup']['ok'])
        monitoring.record_job('cleanup', True)
        self.assertTrue(monitoring.snapshot()['jobs']['cleanup']['ok'])
