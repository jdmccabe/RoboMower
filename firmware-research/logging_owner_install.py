"""Fixed native owner/E30 pair admission, offline unless explicitly executed."""
import json
import sys

import native_autofota_install as prior
import logging_owner_workers as workers

bound = prior.isolated('logging_collector_install.py', '_native_owner_current_image_host')
bound.workers = workers
host = bound.host
host.workers = workers
host.PRIVATE = workers.PRIVATE
host.PLAN, host.PLAN_DIGEST = host.PRIVATE / 'installation-plan.json', host.PRIVATE / 'installation-plan.sha256'
host.BASE_SHA = workers.patch.BASE_SHA
host.DIAG_SHA = workers.scope.sha(workers.patch.build(workers.before.read_bytes()))
manifest = json.loads((workers.OUTPUT / 'manifest.json').read_bytes())
host.SPECS = {mode: (row['payload_filename'], row['sha256'], row['expected_before_sha256'], row['target_sha256'])
              for mode, row in manifest['packages'].items()}
host.HOST_TESTS = 21
# Preserve the legacy fixed-flat snapshot contract. C sources have their own
# sealed private archive and remain bound by worker/native qualifications.
host.EXTRA_SOURCES = tuple(sorted(name for name in (set(host.EXTRA_SOURCES) | set(workers.SOURCES)
    | {'logging_owner_install.py', 'test_logging_owner_install.py'}) if '/' not in name and '\\' not in name))
ARCHIVE = host.PRIVATE / 'native-helper-source'
NATIVE_NAMES = ('native_network_owner.c', 'build_native_network_owner.py', 'build_checks.py')


def archive_sources(directory=ARCHIVE):
    workers.policy_proof()
    directory.mkdir(exist_ok=False)
    for name in NATIVE_NAMES:
        with (directory / name).open('xb') as out:
            out.write((host.ROOT / 'onboard_logger' / name).read_bytes())


old_seal = host.seal_data


def seal_data():
    data = old_seal()
    for name in NATIVE_NAMES:
        source, archived = host.ROOT / 'onboard_logger' / name, ARCHIVE / name
        host.require(archived.read_bytes() == source.read_bytes(), 'Native source archive changed: ' + name)
        data['proofs'][archived.relative_to(host.ROOT.parent).as_posix()] = host.sha(archived.read_bytes())
    data['native_source_archive'] = ARCHIVE.relative_to(host.ROOT.parent).as_posix()
    return data


host.seal_data = seal_data


def __getattr__(name):
    return getattr(host, name)


if __name__ == '__main__':
    if sys.argv[1:] == ['--seal']:
        archive_sources()
    raise SystemExit(host.main())
