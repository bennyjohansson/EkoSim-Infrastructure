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
    def test_effective_compose_contract(self):
        env=dict(os.environ,POSTGRES_PASSWORD='p'*40,JWT_SECRET='j'*40,SESSION_SECRET='s'*40)
        for component in ['ENGINE','API','FRONTEND','POSTGRES']:
            env['EKOSIM_'+component+'_IMAGE']='ghcr.io/bennyjohansson/ekosim-'+component.lower()+'@sha256:'+'a'*64
        config=json.loads(subprocess.check_output(['docker','compose','-f',str(ROOT/'platform/compose.yml'),'config','--format','json'],env=env,text=True))
        verify(config)
        for fault in ['port','auth','source','network']:
            changed=copy.deepcopy(config)
            if fault=='port':changed['services']['api']['ports']=[{'target':3001,'published':'3001'}]
            if fault=='auth':changed['services']['api']['environment']['NODE_ENV']='development'
            if fault=='source':changed['services']['simulator']['volumes']=[{'source':'/tmp','target':'/app','type':'bind'}]
            if fault=='network':changed['networks']['private']['internal']=False
            with self.subTest(fault=fault),self.assertRaises(AssertionError):verify(changed)
