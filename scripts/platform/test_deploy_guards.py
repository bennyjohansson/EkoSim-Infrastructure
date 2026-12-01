import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

SOURCE = (Path(__file__).parent/'deploy.sh').read_text()


class DeploymentGuardTests(unittest.TestCase):
    def test_environment_hash_rechecked_before_apply_and_final_release_record(self):
        definition = re.search(r'^assert_environment\(\) \{.*?^\}', SOURCE, re.M|re.S).group()
        with tempfile.TemporaryDirectory() as temp:
            envfile = Path(temp)/'.env'
            envfile.write_text('SYNTHETIC=value\n')
            digest = hashlib.sha256(envfile.read_bytes()).hexdigest()
            script = '\n'.join(['set -euo pipefail', 'fail() { echo "$*" >&2; exit 1; }', definition,
                                f'release=(); release[7]={digest}', 'assert_environment',
                                'printf "SYNTHETIC=changed\\n" > .env', 'assert_environment', 'echo MUTATION_REACHED'])
            result = subprocess.run(['bash','-c',script], cwd=temp, text=True,capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('environment changed',result.stderr)
            self.assertNotIn('MUTATION_REACHED',result.stdout)
        self.assertIn('assert_environment\ncompose up',SOURCE)
        self.assertIn('assert_environment\ninstall -m 600',SOURCE)

    def test_archive_image_ids_and_all_source_labels_are_enforced(self):
        begin = SOURCE.index('images=("$EKOSIM_ENGINE_IMAGE"')
        end = SOURCE.index('\ncompose config --format json',begin)
        guard = SOURCE[begin:end]
        ids = ['sha256:'+letter*64 for letter in 'defg']
        prelude = '''set -euo pipefail
fail() { echo "$*" >&2; exit 1; }
archive_hash=nonempty
release=(); release[0]=infra; release[1]=engine; release[2]=web
docker() {
  local format="$4" image="$5" component
  case "$image" in
    "$EKOSIM_ENGINE_IMAGE") component=engine;;
    "$EKOSIM_API_IMAGE") component=api;;
    "$EKOSIM_FRONTEND_IMAGE") component=frontend;;
    "$EKOSIM_POSTGRES_IMAGE") component=postgres;;
    *) exit 90;;
  esac
  case "$format" in
    '{{.Id}}') [[ "$GUARD_FAULT" != id ]] && echo "$image" || echo wrong;;
    *org.opencontainers.image.revision*) [[ "$GUARD_FAULT" != infra ]] && echo infra || echo wrong;;
    *io.ekosim.engine.commit*) [[ "$GUARD_FAULT" != engine ]] && echo engine || echo wrong;;
    *io.ekosim.web.commit*) [[ "$GUARD_FAULT" != web ]] && echo web || echo wrong;;
    *io.ekosim.component*) [[ "$GUARD_FAULT" != component ]] && echo "$component" || echo wrong;;
    *) exit 91;;
  esac
}
'''
        env = dict(os.environ, **dict(zip(['EKOSIM_ENGINE_IMAGE','EKOSIM_API_IMAGE','EKOSIM_FRONTEND_IMAGE','EKOSIM_POSTGRES_IMAGE'],ids)))
        for fault in ('','id','infra','engine','web','component'):
            result = subprocess.run(['bash','-c',prelude+'\n'+guard+'\necho APPLY_REACHED'],env=dict(env,GUARD_FAULT=fault),text=True,capture_output=True)
            with self.subTest(fault=fault):
                if fault:
                    self.assertNotEqual(result.returncode,0)
                    self.assertNotIn('APPLY_REACHED',result.stdout)
                else:
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn('APPLY_REACHED',result.stdout)
