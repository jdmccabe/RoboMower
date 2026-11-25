"""Rebind the complete fixed launcher suite to subnet identity discovery."""
from pathlib import Path
import types

path=Path(__file__).with_name('test_stock_wifi_service_probe.py')
source=path.read_text()
assert source.count('import stock_wifi_service_probe as host')==1
source=source.replace('import stock_wifi_service_probe as host','from paused_wifi_service_probe import host')
source=source.replace('client_ip','client_network').replace('--client-ip','--client-network')
source=source.replace("'192.168.20.3'","'192.168.20.0/24'")
fixture=types.ModuleType('_paused_probe_checks');fixture.__file__=str(path)
exec(compile(source,str(path)+'[paused-subnet-fixture]','exec'),fixture.__dict__)
AdmissionTests,ProbeTests,FirewallTests=fixture.AdmissionTests,fixture.ProbeTests,fixture.FirewallTests
