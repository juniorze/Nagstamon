"""Keep a rolling local history of alerts observed in successful monitor polls."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time


DEFAULT_WINDOW_HOURS = 5
MAX_WINDOW_HOURS = 720
DATABASE = 'alert_occurrences.sqlite3'
NON_ALERT_STATES = {'', 'UP', 'OK', 'PENDING'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS active_alerts (
    monitor TEXT NOT NULL,
    alert TEXT NOT NULL,
    PRIMARY KEY (monitor, alert)
);
CREATE TABLE IF NOT EXISTS appearances (
    monitor TEXT NOT NULL,
    alert TEXT NOT NULL,
    observed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS appearances_by_monitor_time ON appearances(monitor, observed_at);
CREATE INDEX IF NOT EXISTS appearances_by_time ON appearances(observed_at);
"""


def window_hours(value):
    try:
        return min(MAX_WINDOW_HOURS, max(1, int(value)))
    except (TypeError, ValueError):
        return DEFAULT_WINDOW_HOURS


def record_alert_occurrences(config_dir, monitor, hosts, hours, *, now=None):
    """Record first appearances and assign the rolling count to the current alert objects."""
    if now is None:
        now = time.time()
    items = {}
    for host_name, host in hosts.items():
        if host.status not in NON_ALERT_STATES:
            items[json.dumps((host.site, host_name, None, host.status))] = host
        for service_name, service in host.services.items():
            if service.status not in NON_ALERT_STATES:
                items[json.dumps((service.site, host_name, service_name, service.status))] = service

    with closing(sqlite3.connect(Path(config_dir) / DATABASE, timeout=3)) as db, db:
        db.executescript(SCHEMA)
        db.execute('BEGIN IMMEDIATE')
        previous = {alert for (alert,) in db.execute('SELECT alert FROM active_alerts WHERE monitor = ?', (monitor,))}
        new_alerts = items.keys() - previous
        resolved = previous - items.keys()
        db.executemany('DELETE FROM active_alerts WHERE monitor = ? AND alert = ?',
                       ((monitor, alert) for alert in resolved))
        db.executemany('INSERT INTO active_alerts VALUES (?, ?)', ((monitor, alert) for alert in new_alerts))
        db.executemany('INSERT INTO appearances VALUES (?, ?, ?)', ((monitor, alert, now) for alert in new_alerts))
        db.execute('DELETE FROM appearances WHERE observed_at <= ?', (now - MAX_WINDOW_HOURS * 3600,))
        counts = dict(db.execute('SELECT alert, COUNT(*) FROM appearances '
                                 'WHERE monitor = ? AND observed_at > ? AND observed_at <= ? GROUP BY alert',
                                 (monitor, now - window_hours(hours) * 3600, now)))

    for alert, item in items.items():
        item.alert_occurrences = counts.get(alert, 0)
