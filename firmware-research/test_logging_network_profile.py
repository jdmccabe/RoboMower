import struct
import unittest

import logging_network_profile as profile
import logging_collector_workers as workers
from test_collector_command_file import (CommandFileFixture, FILE_NAME, LOAD_TYPE, LOAD_COMMANDS,
    GET_COMMAND, COMMAND_OUTPUT_SIZE, RELEASE)
from onboard_logger import inspect_bindings as native


class NativeNetworkProfile(unittest.TestCase):
    def test_actual_parser_accepts_the_fixed_host_port_and_zero_length_responses(self):
        image = workers.candidate(workers.before.read_bytes())
        vm = CommandFileFixture(image, profile.build_config(), name=profile.collector.COMMAND_PATH)
        self.assertEqual(vm.allocate(), (1, 0))
        self.assertEqual(vm.run(LOAD_TYPE, 0, FILE_NAME), 1)
        self.assertEqual(vm.run(LOAD_COMMANDS, 0, FILE_NAME), 1)
        for index, command in enumerate(profile.commands()):
            self.assertEqual(vm.run(GET_COMMAND, 0, 0, index, native.OUTPUT), 1)
            raw = bytes(vm.cpu.mem_read(native.OUTPUT, COMMAND_OUTPUT_SIZE))
            payload = bytes.fromhex(command['payload'])
            self.assertEqual(struct.unpack_from('<4H', raw, 0x20),
                             (40, int(command['msgType']), int(command['subCmd']), len(payload)))
            self.assertEqual(raw[0x28:0x28 + len(payload)], payload)
            self.assertEqual(struct.unpack_from('<H', raw, 0x12C), (0,))
        vm.cpu.mem_write(native.OUTPUT, bytes(2))
        self.assertEqual(vm.run(RELEASE, native.OUTPUT), 1)

    def test_profile_has_no_settings_firmware_pin_or_movement_operation(self):
        commands = profile.commands()
        self.assertEqual([(int(c['msgType']), int(c['subCmd'])) for c in commands], [profile.CONNECT, profile.STOP])
        socket, port, host = struct.unpack('<IH100s', bytes.fromhex(commands[0]['payload']))
        self.assertEqual((socket, port, host.rstrip(b'\0').decode()), (1, profile.PORT, profile.HOST))
        self.assertEqual(bytes.fromhex(commands[-1]['payload']), struct.pack('<I', 8))

    def test_native_profile_uses_the_existing_owned_path_and_current_main_node(self):
        import cbor2
        document = cbor2.loads(profile.build_config())
        self.assertEqual(next(iter(document)), 'fileType')
        self.assertEqual(len(document['nodes']), 1)
        self.assertEqual(document['nodes'][0]['name'], 'Main')
        self.assertEqual(document['nodes'][0]['tifDefinitionFile'], profile.collector.decoder.VERSION)
        cleanup = profile.commands('disconnect')
        self.assertEqual([(int(c['msgType']), int(c['subCmd'])) for c in cleanup], [profile.DISCONNECT, profile.STOP])
        self.assertEqual(bytes.fromhex(cleanup[0]['payload']), struct.pack('<I', 1))
        with self.assertRaises(ValueError):
            profile.commands('arbitrary')
