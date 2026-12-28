#!/usr/bin/env python3
"""CI-only: the simulation pauses without use, stays healthy, and continues for a visitor."""
import json
import os
import secrets
import sys
import time

from smoke_writes import request, sql

YEARS = 'select count(*) from company_data'


def wait_for(condition, what, seconds=120):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, what
        time.sleep(2)


def main(base):
    status = lambda: (lambda code, body: (code, json.loads(body)['status']))(*request(base, '/health/simulation', None, 'GET'))
    suffix = secrets.token_hex(6)
    user = {'username': 'pause-' + suffix, 'email': suffix + '@example.test',
            'password': secrets.token_urlsafe(24), 'assignedCountry': 'Bennyland'}
    assert request(base, '/api/auth/register', user)[0] == 201
    token = next(c for c in request.cookies if c.startswith('ekosim_session=')).split(';')[0].split('=', 1)[1]

    time.sleep(61)  # The API records use at most once a minute.
    sql("update simulation_activity set last_used = now() - interval '1 hour'")
    wait_for(lambda: status() == (200, 'paused'), 'simulation did not pause')
    rows = sql(YEARS)
    time.sleep(10)
    assert sql(YEARS) == rows, 'simulation wrote data while paused'
    assert status() == (200, 'paused'), 'anonymous health checks must not wake the simulation'

    assert request(base, '/ekosim/read/Bennyland?parameterID=TARGET_INFLATION', None, 'GET', token)[0] == 200
    wait_for(lambda: sql(YEARS) != rows and status() == (200, 'advancing'), 'simulation did not continue')
    print('Simulation pauses without use and continues for a visitor')


if __name__ == '__main__':
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        sys.exit('smoke_pause.py changes data; it only runs in CI')
    main(sys.argv[1].rstrip('/'))
