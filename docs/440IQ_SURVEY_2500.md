# 2.5-second terrain survey candidate

The survey candidate is based on the working `7ce267b0` firmware. Its full
SHA-256 is `7d34778d34cc34cbae7acfe0b8ece7b03e2efa161474bea93d6bedd43f22ac61`.
Preparation is offline. Installation and field acceptance are pending.

The custom logger accepts either 5,000 or 2,500 milliseconds in its runtime
context. After checking the complete owned channel 8 profile, it sets only the
runtime repeat interval to 2,500 milliseconds. The native scheduler reads that
field before scheduling the next repeat. The first sample can use the original
five-second interval. Existing authentication, signing, safety requirements,
saved settings, settings writers and their permissions are preserved.

Installation requires no saved configuration change or privileged settings
login. The custom runtime context is rebuilt after each ordinary restart and
the matching logger applies the faster repeat interval. Verify several complete
files using native ticks, sequence continuity and actual upload receipts.

The firmware restore is the exact `7ce267b0` image, including the working Wi-Fi
client. Its normal startup rebuilds the runtime context from the unchanged
5,000-millisecond saved settings. An old restore from an earlier logging
experiment is unsuitable for this pair.

`prepare_survey_logger.py` builds the fixed image and unsigned package pair.
`survey_logger_release.py` seals sources, verifies offline proofs and uses the
existing protected owner key. `survey_logger_host.py` binds the same ordinary
owner installer to the new pair. Private artifacts and signatures are excluded
from Git. No key or transport policy change is introduced.

`test_survey_logger.py` exercises the actual custom maintenance instructions
and native scheduler load. `test_survey_worker.py` reuses the native worker
and loader fixtures with an exact current-image restore. Sector 7 is unchanged
and therefore requires no erase during the successful forward or restore run.
The worker fixtures model peripheral and storage operations. They do not prove
recovery after physical power loss.

The PC receiver admits the new image only after all 128 image blocks and the
device identity match an independent readback. The receiver plan must be
activated after that verification, then the PC service reloaded. Do not treat
an accepted installation request as evidence of a completed installation.

Field acceptance requires measured intervals near 2.5 seconds, repeated
automatic Wi-Fi uploads, exact sample identities across a receiver disconnect,
and an ordinary mower restart with recording restored. A bounded Back survey
then compares newly measured cells against the existing survey. Timed area
overrides expire and can return to the regular schedule, so observe the expiry
and park the mower rather than assuming it remains restricted to Back.

The first offline candidate used a separate settings migration. It was never
installed. Its signed files are retained under the original private directory.
Revision 02 removes that migration and reduces the firmware delta to 111 bytes
inside the owned logger routine and application checksums.
