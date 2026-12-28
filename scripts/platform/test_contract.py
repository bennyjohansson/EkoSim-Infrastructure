import re
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unittest
from release_manifest import validate
from verify_config import verify

ROOT=Path(__file__).resolve().parents[2]
class ContractTests(unittest.TestCase):
    def setUp(self):
        self.manifest={
            'infra_commit':'a'*40,'engine_commit':'b'*40,'web_commit':'c'*40,
            'env_sha256':'d'*64,'previous':'initial',
            **{k+'_image':'ghcr.io/bennyjohansson/ekosim-'+k+'@sha256:'+'e'*64 for k in ['engine','api','frontend','postgres']}}
        self.approval='APPROVE '+hashlib.sha256(json.dumps(self.manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    def test_exact_manifest(self):
        self.assertEqual(validate(json.dumps(self.manifest),self.approval)[0],self.manifest)
    def test_each_changed_field_rejects(self):
        for key,value in self.manifest.items():
            changed=dict(self.manifest);changed[key]=value+'0'
            with self.subTest(key=key),self.assertRaises(ValueError): validate(json.dumps(changed),self.approval)
    def test_production_schema_contains_no_seeded_credentials(self):
        seed=(ROOT/'platform/003_production_seed.sql').read_text().lower()
        self.assertNotIn('insert into users',seed)
        self.assertNotIn('password_hash',seed)
        dockerfile=(ROOT/'dockerfiles/platform-postgres.Dockerfile').read_text()
        self.assertIn('003_production_seed.sql /docker-entrypoint-initdb.d/003_seed_data.sql',dockerfile)
    def test_nginx_allows_only_the_login_project(self):
        nginx=(ROOT/'platform/nginx.conf').read_text()
        compose=(ROOT/'platform/compose.yml').read_text()
        login=re.search(r'SHARED_LOGIN_URL: (https://\S+)',compose).group(1)
        self.assertEqual(set(re.findall(r'https://[\w.$-]+',nginx)),{'https://$login_host'})
        self.assertEqual(re.findall(r'set \$login_host (\S+);',nginx),[login.removeprefix('https://')])
        self.assertIn("script-src 'self';",nginx)
        self.assertIn("connect-src 'self';",nginx)
        self.assertNotRegex(compose,r'ports:.*8081')

    def test_effective_compose_contract(self):
        env=dict(os.environ,POSTGRES_PASSWORD='p'*40,JWT_SECRET='j'*40,SESSION_SECRET='s'*40)
        for component in ['ENGINE','API','FRONTEND','POSTGRES']:
            env['EKOSIM_'+component+'_IMAGE']='ghcr.io/bennyjohansson/ekosim-'+component.lower()+'@sha256:'+'a'*64
        config=json.loads(subprocess.check_output(['docker','compose','-f',str(ROOT/'platform/compose.yml'),'config','--format','json'],env=env,text=True))
        verify(config)
        for fault in ['port','auth','source','network','private-egress','gateway-internal','secret-login-key','private-jwk']:
            changed=copy.deepcopy(config)
            if fault=='port':changed['services']['api']['ports']=[{'target':3001,'published':'3001'}]
            if fault=='auth':changed['services']['api']['environment']['NODE_ENV']='development'
            if fault=='source':changed['services']['simulator']['volumes']=[{'source':'/tmp','target':'/app','type':'bind'}]
            if fault=='network':changed['networks']['private']['internal']=False
            if fault=='private-egress':changed['services']['api']['networks']['gateway']={}
            if fault=='secret-login-key':changed['services']['api']['environment']['SHARED_LOGIN_PUBLISHABLE_KEY']='sb_secret_synthetic'
            if fault=='private-jwk':changed['services']['api']['environment']['SHARED_LOGIN_JWKS']='{"keys":[{"kty":"EC","kid":"k","d":"synthetic"}]}'
            if fault=='gateway-internal':changed['networks']['gateway']['internal']=True
            with self.subTest(fault=fault),self.assertRaises(AssertionError):verify(changed)

    def test_complete_offline_manifest_binds_ids_and_archive(self):
        offline = dict(self.manifest, archive_sha256='f'*64)
        offline.update({component+'_image_id':'sha256:'+letter*64 for component,letter in zip(('engine','api','frontend','postgres'),'abcd')})
        approval = 'APPROVE '+hashlib.sha256(json.dumps(offline,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(validate(json.dumps(offline),approval)[0],offline)
        for field in ('archive_sha256','engine_image_id','api_image_id','frontend_image_id','postgres_image_id'):
            missing = dict(offline); del missing[field]
            with self.subTest(missing=field), self.assertRaises(ValueError):
                validate(json.dumps(missing),approval)
            changed = dict(offline); changed[field] = 'changed'
            with self.subTest(changed=field), self.assertRaises(ValueError):
                validate(json.dumps(changed),approval)

    def test_offline_compose_accepts_only_bound_image_ids(self):
        env=dict(os.environ,POSTGRES_PASSWORD='p'*40,JWT_SECRET='j'*40,SESSION_SECRET='s'*40)
        manifest = {'archive_sha256':'f'*64}
        for component,letter in zip(('engine','api','frontend','postgres'),'abcd'):
            image_id = 'sha256:'+letter*64
            manifest[component+'_image_id'] = image_id
            env['EKOSIM_'+component.upper()+'_IMAGE'] = image_id
        config=json.loads(subprocess.check_output(['docker','compose','-f',str(ROOT/'platform/compose.yml'),'config','--format','json'],env=env,text=True))
        verify(config,manifest)
        config['services']['api']['image']='sha256:'+'f'*64
        with self.assertRaises(AssertionError):verify(config,manifest)
