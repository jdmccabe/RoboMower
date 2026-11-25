"""Compare saved exports without fitting a coordinate transform or editing installation."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import hashlib
import re
from .site_map import MapError,parse_site_map,MAX_BYTES

MAX_DOWNLOADS=50
MAX_HISTORY_BYTES=32*1024*1024


def _downloads(cache,mid):
    directory=cache.directory(mid);files=sorted(directory.glob('site-*.svg'),reverse=True)
    rows=[];invalid=0;total=0;truncated=len(files)>MAX_DOWNLOADS
    for path in files[:MAX_DOWNLOADS]:
        if not re.fullmatch(r'site-\d{8}T\d{12}Z\.svg',path.name) or path.is_symlink():continue
        try:
            if path.resolve().parent!=directory.resolve():continue
            total+=path.stat().st_size
            if total>MAX_HISTORY_BYTES:truncated=True;break
            with path.open('rb') as stream:raw=stream.read(MAX_BYTES+1)
            parsed=parse_site_map(raw)
            at=datetime.strptime(path.name,'site-%Y%m%dT%H%M%S%fZ.svg').replace(tzinfo=timezone.utc).isoformat()
            rows.append({**parsed,'status':'ready','mower_id':mid,'source_sha256':hashlib.sha256(raw).hexdigest(),
                         'downloaded_at':at,'source_file':path.name,'bytes':len(raw)})
        except (OSError,ValueError,MapError):invalid+=1
    return rows,truncated,invalid


def revisions(cache,mid):
    rows,truncated,invalid=_downloads(cache,mid);versions={}
    for row in rows:
        sha=row['source_sha256']
        if sha not in versions:
            versions[sha]={k:row[k] for k in ('source_sha256','downloaded_at','geometry_count','point_count','counts','bytes')}
            versions[sha].update(first_downloaded_at=row['downloaded_at'],downloads=0)
        versions[sha]['downloads']+=1;versions[sha]['first_downloaded_at']=row['downloaded_at']
    current=cache.read(mid)
    return {'mower_id':mid,'versions':list(versions.values()),'current_sha256':current.get('source_sha256') if current else None,
            'truncated':truncated,'invalid_downloads':invalid,'download_limit':MAX_DOWNLOADS,'byte_limit':MAX_HISTORY_BYTES}


def read_revision(cache,mid,sha):
    if not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha):raise MapError('Invalid saved-map revision.')
    rows,_,_=_downloads(cache,mid)
    for row in rows:
        if row['source_sha256']==sha:return row
    raise MapError('This saved-map revision is unavailable for the selected mower.')


def _rotation(points):
    """Lexicographically minimal cyclic rotation in linear time (Booth)."""
    n=len(points)
    if n<2:return points
    doubled=points+points;i,j,k=0,1,0
    while i<n and j<n and k<n:
        a,b=doubled[i+k],doubled[j+k]
        if a==b:k+=1;continue
        if a>b:
            i=i+k+1
            if i<=j:i=j+1
        else:
            j=j+k+1
            if j<=i:j=i+1
        k=0
    first=min(i,j);return doubled[first:first+n]


def _geometry(feature):
    points=tuple(tuple(p) for p in feature['points'])
    if feature['shape']=='polygon':
        if len(points)>1 and points[0]==points[-1]:points=points[:-1]
        points=min(_rotation(points),_rotation(points[::-1]))
    else:points=min(points,points[::-1])
    return feature['shape'],points


def compare_maps(before,after):
    old,new=before['features'],after['features'];left=set(range(len(old)));right=set(range(len(new)));matches=[]
    def match_unique(key):
        a,b=defaultdict(list),defaultdict(list)
        for i in left:
            value=key(old[i])
            if value:a[value].append(i)
        for i in right:
            value=key(new[i])
            if value:b[value].append(i)
        for value,indices in a.items():
            if len(indices)==1 and len(b.get(value,[]))==1:
                i,j=indices[0],b[value][0];left.remove(i);right.remove(j);matches.append((i,j))
    match_unique(lambda f:f.get('source_id') or None)
    match_unique(lambda f:(f['kind'],f['shape'],f['label'].strip().casefold()) if f.get('label','').strip() else None)
    # Exact geometry may match multiple indistinguishable unnamed objects. Preserve multiplicity.
    a,b=defaultdict(list),defaultdict(list)
    for i in sorted(left):a[_geometry(old[i])].append(i)
    for i in sorted(right):b[_geometry(new[i])].append(i)
    for key,indices in a.items():
        for i,j in zip(indices,b.get(key,[])):
            left.remove(i);right.remove(j);matches.append((i,j))
    changes=[]
    for i,j in sorted(matches):
        geometry_changed=_geometry(old[i])!=_geometry(new[j]);label_changed=old[i]['label']!=new[j]['label'];kind_changed=old[i]['kind']!=new[j]['kind']
        changes.append({'change':'changed' if geometry_changed or label_changed or kind_changed else 'unchanged',
                        'before':old[i],'after':new[j],'geometry_changed':geometry_changed,'label_changed':label_changed,'kind_changed':kind_changed})
    changes.extend({'change':'removed','before':old[i],'after':None} for i in sorted(left))
    changes.extend({'change':'added','before':None,'after':new[j]} for j in sorted(right))
    counts=Counter(r['change'] for r in changes)
    bounds=[min(before['bounds'][0],after['bounds'][0]),min(before['bounds'][1],after['bounds'][1]),
            max(before['bounds'][2],after['bounds'][2]),max(before['bounds'][3],after['bounds'][3])]
    changed_routes=sum(1 for r in changes if r['change']!='unchanged' and any(f and f['kind'] in ('transport_path','connection') for f in (r['before'],r['after'])))
    return {'before_sha256':before['source_sha256'],'after_sha256':after['source_sha256'],'bounds':bounds,'changes':changes,
            'counts':{k:counts[k] for k in ('added','removed','changed','unchanged')},'direct_route_changes':changed_routes,
            'frame_alignment':'same_export' if before['source_sha256']==after['source_sha256'] else 'not_verified',
            'note':'Coordinates are compared as exported. No origin migration, route validity or cutting-history impact is inferred.'}
