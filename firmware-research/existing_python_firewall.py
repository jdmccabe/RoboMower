"""Read existing effective Python TCP allowances. Never changes Windows policy."""
import asyncio
import ctypes
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

from paused_wifi_identity_observer import network as fixed_network


def require(value, message):
    if not value:
        raise RuntimeError(message)


def actual_program():
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer))
    require(0 < length < len(buffer), 'Actual Python process image unavailable')
    return str(Path(buffer.value).resolve())


def matching_rule(document, config, program):
    require(fixed_network(**config) == config, 'Canonical fixed private network required')
    require(type(document) is dict and type(document.get('rules')) is list,
            'Existing effective firewall policy unavailable')
    require(document.get('bind') == config['bind'] and document.get('profile') in ('Public', 'Private'),
            'Listener does not have a supported active network profile')
    require(str(Path(document.get('program', '')).resolve()).casefold() == str(Path(program).resolve()).casefold(),
            'Policy query does not describe the actual Python image')
    for rule in document['rules']:
        if (type(rule) is dict and rule.get('enabled') is True and rule.get('direction') == 'Inbound'
                and rule.get('action') == 'Allow' and type(rule.get('name')) is str
                and document['profile'] in rule.get('profiles', [])
                and rule.get('protocol') == 'TCP' and rule.get('local_ports') == ['Any']
                and rule.get('remote_ports') == ['Any'] and rule.get('local_addresses') == ['Any']
                and rule.get('remote_addresses') == ['Any']):
            return rule['name']
    raise RuntimeError('No existing effective TCP allowance matches the actual Python process and active profile')


def inspect_policy(config):
    fixed_network(**config)
    program = actual_program()
    # Both values are trusted local process/network data, quoted as literal
    # PowerShell strings. This command contains only read-only Get operations.
    quote = lambda value: "'"+value.replace("'", "''")+"'"
    command = r"""
$ErrorActionPreference='Stop'
$program=PROGRAM_LITERAL
$bind=BIND_LITERAL
$address=@(Get-NetIPAddress -AddressFamily IPv4 -IPAddress $bind)
if ($address.Count -ne 1) { throw 'Expected one listener interface' }
$profile=@(Get-NetConnectionProfile -InterfaceIndex $address[0].InterfaceIndex)
if ($profile.Count -ne 1) { throw 'Expected one active network profile' }
$rules=@(Get-NetFirewallApplicationFilter -Program $program -PolicyStore ActiveStore | Get-NetFirewallRule | ForEach-Object {
    $rule=$_
    $port=@($rule | Get-NetFirewallPortFilter)
    $scope=@($rule | Get-NetFirewallAddressFilter)
    if ($port.Count -eq 1 -and $scope.Count -eq 1) {
        [pscustomobject]@{
            name=$rule.Name; enabled=([string]$rule.Enabled -eq 'True'); direction=[string]$rule.Direction;
            action=[string]$rule.Action; profiles=@(([string]$rule.Profile -split ',\s*'));
            protocol=[string]$port[0].Protocol; local_ports=@($port[0].LocalPort); remote_ports=@($port[0].RemotePort);
            local_addresses=@($scope[0].LocalAddress); remote_addresses=@($scope[0].RemoteAddress)
        }
    }
})
[pscustomobject]@{program=$program;bind=$bind;profile=[string]$profile[0].NetworkCategory;rules=$rules} | ConvertTo-Json -Depth 7 -Compress
""".replace('PROGRAM_LITERAL', quote(program)).replace('BIND_LITERAL', quote(config['bind']))
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, check=True, timeout=30,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    document = json.loads(result.stdout)
    rule = matching_rule(document, config, program)
    return dict(observed_at=datetime.now(timezone.utc).isoformat(), actual_program=program,
                bind=config['bind'], profile=document['profile'], matching_rule=rule,
                policy_changed=False, connectivity_proven=False)


class ExistingPythonAllowance:
    """The fixed observer uses this same venv launcher and base Python image."""
    def __init__(self, run, config):
        self.run, self.config, self.started = Path(run), dict(config), False

    async def start(self):
        require(not self.started, 'Existing-policy admission cannot be replayed')
        self.started = True
        self.run.mkdir()
        witness = await asyncio.to_thread(inspect_policy, self.config)
        (self.run/'existing-policy.json').write_text(json.dumps(witness, indent=2)+'\n')

    async def close(self):
        if self.run.is_dir():
            (self.run/'firewall-state.json').write_text(json.dumps(dict(
                phase='existing_policy_unchanged', policy_changed=False,
                temporary_rule_created=False, temporary_rule_removed=False))+'\n')
