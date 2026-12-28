#!/usr/bin/env python3
import json
import re
import sys


def verify(config, manifest=None):
    services = config['services']
    assert set(services) == {'postgres', 'simulator', 'api', 'frontend'}
    expected = {'postgres':'postgres', 'simulator':'engine', 'api':'api', 'frontend':'frontend'}
    for name, service in services.items():
        if manifest and 'archive_sha256' in manifest:
            assert service['image'] == manifest[expected[name] + '_image_id'], 'offline image ID differs from approved manifest'
        else:
            assert re.fullmatch(re.escape('ghcr.io/bennyjohansson/ekosim-' + expected[name]) + '@sha256:[a-f0-9]{64}', service['image']), 'image is mutable/foreign'
        assert not service.get('build')
        assert int(service['mem_limit']) > 0 and int(service['memswap_limit']) == int(service['mem_limit'])
        assert float(service['cpus']) > 0 and int(service['pids_limit']) > 0
        assert service['logging'] == {'driver':'json-file','options':{'max-size':'10m','max-file':'3'}}
        assert set(service['networks']) == ({'private', 'gateway'} if name == 'frontend' else {'private'})
        if name != 'frontend':
            assert not service.get('ports'), 'private service published'
        if name != 'postgres':
            assert not service.get('volumes'), 'unexpected runtime source/data bind'
    assert services['frontend']['ports'] == [{'mode':'ingress','host_ip':'127.0.0.1','target':80,'published':'8083','protocol':'tcp'}]
    assert config['volumes']['postgres_data']['name'] == 'ekosim_postgres_data'
    assert config['networks']['private']['name'] == 'ekosim_private' and config['networks']['private']['internal']
    assert config['networks']['gateway']['name'] == 'ekosim_gateway' and not config['networks']['gateway'].get('internal', False)
    assert services['simulator']['environment']['SIMULATION_IDLE_SECONDS'] == '900', 'simulation must pause when unused'
    for name in ('postgres', 'api', 'frontend'):
        assert services[name]['healthcheck']['interval'] == '30s', 'frequent health checks keep Docker busy'
    env = services['api']['environment']
    assert env['NODE_ENV'] == 'production' and env['DATABASE_TYPE'] == 'postgresql'
    assert env['CORS_ORIGIN'] == 'https://ekosim.bennyjohansson.dev'
    assert re.fullmatch(r'https://[a-z]{20}\.supabase\.co', env['SHARED_LOGIN_URL']), 'unexpected shared login address'
    assert env['SHARED_LOGIN_TOKEN_URL'] == 'http://ekosim-frontend:8081/auth/v1/token', 'login exchange must use the narrow path'
    assert env['PUBLIC_BASE_URL'] == env['CORS_ORIGIN'] + '/ekosim-app', 'public address and origin differ'
    assert env['SHARED_LOGIN_PUBLISHABLE_KEY'].startswith('sb_publishable_'), 'shared login key must be publishable'
    keys = json.loads(env['SHARED_LOGIN_JWKS'])['keys']
    assert keys and all(key['kty'] == 'EC' and key['kid'] and 'd' not in key for key in keys), 'shared login keys must be public'
    assert env['TRUSTED_PROXY_HOPS'] == '2', 'login limit would not count real visitors'
    secrets = [env['JWT_SECRET'], env['SESSION_SECRET'], env['POSTGRES_PASSWORD']]
    assert all(len(secret) >= 32 and 'fallback' not in secret and 'change' not in secret for secret in secrets), 'production secrets missing/weak'
    assert len(set(secrets)) == 3, 'auth/database secrets must be distinct'


if __name__ == '__main__':
    try:
        manifest = json.load(open(sys.argv[1])) if len(sys.argv) == 2 else None
        verify(json.load(sys.stdin), manifest)
    except (AssertionError, KeyError, TypeError, ValueError) as error:
        sys.exit('EkoSim production contract rejected: ' + str(error))
