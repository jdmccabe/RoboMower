"""The one reviewed survey-to-pull update. No arbitrary images or device paths."""
from .collector_http import FRAMED_SURVEY_IMAGE_SHA, FRAMED_PULL_IMAGE_SHA
from .map_locations import VERSION
from .public_reports import require
from .validation import fingerprint

PHASES = ('preflight', 'sources', 'stage', 'restart', 'image', 'retire')
BEFORE = '75c24c4646335c8cdd8e64c9837487ca166a7e5bc85389c1d699e69248ea74b9'
AFTER = '2464f0885a5d02f63c05d09db093e523a720709eb70d7c3b2900a23f123eab29'
FILES = '745ccc3c2914273fb7face62a30433ef3b365b01cf64c54be5faa52c62fddcf5'
RESTORE = 'cxu-eb1373d4074c8136.bin'
RETAINED = (RESTORE, RESTORE[:-4]+'.sig')
SPEC = dict(before_sha256=FRAMED_SURVEY_IMAGE_SHA, after_sha256=FRAMED_PULL_IMAGE_SHA,
            before_blocks=BEFORE, after_blocks=AFTER, files=FILES, phases=PHASES)


def check_job(job):
    require(job.get('mode') == 'diagnostic' and job.get('operation') == 'logger'
            and job.get('expected_before_sha256') == SPEC['before_sha256']
            and job.get('expected_after_sha256') == SPEC['after_sha256']
            and job.get('contract_sha256') == fingerprint(SPEC),
            'This review does not match the fixed logger release.')
    return SPEC, SPEC


def identity(transport, serial):
    rows = transport['queries']
    require(any(r.get('name')=='serial' and r.get('value')==serial and r.get('result')==0 for r in rows)
            and any(r.get('name')=='node_version' and r.get('text')==VERSION and r.get('result')==0 for r in rows),
            'Logger readback identity differs.')


def activation_proof(job, record):
    check_job(job)
    require(record['job_id']==job['id'] and record['mode']==job['mode']
            and record['before_sha256']==SPEC['before_sha256'] and record['after_sha256']==SPEC['after_sha256']
            and record['motion_requests']==record['settings_requests']==0,
            'Incomplete logger installation receipt.')
    identity(record['transport'],job['serial_number'])
    require(all(record.get(k) is True for k in ('pin_submitted_once','stage_acknowledged','cycle_acknowledged'))
            and fingerprint(record['before_blocks'])==fingerprint(record['pre_stage_blocks'])==BEFORE,
            'Unconfirmed owner activation or source image.')
    transfer=record['transfer']
    rows=transfer['files']
    require(not transfer['failed'] and len(rows)==4 and set(transfer['retained_read_only'])==set(RETAINED)
            and fingerprint({r['name']:r['sha256'] for r in rows})==FILES
            and all(r['closed'] and r['verified'] and r['readback_bytes']==r['bytes']
                    and r['bytes']==(256 if r['name'].endswith('.sig') else 266240)
                    and r['written_bytes']==(0 if r['name'] in RETAINED else r['bytes']) for r in rows),
            'Incomplete signed package proof.')


def proof(job, record):
    activation_proof(job, record)
    identity(record['post_transport'],job['serial_number'])
    require(record['status']=='OWNER_LOGGING_IMAGE_VERIFIED_SCREEN_AND_FIELD_CHECKS_PENDING'
            and fingerprint(record['after_blocks'])==AFTER
            and all(record.get(k) is True for k in ('exact_image_and_stable_minute_verified',
            'retirement_acknowledged','post_link_close_verified'))
            and len(record['stable_versions'])==12 and record['after']['level']==0,
            'Unconfirmed owner session, startup or retirement.')
    return dict(result_sha256=fingerprint(record), verified_image_sha256=SPEC['after_sha256'])
