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


import asyncio
import unittest
from linebot_app.monitoring import ErrorAlerts

class AlertTests(unittest.IsolatedAsyncioTestCase):
    async def test_rate_limit(self):
        calls=[]
        async def send(): calls.append(1)
        alerts=ErrorAlerts()
        alerts.notify(send)
        alerts.notify(send)
        await alerts.pending
        alerts.notify(send)
        await asyncio.sleep(0)
        self.assertEqual(calls,[1])
        await alerts.close()


import unittest
from linebot_app.line_client import retry_read

class RetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_transient(self):
        calls=[]
        async def call():
            calls.append(1)
            if len(calls)<3:
                e=RuntimeError();e.status=503;raise e
            return 7
        self.assertEqual(await retry_read(call,delay=0),7)
        self.assertEqual(len(calls),3)
    async def test_permanent(self):
        calls=[]
        async def call():
            calls.append(1);e=RuntimeError();e.status=403;raise e
        with self.assertRaises(RuntimeError): await retry_read(call,delay=0)
        self.assertEqual(len(calls),1)
