"""Existing transaction fixtures rebound to this image and explicit Paused policy."""
from pathlib import Path
import types
import unittest
from unittest.mock import Mock

from paused_wifi_service_connection import protocol

path=Path(__file__).with_name('test_stock_wifi_service_connection.py')
source=path.read_text()
assert source.count('import stock_wifi_service_connection as protocol')==1
assert source.count("'paused'")==2
source=source.replace('import stock_wifi_service_connection as protocol','from paused_wifi_service_connection import protocol')
source=source.replace("'paused'","'operating'")
assert source.count("'operating': ((4586, 2), 5)")==1
source=source.replace("'operating': ((4586, 2), 5)","'operating': ((4586, 2), 6)")
anchor="self.reply = {'status': 'WIFI_VERSION_READ_VERIFIED', 'version': protocol.VERSION}"
assert source.count(anchor)==1
source=source.replace(anchor,anchor[:-1]+", 'serial_number': protocol.SERIAL}")
fixture=types.ModuleType('_paused_transaction_checks');fixture.__file__=str(path)
exec(compile(source,str(path)+'[paused-identity-fixture]','exec'),fixture.__dict__)
Peer=fixture.Peer
SessionScopeTests,TransactionTests=fixture.SessionScopeTests,fixture.TransactionTests


class PausedIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def test_paused_driver_released_passes_without_retagging_state(self):
        peer,observer=Peer(),fixture.Observer()
        peer.values[(4586,2)]=5
        result=await protocol.check_connection(peer,Mock(sign=Mock(return_value=b'\x55'*256)),observer,{},lambda:None)
        self.assertEqual(result['status'],'SERVICE_WIFI_CONNECTION_VERIFIED_CLEAN')
        rows={r['name']:r for r in result['before_state']['queries']}
        self.assertEqual(rows['MowerApp.GetState']['values']['mowerState']['value'],5)
        self.assertEqual(peer.values[(4586,2)],5)

    async def test_missing_or_wrong_tcp_serial_cannot_pass_and_endpoint_is_restored(self):
        for serial in (None,True,protocol.SERIAL+1):
            peer,observer,record=Peer(),fixture.Observer(),{}
            observer.reply['serial_number']=serial
            with self.assertRaisesRegex(RuntimeError,'LAN mower serial'):
                await protocol.check_connection(peer,Mock(sign=Mock(return_value=b'\x55'*256)),observer,record,lambda:None)
            self.assertEqual(peer.endpoint,protocol.ORIGINAL)
            self.assertEqual(peer.level,0)
            self.assertEqual(record['status'],'SERVICE_WIFI_CONNECTION_FAILED_CLEAN')


class BudgetTests(unittest.TestCase):
    def test_full_launcher_budget_is_still_finite(self):
        peer=Peer()
        request=fixture.frame(peer.channel,b'\0\xaf'+fixture.struct.pack('<HHH',96,0,0))
        self.assertEqual(protocol.CONNECTION_RPC_BUDGET,600)
        for _ in range(600):peer.prepare_request(request)
        with self.assertRaisesRegex(RuntimeError,'RPC budget exceeded'):peer.prepare_request(request)
        self.assertFalse(peer.sent)


if __name__=='__main__':unittest.main(verbosity=2)
