import unittest
from linebot_app.retry import retry_read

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
