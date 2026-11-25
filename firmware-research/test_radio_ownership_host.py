"""Exercise fixed capture scope, task mapping results and the native loader."""
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import radio_ownership_trial as host
from test_native_staged_loader import NativeBoot, RAM_ENTRY, RAM_STACK


def sample(**changes):
    values = dict.fromkeys(host.patch.FIELDS, 0)
    values.update(magic=host.patch.MAGIC, schema=1,
                  link_queue=0x2000e000, radio_queue=0x2000e000,
                  uart_queue=0x2000e000, default_queue=0x2000e000,
                  radio_flags=0x10100, iport_flags=1,
                  uart_base=0x40004c00, baud=460800, uart_open=1,
                  rx_buffer=0x2001deb4, rx_memory=0x2001deb4, tx_buffer=0x2001eeb4,
                  rx_peripheral=0x40004c04, rx_cr=(1 << 27) | 0x501,
                  uart_brr=98, uart_cr1=0x202c, uart_cr3=0xc0)
    values.update(changes)
    return host.patch.REPLY.pack(*(values[name] for name in host.patch.FIELDS))


class OwnershipHostTests(unittest.IsolatedAsyncioTestCase):
    def test_only_fixed_reads_authentication_and_keepalive_are_admitted(self):
        host.audit(host.patch.OPERATION, host.patch.ARGUMENT)
        for operation in host.STATUS_GETTERS:
            host.audit(operation, b'')
            with self.assertRaises(RuntimeError):
                host.audit(operation, b'x')
        host.audit((4664, 10), b'\2')
        host.audit((4664, 11), bytes(256))
        prefix = b'\1\1\0' + host.verifier.builder.PREFIX
        host.audit((5826, 1), prefix + b'004000\0')
        for operation, payload in (
            (host.patch.OPERATION, struct.pack('<I', 1)), ((6154, 1), b''),
            ((6154, 5), b''), ((4664, 4), bytes(16)), ((4664, 10), b'\3'),
            ((4664, 11), bytes(255)), ((4842, 1), bytes(196)), ((4562, 0), b''),
            ((5826, 1), prefix + b'004001\0'), ((5612, 1), bytes(4)),
        ):
            with self.assertRaises(RuntimeError):
                host.audit(operation, payload)

    def test_snapshot_exposes_queue_separation_and_busy_ports_without_inventing_readiness(self):
        ready = host.decode(sample())
        self.assertTrue(ready['shared_task_queue'] and ready['stock_port_ready'])
        split = host.decode(sample(radio_queue=0x2000d000))
        self.assertFalse(split['shared_task_queue'])
        for field, value in (('uart_tx_busy', 1), ('baud', 115200), ('rx_cr', 0),
                             ('prevent_restart', 1), ('reset_odr', 1 << 15)):
            self.assertFalse(host.decode(sample(**{field: value}))['stock_port_ready'])

    def test_invalid_reply_width_schema_and_queue_handles_fail(self):
        for data in (sample()[:-1], sample(magic=0), sample(schema=2),
                     sample(link_queue=0), sample(radio_queue=0x2000e001), sample(uart_queue=0x40000000)):
            with self.assertRaises(RuntimeError):
                host.decode(data)

    def test_default_and_incomplete_owner_setup_cannot_enter_a_live_action(self):
        with patch.object(host, 'adapter', side_effect=AssertionError('Unexpected live action')):
            self.assertEqual(host.main([]), 0)
            for action in ('--upload', '--execute', '--capture', '--run'):
                with self.assertRaisesRegex(RuntimeError, 'Fresh owner-confirmed'):
                    host.main([action, '--owner-ready', '--pico-detached'])

    async def test_two_snapshots_preserve_mapping_and_report_a_shared_queue(self):
        get = AsyncMock(side_effect=[(0, sample()), (0, sample(rx_remaining=4000))])
        record = {'snapshots': []}
        await host.read_snapshots(get, record, lambda: None)
        self.assertEqual(get.await_count, 2)
        self.assertTrue(record['shared_task_queue'] and record['stock_port_ready'])
        self.assertTrue(all(call.args == (host.patch.OPERATION, host.patch.ARGUMENT)
                            for call in get.await_args_list))

    async def test_refused_or_malformed_reads_stop_and_queue_drift_is_retained(self):
        for replies, count in (
            ([(5, b'')], 1), ([(0, bytes(10))], 1),
            ([(0, sample()), (0, sample(radio_queue=0x2000d000))], 2),
        ):
            get = AsyncMock(side_effect=replies)
            record = {'snapshots': []}
            with self.assertRaises(RuntimeError):
                await host.read_snapshots(get, record, lambda: None)
            self.assertEqual(get.await_count, count)
            self.assertEqual(len(record['snapshots']), 2 if count == 2 else 0)

    def test_native_bootloader_loads_both_exact_workers_and_adapter_is_isolated(self):
        original = host.previous.prior.old.accepted.package
        runner = host.adapter()
        for mode in host.SPECS:
            bundle = runner.bundle(mode)
            loader = NativeBoot(bundle['header'] + bundle['payload'])
            loader.run()
            self.assertEqual(loader.entered, {'entry': RAM_ENTRY, 'msp': RAM_STACK})
            self.assertEqual(bytes(loader.cpu.mem_read(0x20000000, len(bundle['payload']))), bundle['payload'])
            self.assertEqual(runner.claim(mode).parent, host.PRIVATE)
        self.assertEqual(runner.bundle('restore')['after_sha'], host.patch.original.BASE_SHA)
        self.assertIs(host.previous.prior.old.accepted.package, original)

    def test_paused_capture_requests_physical_stop_before_claiming_restore(self):
        runner = SimpleNamespace(main=Mock(return_value=0))
        record = dict(exact_diagnostic_image_verified=True, final_login_level=0, stopped_state=5)
        with patch.object(host, 'preparation'), patch.object(host, 'adapter', return_value=runner), \
             patch.object(host, 'run_capture', return_value=(0, record)):
            self.assertEqual(host.main(['--run', '--owner-ready', '--assembled-safe-space', '--pico-detached']), 3)
        self.assertEqual([call.args[0][:3] for call in runner.main.call_args_list],
                         [['--upload', '--owner-ready', '--assembled-safe-space'],
                          ['--execute', '--mode', 'diagnostic']])


if __name__ == '__main__':
    unittest.main(verbosity=2)
