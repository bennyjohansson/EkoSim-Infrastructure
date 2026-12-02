import json
from subprocess import CompletedProcess
import unittest
from neighbors import LEGACY_DEAD, snapshot


class NeighborTests(unittest.TestCase):
    def run_snapshot(self, listing, objects):
        def run(args, **kwargs):
            if args[1] == 'ps':
                return CompletedProcess(args, 0, listing, '')
            item = objects.get(args[-1])
            return CompletedProcess(args, 0 if item else 1, json.dumps([item]) if item else '', '')
        return snapshot(run)

    def test_exact_known_stopped_ghost_remains_in_baseline(self):
        identity, (name, image, state) = next(iter(LEGACY_DEAD.items()))
        line = '|'.join([identity, name, image, state])
        self.assertEqual(self.run_snapshot(line, {}), [[identity, name, image, state, 'known-uninspectable-dead']])
        for changed in [line.replace('dead', 'running'), line.replace(identity, 'a'*64), line.replace(image, 'nginx:latest')]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.run_snapshot(changed, {})

    def test_running_and_held_resources_are_inspected_and_changes_are_visible(self):
        container = {'Id':'a'*64, 'Image':'sha256:'+'b'*64, 'Config':{'Labels':{}}, 'State':{'Status':'running','Health':{'Status':'healthy'}}}
        listing = '|'.join(['a'*64, 'neighbor', 'image:tag', 'running'])
        before = self.run_snapshot(listing, {'a'*64:container})
        container['Image'] = 'sha256:'+'c'*64
        self.assertNotEqual(before, self.run_snapshot(listing, {'a'*64:container}))
        container['State']['Health']['Status'] = 'unhealthy'
        with self.assertRaises(ValueError):
            self.run_snapshot(listing, {'a'*64:container})
        container['State'] = {'Status':'exited'}
        held = self.run_snapshot(listing.replace('running','exited'), {'a'*64:container})
        self.assertEqual(held[0][-2:], ['exited','none'])

    def test_only_app_owned_containers_are_excluded(self):
        container = {'Id':'a'*64, 'Image':'sha256:'+'b'*64, 'Config':{'Labels':{'com.docker.compose.project':'ekosim'}}, 'State':{'Status':'running'}}
        listing = '|'.join(['a'*64, 'ekosim-api', 'image:tag', 'running'])
        self.assertEqual(self.run_snapshot(listing, {'a'*64:container}), [])
        container['Config']['Labels'] = {'com.docker.compose.project':'other'}
        self.assertEqual(len(self.run_snapshot(listing, {'a'*64:container})), 1)
