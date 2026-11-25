"""Bind the qualified fixed-image installer to the exact TLS-byte pair."""
import json
import sys

import native_autofota_install as prior
import logging_tls_workers as workers

bound = prior.isolated('logging_owner_install.py', '_tls_byte_qualified_install')
bound.workers = bound.bound.workers = workers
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
host.EXTRA_SOURCES = tuple(sorted(set(host.EXTRA_SOURCES) | set(workers.SOURCES)
    | {'logging_tls_install.py', 'test_logging_tls_install.py'}))
bound.ARCHIVE = host.PRIVATE / 'native-helper-source'
ARCHIVE, NATIVE_NAMES = bound.ARCHIVE, bound.NATIVE_NAMES


def archive_sources(directory=None):
    return bound.archive_sources(ARCHIVE if directory is None else directory)


def __getattr__(name):
    return getattr(host, name)


if __name__ == '__main__':
    if sys.argv[1:] == ['--seal']:
        archive_sources()
    raise SystemExit(host.main())
