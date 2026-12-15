"""Local PC receiver-plan activation after an independent exact-image readback.

No network access, PIN, mower command, key generation or credential changes.
The new image is immutable and installed before one atomic JSON plan switch.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from . import collector_http as http
from .collector_link import VERSION

def verified_readback(record,image,serial):
    http.require(isinstance(record,dict) and record.get('status')=='OWNER_NETWORK_STATUS_READ_ONLY_CAPTURED'
        and record.get('hardware_contacted') is True,'Complete independent readback required.')
    http.require(all(record.get(name)==0 for name in ['pin_requests','ack_requests','firmware_requests','settings_requests','motion_requests']),
        'The activation receipt must be the independent data-only read.')
    rows=record.get('blocks');http.require(isinstance(rows,list) and len(rows)==128,'All128 blocks are required.')
    for offset,row in zip(range(0,0x200000,0x4000),rows):
        http.require(row==dict(offset=offset,sha256=sha256(image[offset:offset+0x4000]).hexdigest()),'An exact image block differs.')
    queries=(record.get('transport') or {}).get('queries') or []
    http.require(any(q.get('name')=='node_version' and q.get('result')==0 and q.get('text')==VERSION.decode() for q in queries)
        and any(q.get('name')=='serial' and q.get('result')==0 and q.get('value')==serial for q in queries),
        'Independent readback identity differs.')
    http.require(record.get('link_close_verified') is True,'Independent readback closure required.')
    network=record.get('network') or {}
    http.require(network.get('version')==2 and network.get('magic')==0x31544852,'New framed diagnostic contract required.')

def immutable(path,raw):
    if path.exists():
        http.require(path.read_bytes()==raw,'An existing immutable receiver artifact differs.');return
    with path.open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())

def activate(root,image,readback,expected_previous_sha256,*,protect=None):
    root=Path(root);profile,previous,doc=http.load_plan(root,protect=protect)
    digest=sha256(image).hexdigest()
    http.require(digest in (http.FRAMED_CLIENT_IMAGE_SHA,http.FRAMED_RECONNECT_IMAGE_SHA,http.FRAMED_IDLE_IMAGE_SHA,http.FRAMED_SURVEY_IMAGE_SHA),'Only the qualified framed client image can be activated.')
    http.check_image(image,profile);verified_readback(readback,image,profile.serial)
    if doc['version']==2 and doc['image_sha256']==digest:return dict(activated=True,already_active=True,image_sha256=digest)
    http.require(doc['image_sha256']==expected_previous_sha256,'The receiver plan changed; review it before activation.')
    before=(root/http.PLAN).read_bytes()
    # Content addressing keeps the previous image intact and avoids a two-file
    # inconsistent image/plan update if the PC stops midway through activation.
    name='native-framed-image-'+digest+'.bin';immutable(root/name,image)
    immutable(root/('native-plan-before-'+sha256(before).hexdigest()+'.json'),before)
    after=dict(doc,version=2,image_sha256=digest);raw=(json.dumps(after,indent=2)+'\n').encode()
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='wb',prefix='native-plan-',suffix='.tmp',dir=root,delete=False) as stream:
            temporary=Path(stream.name);stream.write(raw);stream.flush();os.fsync(stream.fileno())
        http.require((root/http.PLAN).read_bytes()==before,'The receiver plan changed during activation.')
        os.replace(temporary,root/http.PLAN);temporary=None
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)
    return dict(activated=True,already_active=False,image_sha256=digest,previous_image_sha256=doc['image_sha256'],restart_pc_service_required=True)
