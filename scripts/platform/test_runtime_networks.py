import copy
import unittest
from verify_runtime import NAMES, verify_networks


class RuntimeNetworkTests(unittest.TestCase):
    def test_effective_private_and_frontend_gateway_boundaries(self):
        containers = {name:{'Id':letter*64} for name,letter in zip(NAMES.values(),'abcd')}
        networks = {
            'ekosim_private': {'Name':'ekosim_private','Driver':'bridge','Internal':True,'Containers':{v['Id']:{} for v in containers.values()}},
            'ekosim_gateway': {'Name':'ekosim_gateway','Driver':'bridge','Internal':False,'Containers':{containers[NAMES['frontend']]['Id']:{}}},
        }
        verify_networks(networks,containers)
        for fault in ('private-egress','gateway-internal','driver','foreign-private','foreign-gateway','missing-private','missing-gateway'):
            changed = copy.deepcopy(networks)
            if fault=='private-egress':changed['ekosim_private']['Internal']=False
            if fault=='gateway-internal':changed['ekosim_gateway']['Internal']=True
            if fault=='driver':changed['ekosim_private']['Driver']='host'
            if fault=='foreign-private':changed['ekosim_private']['Containers']['f'*64]={}
            if fault=='foreign-gateway':changed['ekosim_gateway']['Containers'][containers[NAMES['api']]['Id']]={}
            if fault=='missing-private':del changed['ekosim_private']['Containers'][containers[NAMES['api']]['Id']]
            if fault=='missing-gateway':changed['ekosim_gateway']['Containers']={}
            with self.subTest(fault=fault),self.assertRaises(AssertionError):verify_networks(changed,containers)
