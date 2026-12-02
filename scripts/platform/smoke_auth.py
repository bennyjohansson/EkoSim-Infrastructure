#!/usr/bin/env python3
"""Synthetic bounded auth check: no privileged accounts or allowed write mutation."""
import json
import secrets
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

base = sys.argv[1].rstrip('/')

def request(path, body, method='POST', token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = Request(base + path, data=json.dumps(body).encode(), headers=headers, method=method)
    try:
        with urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)

suffix = secrets.token_hex(6)
user = {'username': 'synthetic-' + suffix, 'email': suffix + '@example.test',
        'password': secrets.token_urlsafe(24), 'assignedCountry': 'Bennyland'}
assert request('/api/auth/register', dict(user, role='admin'))[0] == 400
code, registered = request('/api/auth/register', user)
assert code == 201, 'ordinary registration failed'
code, logged_in = request('/api/auth/login', {'email': user['email'], 'password': user['password']})
assert code == 200, 'independent login failed'
token = logged_in['data']['token']
assert request('/ekosim/put/Saraland', {'PARAMETER': 'TARGET_INFLATION', 'VALUE': 0.02}, method='PUT', token=token)[0] == 403, 'foreign-country write was not denied'
print('Synthetic independent auth and foreign-country denial passed')
