#!/usr/bin/env python3
"""CI-only: prove permitted writes reach PostgreSQL. Changes data; never run it on a live release."""
import json
import os
import secrets
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


def request(base, path, body=None, method='POST', token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = None if body is None else json.dumps(body).encode()
    try:
        with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=20) as response:
            request.cookies = response.headers.get_all('Set-Cookie') or []
            return response.status, response.read().decode()
    except HTTPError as error:
        return error.code, error.read().decode()


def sql(query):
    return subprocess.check_output(
        ['docker', 'exec', 'ekosim-postgres', 'psql', '-U', 'ekosim', '-d', 'ekosim', '-Atc', query], text=True).strip()


def main(base):
    suffix = secrets.token_hex(6)
    user = {'username': 'synthetic-' + suffix, 'email': suffix + '@example.test',
            'password': secrets.token_urlsafe(24), 'assignedCountry': 'Bennyland'}
    code, body = request(base, '/api/auth/register', user)
    assert code == 201, 'ordinary registration failed'
    token = next(c for c in request.cookies if c.startswith('ekosim_session=')).split(';')[0].split('=', 1)[1]

    write = {'PARAMETER': 'CI_SYNTHETIC', 'VALUE': 0.125}
    code, body = request(base, '/ekosim/put/Bennyland', write, 'PUT', token)
    assert code == 200 and json.loads(body)['message'] == 'success', 'permitted parameter write failed'
    assert float(sql("select value from parameters where city_name='Bennyland' and parameter='CI_SYNTHETIC'")) == 0.125
    code, body = request(base, '/ekosim/read/Bennyland?parameterID=CI_SYNTHETIC', None, 'GET', token)
    assert code == 200 and float(json.loads(body)['data']['VALUE']) == 0.125, 'write is not readable through the API'

    # The simulator adds company rows continuously, so accept the value on any record.
    company = sql("select company_name from company_data where city_name='Bennyland' order by time_stamp desc limit 1")
    assert company, 'simulator produced no company data'
    path = '/ekosim/putCompanyParameter/Bennyland?myCompany=' + quote(company)
    assert request(base, path, {'PARAMETER': 'PBR', 'VALUE': 0.4321}, 'PUT', token)[0] == 200
    assert int(sql("select count(*) from company_data where city_name='Bennyland' and pbr=0.4321")) >= 1
    assert request(base, path, {'PARAMETER': 'pbr = 0, capital', 'VALUE': 1}, 'PUT', token)[0] == 400

    assert sql('select count(*) from users') != '0', 'accounts are not stored in PostgreSQL'
    files = subprocess.check_output(['docker', 'exec', 'ekosim-api', 'find', '/app', '-path', '/app/node_modules',
                                     '-prune', '-o', '-name', '*.db', '-print'], text=True).strip()
    assert not files, 'live API created a SQLite file'

    # Last: an outage must be reported, and must not stop the API.
    subprocess.check_call(['docker', 'stop', 'ekosim-postgres'], stdout=subprocess.DEVNULL)
    assert request(base, '/ekosim/put/Bennyland', write, 'PUT', token)[0] == 503, 'database outage was not reported'
    assert request(base, '/health', None, 'GET')[0] == 200, 'API stopped during a database outage'
    print('Synthetic PostgreSQL writes, read-back and outage reporting passed')


if __name__ == '__main__':
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        sys.exit('smoke_writes.py changes data and stops the database; it only runs in CI')
    main(sys.argv[1].rstrip('/'))
