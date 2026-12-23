"""Bounded, process-local operational counters; never retain request content."""
from time import monotonic
from datetime import datetime, timezone

started = monotonic()
requests = 0
errors = 0
elapsed = 0.0
jobs = {}


def record_request(status, seconds):
    global requests, errors, elapsed
    requests += 1
    errors += int(status >= 500)
    elapsed += max(0, seconds)


def record_job(name, ok):
    jobs[name] = {'ok': bool(ok), 'at': datetime.now(timezone.utc).isoformat()}


def snapshot():
    return {'uptime_seconds': int(monotonic()-started), 'requests': requests,
            'errors': errors, 'average_ms': round(elapsed*1000/max(1, requests), 1),
            'jobs': dict(jobs)}
