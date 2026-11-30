#!/usr/bin/env python3
import hashlib
import json
import re
import sys

FIELDS = ['infra_commit', 'engine_commit', 'web_commit', 'engine_image', 'api_image',
          'frontend_image', 'postgres_image', 'env_sha256', 'previous']


def validate(raw, approval):
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or set(manifest) != set(FIELDS) or not all(isinstance(v, str) for v in manifest.values()):
        raise ValueError('manifest fields/types differ')
    for key in FIELDS[:3]:
        if not re.fullmatch('[a-f0-9]{40}', manifest[key]):
            raise ValueError('source must be a full SHA')
    for component in ['engine', 'api', 'frontend', 'postgres']:
        if not re.fullmatch(re.escape('ghcr.io/bennyjohansson/ekosim-' + component) + '@sha256:[a-f0-9]{64}', manifest[component + '_image']):
            raise ValueError('component must be app-owned immutable digest')
    if not re.fullmatch('[a-f0-9]{64}', manifest['env_sha256']):
        raise ValueError('environment hash must be SHA-256')
    if manifest['previous'] != 'initial' and not re.fullmatch('sha256:[a-f0-9]{64}(,sha256:[a-f0-9]{64}){3}', manifest['previous']):
        raise ValueError('previous must be initial or exact engine,api,frontend,postgres image IDs')
    fingerprint = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if approval != 'APPROVE ' + fingerprint:
        raise ValueError('exact manifest approval differs')
    return manifest, fingerprint


if __name__ == '__main__':
    try:
        manifest, fingerprint = validate(open(sys.argv[1]).read(), sys.argv[2])
        print('\n'.join([manifest[key] for key in FIELDS] + [fingerprint]))
    except (ValueError, KeyError, TypeError, IndexError) as error:
        sys.exit('EkoSim manifest rejected: ' + str(error))
