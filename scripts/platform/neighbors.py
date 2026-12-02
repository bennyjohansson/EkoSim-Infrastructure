#!/usr/bin/env python3
"""Snapshot non-EkoSim identities without changing existing host workloads."""
import json
import subprocess

# Existing stopped FC metadata defect, inspected on 2026-12-01. Preserve its
# complete listed identity; never hide a running/new uninspectable container.
LEGACY_DEAD = {
    'e19d51f56db3a81b3260cee5455b3678af39369b20ef0c576340a8b1bdb27909':
        ['financialcopilot-prod-nginx-1', 'nginx:1.27-alpine', 'dead'],
}


def snapshot(run=subprocess.run):
    listing = run(['docker', 'ps', '-a', '--no-trunc', '--format', '{{.ID}}|{{.Names}}|{{.Image}}|{{.State}}'],
                  text=True, capture_output=True, check=True)
    result = []
    for line in listing.stdout.splitlines():
        identity, name, image, status = line.split('|')
        proc = run(['docker', 'inspect', identity], text=True, capture_output=True)
        if proc.returncode:
            if LEGACY_DEAD.get(identity) != [name, image, status]:
                raise ValueError('Uninspectable container prevents a reliable neighbor baseline')
            result.append([identity, name, image, status, 'known-uninspectable-dead'])
            continue
        item = json.loads(proc.stdout)[0]
        if item.get('Config', {}).get('Labels', {}).get('com.docker.compose.project') == 'ekosim':
            continue
        state = item['State']
        health = state.get('Health', {}).get('Status', 'none')
        if state['Status'] == 'running' and health not in ('healthy', 'none'):
            raise ValueError('Running neighbor is unhealthy')
        result.append([identity, name, image, status, item['Id'], item['Image'], state['Status'], health])
    return sorted(result)


if __name__ == '__main__':
    try:
        print(json.dumps(snapshot(), separators=(',', ':')))
    except (ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        raise SystemExit('Neighbor baseline rejected: ' + str(error))
