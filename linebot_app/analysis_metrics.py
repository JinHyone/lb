from collections import Counter
from datetime import timedelta


def ranking_changes(current, previous):
    old = Counter(r['user_id'] for r, _ in previous)
    new = Counter(r['user_id'] for r, _ in current)
    return {u: (1 + sum(v > old[u] for v in old.values()) - (1 + sum(v > new[u] for v in new.values()))) if u in old else None for u in new}


def activity_streak(dates, today):
    days = set(dates)
    cursor = today if today in days else today - timedelta(days=1)
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def retention(joins, activity, now):
    # Only completed seven-day observation windows; first recorded join per user.
    first = {}
    for user, joined in joins:
        first[user] = min(joined, first.get(user, joined))
    eligible = {u:t for u,t in first.items() if t + timedelta(days=7) <= now}
    active = {u for u,t in activity if u in eligible and eligible[u] <= t < eligible[u]+timedelta(days=7)}
    return len(active), len(eligible)
