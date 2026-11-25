"""Fixed one-shot native socket probe profile; offline construction only.

The collector connects socket1 to this PC, then stops its own channel. There
is no backend-host setter, TLS setter, firmware, PIN or movement command.
Native task ordering and the TCP route still require a separately owned test.
"""
from copy import deepcopy
import struct

import cbor2
import logging_collector_profile as collector

HOST, PORT, SOCKET = '192.168.50.10', 59747, 1
CONNECT, DISCONNECT, STOP = (5092, 1), (5092, 2), (5612, 2)


def commands(mode='connect'):
    if mode not in ('connect', 'disconnect'):
        raise ValueError('Only one fixed connect probe or owned disconnect cleanup')
    metadata = collector.decoder.model()
    methods = collector.decoder.method_index(metadata)
    connect, = methods[CONNECT]
    disconnect, = methods[DISCONNECT]
    stop, = methods[STOP]
    require = collector.decoder.require
    require(connect['family'] + '.' + connect['command'] == 'Network.ConnectToHost'
            and connect['loginLevels'] == ['IAUTHENTICATION_LEVEL_ADVANCED']
            and connect['inParams'] == [dict(name='socket', type='tINetwork_Socket'),
                dict(name='port', type='uint16'), dict(name='hostName', type='ascii', length='100')]
            and not connect['outParams'], 'Exact native network ABI required')
    require(stop['family'] + '.' + stop['command'] == 'GenericDataCollector.StopAcquisition'
            and not stop['outParams'], 'Exact collector stop ABI required')
    require(disconnect['family'] + '.' + disconnect['command'] == 'Network.Disconnect'
            and disconnect['inParams'] == [dict(name='socket', type='tINetwork_Socket')]
            and not disconnect['outParams'], 'Exact owned disconnect ABI required')
    operation = ((CONNECT, struct.pack('<IH100s', SOCKET, PORT, HOST.encode()), 'One native PC connection')
                 if mode == 'connect' else (DISCONNECT, struct.pack('<I', SOCKET), 'Disconnect only the owned socket'))
    inputs = (operation,
              (STOP, struct.pack('<I', collector.SLOT), 'Stop only this collector channel'))
    return [dict(desc=label, msgType=str(op[0]), subCmd=str(op[1]),
                 payload=data.hex(), expectedRsp='') for op, data, label in inputs]


def build_config(mode='connect'):
    document = deepcopy(cbor2.loads(collector.build_config()))
    document['nodes'][0]['commands'] = commands(mode)
    return cbor2.dumps(document)
