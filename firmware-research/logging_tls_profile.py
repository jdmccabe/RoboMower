"""Three fixed collector programs for a temporary private-LAN TLS diagnostic."""
from copy import deepcopy
import struct

import cbor2
import logging_collector_profile as collector
import logging_network_profile as network

TLS = (5092, 9)
MODES = ('tls_off', 'tls_on', 'disconnect')


def commands(mode):
    if mode not in MODES:
        raise ValueError('Only the fixed socket1 TLS pair or owned disconnect is available')
    methods = collector.decoder.method_index(collector.decoder.model())
    setter, = methods[TLS]
    collector.decoder.require(setter['family'] + '.' + setter['command'] == 'Network.SetTlsEnabled'
        and setter['inParams'] == [dict(name='socket', type='tINetwork_Socket'), dict(name='tlsEnabled', type='bool')]
        and setter['outParams'] == [] and setter['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED'],
        'Exact native volatile TLS setter ABI required')
    if mode == 'disconnect':
        return network.commands('disconnect')
    return [dict(desc='Temporary socket1 TLS flag', msgType=str(TLS[0]), subCmd=str(TLS[1]),
                 payload=struct.pack('<I?', 1, mode == 'tls_on').hex(), expectedRsp=''),
            network.commands('disconnect')[-1]]


def build_config(mode):
    document = deepcopy(cbor2.loads(collector.build_config()))
    document['nodes'][0]['commands'] = commands(mode)
    return cbor2.dumps(document)
