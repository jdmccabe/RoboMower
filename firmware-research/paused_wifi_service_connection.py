"""Paused-aware connection transaction; same fixed scope and exact cleanup."""
import inspect
import textwrap
import prepare_paused_wifi_service as patch
from paused_wifi_service_install import DIAG_SHA, isolated

protocol = isolated('stock_wifi_service_connection.py', '_paused_wifi_transaction')
protocol.patch, protocol.IMAGE_SHA = patch, DIAG_SHA
# The complete launcher performs three128-block image checks (before the
# firewall, after approval, and after the exchange), totaling522 RPCs with
# identity/state/auth/cleanup. The old450 cap covered only the inner transaction.
# Change only this isolated class's finite budget; the operation allowlist and
# each one-shot mutation/authentication limit remain untouched.
budget_source = textwrap.dedent(inspect.getsource(protocol.ConnectionSession.prepare_request))
protocol.require(budget_source.count('<= 450') == 1, 'Exact original RPC-budget predicate required')
protocol.CONNECTION_RPC_BUDGET = 600
exec(compile(budget_source.replace('<= 450','<= CONNECTION_RPC_BUDGET'),
             str(patch.original.ROOT/'stock_wifi_service_connection.py')+'[full-launch-budget]', 'exec'), protocol.__dict__)
protocol.ConnectionSession.prepare_request = protocol.prepare_request


def admit(snapshot, login, *, after=False):
    rows, specs = snapshot['queries'], protocol.definitions()['methods']
    protocol.require(len(rows) == len(specs), 'Complete native preflight required')
    for row, spec in zip(rows,specs,strict=True):
        gate = spec['gate']
        value = (row.get('values') or {}).get(gate['field'],{}).get('value')
        kind = bool if spec['outputs'][0][1] == 'bool' else int
        protocol.require(row.get('name') == spec['name'] and type(row.get('result')) is int
                         and row['result'] == 0 and type(value) is kind, 'Native preflight result or type differs')
        if gate['id'] == 'state':
            protocol.require(value in (2,5), 'Quiescent Paused/Stopped required')
            continue
        if gate['id'] == 'operator': continue
        if after and gate['id'] == 'connection':
            protocol.require(value in (0,2), 'Unexpected post-connection state')
            continue
        expected = login if gate['id'] == 'login' else gate.get('equals')
        protocol.require(value == expected if expected is not None else gate['minimum'] <= value <= gate['maximum'],
                         'Required native condition failed: '+gate['id'])


protocol.admit = admit
_check = protocol.check_connection


class IdentityRequired:
    def __init__(self, observer):
        self.observer, self.target = observer, observer.target

    async def start(self): return await self.observer.start()
    async def close(self): return await self.observer.close()
    async def result(self):
        result = await self.observer.result()
        protocol.require(type(result.get('serial_number')) is int and result['serial_number'] == protocol.SERIAL,
                         'Expected LAN mower serial was not verified')
        return result


async def check_connection(session,key,observer,record,persist):
    return await _check(session,key,IdentityRequired(observer),record,persist)


protocol.check_connection = check_connection
