"""Fixed unsigned7/23 worker pair for the native HTTP candidate; offline only."""
import argparse
from hashlib import sha256
import importlib.util
import inspect
import json
from pathlib import Path
import prepare_http_native as patch
ROOT=patch.ROOT
SECTORS=patch.SECTORS

def once(source,old,new):
    if source.count(old)!=1:raise ValueError('Pinned worker anchor differs: '+old)
    return source.replace(old,new)

def isolated_builder(before,target):
    path=ROOT/'prepare_ram_flash_worker.py'
    spec=importlib.util.spec_from_file_location('_http_fixed_7_23_worker',path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    if m.SECTORS!=((6,0x40000),(23,0x1e0000)) or m.SIZE!=266240:raise ValueError('Original worker geometry differs.')
    source=once(m.CODE,'    movs r0, #6\n    str r0, [r10, #8]\n    ldr r0, =0x08040000',
                       '    movs r0, #7\n    str r0, [r10, #8]\n    ldr r0, =0x08060000')
    source=once(source,'    ldr r3, =0x08040000','    ldr r3, =0x08060000')
    if source.count('0x10132')!=2:raise ValueError('First erase encodings differ.')
    source=source.replace('0x10132','0x1013a')
    source=once(source,'    ldr r1, =0x40000\n    bl crc_feed\n    ldr r0, =0x08060000\n    ldr r1, =0x180000',
                       '    ldr r1, =0x60000\n    bl crc_feed\n    ldr r0, =0x08080000\n    ldr r1, =0x160000')
    build_source=once(inspect.getsource(m.build),'outside=baseline[:0x40000]+baseline[0x60000:0x1E0000]',
                                               'outside=baseline[:0x60000]+baseline[0x80000:0x1E0000]')
    m.CODE=source;m.SECTORS=SECTORS;m.BASE_SHA=patch.BASE_SHA;m.BASELINE=patch.BASELINE
    def fixed(data):
        if data!=before:raise ValueError('Only the exact accepted baseline is supported.')
        return target
    m.diagnostic=fixed
    exec(compile(build_source,str(path)+':http-fixed-7-23','exec'),m.__dict__)
    m.adapter=dict(original_builder_sha256=sha256(path.read_bytes()).hexdigest(),
        worker_template_sha256=sha256(source.encode()).hexdigest(),build_function_sha256=sha256(build_source.encode()).hexdigest(),
        sectors=[7,23],first_erase_encoding='0x1013a')
    return m

def prepare(output,build,install_before=None):
    output=Path(output).resolve();patch.require(output.is_relative_to((ROOT/'private').resolve()),'Private output required.')
    before=patch.BASELINE.read_bytes();target,image_proof=patch.candidate(before,build)
    install_image=before if install_before is None else Path(install_before).read_bytes()
    patch.require(sha256(install_image).hexdigest() in (patch.BASE_SHA,'b364de71e2b4f48f2d1899ff155b213b663eb498ddbc4144075b6e1f4b29bcec'),
                  'Only accepted baseline or exact verified first HTTP image may be the install preimage.')
    builder=isolated_builder(before,target);output.mkdir(parents=True,exist_ok=False)
    document=dict(status='UNSIGNED_NATIVE_HTTP_FIXED_7_23_PAIR_REQUIRES_QUALIFICATION',signed=False,installed=False,
        hardware_contacted=False,encryption_added=False,baseline_sha256=patch.BASE_SHA,
        install_before_sha256=sha256(install_image).hexdigest(),target_sha256=sha256(target).hexdigest(),image=image_proof,sectors=[7,23],packages={})
    for mode,after,expected in (('diagnostic',target,install_image),('restore',before,target)):
        raw,metadata=builder.build(before,after)
        patch.require(raw[0x1000:]==b''.join(after[o:o+0x20000] for _,o in SECTORS),'Complete7/23 afterimages required.')
        name='cxu-'+sha256(b'native-http-7-23/'+mode.encode()+raw).hexdigest()[:16]+'.bin'
        metadata.update(status='UNSIGNED_NATIVE_HTTP_FIXED_WORKER',expected_before_sha256=sha256(expected).hexdigest(),
                        payload_filename=name,adapter=builder.adapter,encryption_added=False)
        folder=output/mode;folder.mkdir();(folder/name).write_bytes(raw)
        (folder/'expected-before.bin').write_bytes(expected);(folder/'target-full.bin').write_bytes(after)
        for number,offset in SECTORS:(folder/f'target-sector-{number:02d}.bin').write_bytes(after[offset:offset+0x20000])
        (folder/'manifest.json').write_bytes((json.dumps(metadata,indent=2)+'\n').encode('utf-8'))
        document['packages'][mode]=metadata
    document['source_sha256']={p.relative_to(ROOT.parent).as_posix():sha256(p.read_bytes()).hexdigest()
        for p in (Path(__file__),ROOT/'prepare_http_native.py',ROOT/'prepare_ram_flash_worker.py')}
    document['build_manifest_sha256']=sha256((Path(build)/'manifest.json').read_bytes()).hexdigest()
    (output/'manifest.json').write_bytes((json.dumps(document,indent=2)+'\n').encode('utf-8'));return document

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--build',required=True,type=Path);p.add_argument('--install-before',type=Path)
    a=p.parse_args();m=prepare(a.output,a.build,a.install_before);print(json.dumps({'status':m['status'],'sectors':m['sectors'],
        'payloads':{mode:row['payload_filename'] for mode,row in m['packages'].items()}}))
