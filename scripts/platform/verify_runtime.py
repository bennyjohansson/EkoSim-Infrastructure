#!/usr/bin/env python3
import json
import subprocess
import sys
NAMES={'postgres':'ekosim-postgres','simulator':'ekosim-backend','api':'ekosim-api','frontend':'ekosim-frontend'}


def verify(config, containers, images):
    for service, desired in config['services'].items():
        actual = containers[NAMES[service]]
        assert actual['State']['Status'] == 'running' and not actual['State']['OOMKilled']
        assert actual['RestartCount'] == 0, 'unexpected restart during admission'
        if service != 'simulator':
            assert actual['State'].get('Health',{}).get('Status') == 'healthy'
        assert actual['Image'] == images[desired['image']] and actual['Config']['Image'] == desired['image']
        host = actual['HostConfig']
        assert host['Memory'] == int(desired['mem_limit']) and host['MemorySwap'] == int(desired['memswap_limit'])
        assert host['NanoCpus'] == int(float(desired['cpus'])*1e9) and host['PidsLimit'] == desired['pids_limit']
        assert host['LogConfig'] == {'Type':'json-file','Config':{'max-size':'10m','max-file':'3'}}
        assert set(actual['NetworkSettings']['Networks']) == ({'ekosim_private', 'ekosim_gateway'} if service == 'frontend' else {'ekosim_private'})
        if service == 'postgres':
            assert len(actual['Mounts']) == 1 and actual['Mounts'][0]['Name'] == 'ekosim_postgres_data'
            assert actual['Mounts'][0]['Destination'] == '/var/lib/postgresql/data'
        else:
            assert not actual['Mounts'], 'unexpected mount'


if __name__ == '__main__':
    try:
        config=json.load(sys.stdin)
        containers={c['Name'].lstrip('/'):c for c in json.loads(subprocess.check_output(['docker','inspect']+list(NAMES.values())))}
        images={s['image']:json.loads(subprocess.check_output(['docker','image','inspect',s['image']]))[0]['Id'] for s in config['services'].values()}
        verify(config,containers,images)
    except (AssertionError,KeyError,TypeError,ValueError) as error:
        sys.exit('EkoSim runtime contract rejected: '+str(error))
