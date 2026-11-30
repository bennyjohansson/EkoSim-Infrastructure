#!/usr/bin/env python3
"""Print only non-EkoSim container IDs/images/running/health as a stable baseline."""
import json
import subprocess
ids = subprocess.check_output(['docker', 'ps', '-aq', '--no-trunc'], text=True).split()
result = []
for identity in ids:
    # Known daemon ghost entries are irrelevant to EkoSim neighbors; fail on a new one.
    proc = subprocess.run(['docker', 'inspect', identity], text=True, capture_output=True)
    if proc.returncode:
        raise SystemExit('Uninspectable container prevents a reliable neighbor baseline')
    item = json.loads(proc.stdout)[0]
    if item.get('Config', {}).get('Labels', {}).get('com.docker.compose.project') == 'ekosim':
        continue
    state = item['State']
    result.append([item['Id'], item['Image'], state['Status'], state.get('Health', {}).get('Status', 'none')])
print(json.dumps(sorted(result), separators=(',', ':')))
