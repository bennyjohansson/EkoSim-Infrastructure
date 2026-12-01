import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


class WorkerTests(unittest.TestCase):
    def exercise(self, failed=False, changed=False, terminated=False, offline=False, archive_fault=None):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            stage = root/'123'
            scripts = stage/'scripts'/'platform'
            scripts.mkdir(parents=True)
            stage.chmod(0o755)
            (stage/'platform').mkdir()
            for name in ['platform/compose.yml', 'platform/nginx.conf', 'platform/sources.json']:
                (stage/name).write_text('synthetic\n')
            source = Path(__file__).resolve().parent
            for name in ['worker.sh', 'release_manifest.py']:
                shutil.copy(source/name, scripts/name)
            (scripts/'deploy.sh').write_text('''#!/usr/bin/env bash
set -eu
sleep 0.3
printf 'apply\\n' >> "$CDD_TEST_COUNT"
exit "${CDD_TEST_RESULT:-0}"
''')
            manifest = {
                'infra_commit': 'a'*40, 'engine_commit': 'b'*40, 'web_commit': 'c'*40,
                'engine_image': 'ghcr.io/bennyjohansson/ekosim-engine@sha256:'+'a'*64,
                'api_image': 'ghcr.io/bennyjohansson/ekosim-api@sha256:'+'b'*64,
                'frontend_image': 'ghcr.io/bennyjohansson/ekosim-frontend@sha256:'+'c'*64,
                'postgres_image': 'ghcr.io/bennyjohansson/ekosim-postgres@sha256:'+'d'*64,
                'env_sha256': 'a'*64, 'previous': 'initial',
            }
            if offline:
                archive = stage/'images.tar.gz'
                archive.write_bytes(b'synthetic-image-archive')
                manifest['archive_sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
                manifest.update({component+'_image_id':'sha256:'+letter*64 for component,letter in zip(('engine','api','frontend','postgres'),'abcd')})
                if archive_fault == 'hash': archive.write_bytes(b'changed')
                if archive_fault == 'mode': archive.chmod(0o666)
                if archive_fault == 'symlink':
                    archive.rename(stage/'other.tar.gz')
                    archive.symlink_to(stage/'other.tar.gz')
            (stage/'release.json').write_text(json.dumps(manifest))
            fingerprint = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            approval = 'APPROVE '+fingerprint
            bin_dir = root/'bin'
            bin_dir.mkdir()
            docker = bin_dir/'docker'
            docker.write_text('#!/usr/bin/env bash\n[[ ${EKOSIM_TEST_OFFLINE:-0} != 1 ]] || exit 90\ncat >/dev/null\n')
            docker.chmod(0o755)
            env = dict(os.environ, PATH=str(bin_dir)+':'+os.environ['PATH'], EKOSIM_RELEASE_ROOT=str(root),
                       EKOSIM_RELEASE_POLLS='1', EKOSIM_RELEASE_POLL_SECONDS='0.01', CDD_TEST_COUNT=str(root/'count'),
                       CDD_TEST_RESULT='1' if failed else '0', EKOSIM_TEST_OFFLINE='1' if offline else '0')
            token = '' if offline else 'synthetic-registry-token'
            command = ['bash', str(scripts/'worker.sh'), 'start', str(stage), approval, str(root), fingerprint]
            if archive_fault:
                denied = subprocess.run(command, env=env, input='', text=True, capture_output=True, timeout=10)
                self.assertNotEqual(denied.returncode, 0)
                self.assertFalse((root/'count').exists())
                self.assertFalse((stage/'docker-config').exists())
                return
            if terminated:
                env['EKOSIM_RELEASE_POLLS'] = '360'
                observer = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                observer.stdin.write(token)
                observer.stdin.close()
                deadline = time.monotonic()+5
                while not (stage/'worker.started').exists() and time.monotonic()<deadline:
                    time.sleep(0.01)
                self.assertTrue((stage/'worker.started').exists())
                observer.terminate()
                observer.wait(timeout=5)
                observer.stdout.close()
                observer.stderr.close()
                # A concurrent new observer reconnects to the same real worker.
                reconnect = subprocess.run(command, env=env, input=token, text=True, capture_output=True, timeout=10)
                self.assertEqual(reconnect.returncode, 0, reconnect.stderr)
            else:
                first = subprocess.run(command, env=env, input=token, text=True, capture_output=True, timeout=10)
                self.assertEqual(first.returncode, 3, first.stderr)
            # The SSH/start client is gone; the real detached child must finish.
            deadline=time.monotonic()+5
            while (stage/'status').read_text().strip() == 'running' and time.monotonic()<deadline:
                time.sleep(0.05)
            if changed:
                (scripts/'deploy.sh').write_text('echo changed\n')
            again = subprocess.run(command, env=env, input=token, text=True, capture_output=True, timeout=10)
            self.assertEqual((root/'count').read_text().splitlines(), ['apply'])
            self.assertFalse((stage/'docker-config').exists())
            if failed or changed:
                self.assertNotEqual(again.returncode, 0)
            else:
                self.assertEqual(again.returncode, 0, again.stderr)
                self.assertIn('succeeded', again.stdout)

    def test_detached_success_reconnects_without_redeployment(self):
        self.exercise()

    def test_failed_release_cannot_be_retried_by_same_run(self):
        self.exercise(failed=True)

    def test_changed_protected_script_cannot_reuse_run(self):
        self.exercise(changed=True)

    def test_terminated_client_and_concurrent_reconnect_apply_once(self):
        self.exercise(terminated=True)

    def test_offline_archive_detaches_and_reconnects_without_credentials(self):
        self.exercise(offline=True, terminated=True)

    def test_offline_changed_archive_hash_mode_or_symlink_is_denied_before_apply(self):
        for fault in ('hash','mode','symlink'):
            with self.subTest(fault=fault):
                self.exercise(offline=True, archive_fault=fault)
