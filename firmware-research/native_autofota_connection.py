"""One public LAN identity exchange through the exact corrected Service guard.

No installer, PIN helper or TCP authentication. Reuses existing Windows policy
only if a fresh query matches the actual Python image and active profile.
"""
import native_autofota_install as install
import prepare_native_autofota_guard as patch
from existing_python_firewall import ExistingPythonAllowance

connection = install.isolated('paused_wifi_service_connection.py', '_native_autofota_connection_policy')
protocol = connection.protocol
protocol.patch, protocol.IMAGE_SHA = patch, install.DIAG_SHA

launcher = install.isolated('paused_wifi_service_probe.py', '_native_autofota_connection_launcher')
launcher.protocol = protocol
host = launcher.host
host.PRIVATE = install.ROOT/'private/native-autofota-connection-20261114'
host.PLAN, host.PLAN_DIGEST = host.PRIVATE/'plan-v2.json', host.PRIVATE/'plan-v2.sha256'
host.CLAIM = host.PRIVATE/'live-attempt.json'
host.PROOFS = tuple(host.PROOFS)+('docs/verification/native-autofota-workers-2026-11-14.json',
                                'docs/verification/native-autofota-host-admission-2026-11-14.json')
host.ConnectionSession, host.verify, host.check_connection = protocol.ConnectionSession, protocol.verify, protocol.check_connection
host.ScopedFirewall = ExistingPythonAllowance
previous = host.prepared


def prepared(config):
    install.preparation()
    result = previous(config)
    checks = {}
    for name, count in (('connection-checks-v2.txt', 13), ('policy-checks-v1.txt', 5)):
        raw = (host.PRIVATE/name).read_bytes()
        text = raw.decode().replace('\r\n', '\n')
        install.require(f'Ran {count} tests' in text and '\nOK\n' in text and 'FAILED' not in text,
                        'Matching passing connection/policy checks required')
        checks[name] = install.sha(raw)
    for name in ('native_autofota_connection.py', 'test_native_autofota_connection.py',
                 'existing_python_firewall.py', 'test_existing_python_firewall.py',
                 'paused_wifi_service_probe.py', 'paused_wifi_service_connection.py',
                 'paused_wifi_identity_observer.py', 'test_paused_wifi_connection.py'):
        result['sources']['firmware-research/'+name] = install.sha((install.ROOT/name).read_bytes())
    result.update(status='NATIVE_AUTO_FOTA_PRIVATE_LAN_IDENTITY_PROBE_PREPARED_NOT_EXECUTED',
                  required_image_sha256=install.DIAG_SHA,
                  installer_plan_sha256=install.sha(install.PLAN.read_bytes()),
                  checks_sha256=checks,
                  firewall_mode='Fresh read-only existing allowance for actual Python image; no policy change',
                  scope='One fixed private-subnet version/serial callback, Service BLE login, exact endpoint restore/logout and complete image checks. No PIN, files, install, restart, TCP auth or movement.')
    return result


host.prepared = prepared


def main(argv=None):
    return launcher.main(argv)


if __name__ == '__main__':
    raise SystemExit(main())
