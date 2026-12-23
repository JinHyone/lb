import asyncio
import unittest
from linebot_app.error_alerts import ErrorAlerts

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
