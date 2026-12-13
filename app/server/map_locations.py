"""Verified native map registration and fixed public Bluetooth location reads."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading

VERSION='40.16_Main-App-P21NA_112.3'
FRESH_SECONDS=90
EARTH_A=6378137.0
EARTH_E2=0.0066943799901413165
ROOT=Path(__file__).resolve().parents[2]
QUALITY_ENUM_PREFIXES={
    'Gnss.GetGpsFix':'IGNSS_GPSFIX_',
    'GnssRtk.GetRtkSolution':'IGNSSRTK_',
    'EposService.GetConnectionStatus':'IEPOSSERVICE_CONNECTION_STATUS_',
    'EposService.GetState':'IEPOSSERVICE_STATE_',
    'EposService.GetServiceStatus':'IEPOSSERVICE_SERVICESTATUS_',
    'ReferenceStation.GetCorrectionDataChannel':'IREFERENCESTATION_CHANNEL_',
}
LEGACY_QUALITY_ABSENT={'Epos.GetAvailable','Epos.GetEnabled','Gnss.GetPvtData'}


class LocationError(RuntimeError):
    def __init__(self,message,status=502):
        super().__init__(message)
        self.status=status


def require(condition,message):
    if not condition: raise LocationError(message)


def serial_number(value):
    if isinstance(value,str) and re.fullmatch(r'[0-9]{1,10}',value): value=int(value)
    return value if type(value) is int and 0<value<=0xffffffff else None


def geo(value):
    require(isinstance(value,dict),'No geographic position was reported.')
    lat,lon=value.get('latitude'),value.get('longitude')
    require(type(lat) in (int,float) and type(lon) in (int,float) and math.isfinite(lat) and math.isfinite(lon)
            and -90<=lat<=90 and -180<=lon<=180,'Invalid geographic coordinates were reported.')
    return lat,lon


def ecef(position):
    lat,lon=map(math.radians,geo(position))
    n=EARTH_A/math.sqrt(1-EARTH_E2*math.sin(lat)**2)
    return (n*math.cos(lat)*math.cos(lon),n*math.cos(lat)*math.sin(lon),n*(1-EARTH_E2)*math.sin(lat))


def geo_to_local(origin,position):
    """WGS84 surface to the vendor's east/north tangent plane, in millimetres."""
    lat,lon=map(math.radians,geo(origin))
    delta=[p-o for p,o in zip(ecef(position),ecef(origin))]
    x,y,z=delta
    return ((-math.sin(lon)*x+math.cos(lon)*y)*1000,
            (-math.sin(lat)*math.cos(lon)*x-math.sin(lat)*math.sin(lon)*y+math.cos(lat)*z)*1000)


def local_to_geo(origin,point):
    """Source-equivalent vendor ECEF conversion, with a bounded iteration."""
    lat,lon=map(math.radians,geo(origin))
    require(len(point)==2 and all(type(v) in (int,float) and math.isfinite(v) for v in point),'Invalid local coordinates.')
    east,north=point[0]/1000,point[1]/1000
    x,y,z=ecef(origin)
    x+=-math.sin(lon)*east-math.sin(lat)*math.cos(lon)*north
    y+=math.cos(lon)*east-math.sin(lat)*math.sin(lon)*north
    z+=math.cos(lat)*north
    radius=math.hypot(x,y)
    p=math.atan2(z,(1-EARTH_E2)*radius)
    for _ in range(20):
        n=EARTH_A/math.sqrt(1-EARTH_E2*math.sin(p)**2)
        next_p=math.atan2(z+n*EARTH_E2*math.sin(p),radius)
        if abs(next_p-p)<=1e-12: return math.degrees(next_p),math.degrees(math.atan2(y,x))
        p=next_p
    raise LocationError('The geographic conversion did not converge.')


def timestamp(value):
    try:
        result=datetime.fromisoformat(value)
        require(result.tzinfo is not None,'A location read has no clock offset.')
        return result
    except (TypeError,ValueError):
        raise LocationError('A location read has an invalid timestamp.') from None


def schema(quality=False):
    document=json.loads((ROOT/'firmware-research/map_location_schema.json').read_text(encoding='utf-8'))
    require(document['version']==VERSION,'Unsupported location schema version.')
    return {m['name']:m for m in document['quality_methods' if quality else 'methods']}

def quality_enum_names(method,declared):
    prefix=QUALITY_ENUM_PREFIXES[method]
    members=declared[method]['outputs'][0][4]
    return {code:name.removeprefix(prefix).lower() for code,name in members.items()}


def decode_rows(rows,declared,fallback_time):
    require(isinstance(rows,list) and len(rows)==len(declared),'The nearby location read is incomplete.')
    decoded,times={},{}
    for row in rows:
        name=row.get('name')
        require(name in declared and name not in decoded and row.get('operation')==declared[name]['operation'],
                'Unexpected or duplicate location getter.')
        require(type(row.get('result')) is int,'Invalid location result code.')
        if row['result']!=0:
            decoded[name]=None
            continue
        values=row.get('values')
        specs=declared[name]['outputs']
        require(isinstance(values,dict) and set(values)=={s[0] for s in specs},'Malformed location fields.')
        decoded[name]={}
        for field,kind,width,units,_ in specs:
            data=values[field]
            require(isinstance(data,dict) and data.get('units')==units,'Location units differ from the verified firmware schema.')
            value=data.get('value')
            if kind=='bool': require(type(value) is bool,'Invalid location boolean.')
            elif kind=='utf16le':
                require(type(value) is str and '\0' not in value,'Invalid native UTF-16 string.')
                try:encoded=value.encode('utf-16-le',errors='strict')
                except UnicodeEncodeError:raise LocationError('Invalid native UTF-16 string.') from None
                require(len(encoded)<=width,'Native UTF-16 string exceeds its declared width.')
            else:
                signed=kind.startswith('sint')
                low=-(1<<(width*8-1)) if signed else 0
                high=(1<<(width*8-1))-1 if signed else (1<<(width*8))-1
                require(type(value) is int and low<=value<=high,'Invalid location scalar.')
            decoded[name][field]=value
        times[name]=timestamp(row.get('observed_at') or fallback_time).isoformat()
    return decoded,times


def decode_capture(record,expected_serial,*,legacy_quality=False):
    require(isinstance(record,dict) and record.get('status')=='PUBLIC_LOCATIONS_CAPTURED' and record.get('identity_verified') is True,
            'The nearby read did not complete with a verified mower identity.')
    identity=record.get('identity') or {}
    require(identity.get('serial_number')==expected_serial and identity.get('version')==VERSION,
            'The location read belongs to a different mower or unsupported firmware.')
    read_at=timestamp(record.get('finished_at') or record.get('captured_at')).isoformat()
    decoded,times=decode_rows(record.get('queries'),schema(),read_at)
    quality_schema=schema(quality=True)
    expected_quality=quality_schema
    rows=record.get('quality_queries')
    if legacy_quality and isinstance(rows,list) and len(rows)==len(quality_schema)-len(LEGACY_QUALITY_ABSENT):
        expected_quality={name:method for name,method in quality_schema.items() if name not in LEGACY_QUALITY_ABSENT}
    quality,quality_times=decode_rows(rows,expected_quality,read_at) if 'quality_queries' in record else ({},{})
    def native_geo(name):
        value=decoded.get(name)
        if not value or (value['latitude']==0 and value['longitude']==0): return None
        converted={'latitude':value['latitude']/1e7,'longitude':value['longitude']/1e7}
        geo(converted)
        return converted
    def xy(name):
        value=decoded.get(name)
        return [value['x'],value['y']] if value else None
    def val(name,field): return (quality.get(name) or {}).get(field)
    def enum(name):
        field=quality_schema[name]['outputs'][0][0]
        return quality_enum_names(name,quality_schema).get(str(val(name,field)))
    def percent(name):
        value=val(name,'signalQuality')
        return value if value is not None and value<=100 else None
    pvt=quality.get('Gnss.GetPvtData')
    gps=None
    if pvt and pvt['gpsFix']==3 and pvt['unixTime'] and (pvt['latitude'] or pvt['longitude']) and 0<pvt['horizontal']<=100000000:
        fix=datetime.fromtimestamp(pvt['unixTime'],timezone.utc)
        at=quality_times['Gnss.GetPvtData']
        if abs((timestamp(at)-fix).total_seconds())<=30:
            position={'latitude':pvt['latitude']/1e7,'longitude':pvt['longitude']/1e7}
            geo(position)
            gps={'geographic':position,'fix_at':fix.isoformat(),'read_at':at,'accuracy_mm':pvt['horizontal'],'satellites':pvt['numSatUsed']}
    ready=(decoded.get('LocalPosition.IsReady') or {}).get('isReady')
    reliable=(decoded.get('LocalPosition.IsReliable') or {}).get('isReliable')
    coordinate=decoded.get('LocalPosition.GetCoordinate2D') or {}
    return {'serial_number':expected_serial,'version':VERSION,'read_at':read_at,
            'position_read_at':times.get('LocalPosition.GetCoordinate2D',read_at),
            'origin':native_geo('LocalPosition.GetOrigin'),'origin_altitude_mm':(decoded.get('LocalPosition.GetOriginAltitude') or {}).get('altitude'),
            'tower':xy('ChargingStation.GetTowerPosition'),'entry':xy('ChargingStation.GetDockingEntryPosition'),
            'installation_state':(decoded.get('ChargingStation.GetInstallationState') or {}).get('installationState'),
            'position':xy('LocalPosition.GetCoordinate2D'),'accuracy_mm':coordinate.get('accuracy'),
            'ready':ready is True,'reliable':reliable is True,'global_position':native_geo('Position.GetPosition'),
            'reference':native_geo('ReferenceStation.GetInstalledPosition'),
            'reference_current':native_geo('ReferenceStation.GetCurrentPosition'),'gps':gps,
            'quality':{'rtk_solution':enum('GnssRtk.GetRtkSolution'),'rtk_satellites':val('GnssRtk.GetNumSatUsed','numSatUsed'),
                       'gps_satellites':pvt.get('numSatUsed') if pvt else val('Gnss.GetNumSatUsed','numSatUsed'),
                       'reference_signal_percent':val('ReferenceStation.GetSignalQuality','signalQuality'),
                       'epos_enabled':val('Epos.GetEnabled','enabled')},
            'epos_observation':{
                'oldest_read_at':min([read_at,*times.values(),*quality_times.values()],key=timestamp),
                'epos_available':val('Epos.GetAvailable','available'),
                'local_ready':ready,'local_reliable':reliable,
                'gnss_ready':val('Gnss.IsReady','isReady'),
                'gnss_fix':enum('Gnss.GetGpsFix'),
                'cloud':{
                    'enabled':val('EposService.GetEnabled','enabled'),
                    'connection':enum('EposService.GetConnectionStatus'),
                    'state':enum('EposService.GetState'),
                    'service_status':enum('EposService.GetServiceStatus'),
                    'signal_percent':percent('EposService.GetSignalQuality')},
                'reference_available':val('ReferenceStation.GetAvailable','available'),
                'reference_channel':enum('ReferenceStation.GetCorrectionDataChannel'),
                'reference_signal_percent':percent('ReferenceStation.GetSignalQuality')}}


def epos_observation(native):
    """Keep the source times and quality from one sample, without its coordinates."""
    quality=native.get('quality') or {}
    gps=native.get('gps') or {}
    details=native.get('epos_observation') or {}
    signal=details.get('reference_signal_percent',quality.get('reference_signal_percent'))
    accuracy=native.get('accuracy_mm') if native.get('ready') and native.get('reliable') else None
    return {
        'legacy':not bool(details),
        'read_at':native['read_at'],'oldest_read_at':details.get('oldest_read_at',native['read_at']),
        'epos_enabled':quality.get('epos_enabled'),'epos_available':details.get('epos_available'),
        'local_ready':details.get('local_ready',True if native.get('ready') else None),
        'local_reliable':details.get('local_reliable',True if native.get('reliable') else None),
        'local_accuracy_mm':accuracy if accuracy and accuracy>0 else None,
        'gnss_ready':details.get('gnss_ready'),'gnss_fix':details.get('gnss_fix'),
        'gps_satellites':quality.get('gps_satellites'),'gps_fix_at':gps.get('fix_at'),'gps_accuracy_mm':gps.get('accuracy_mm'),
        'rtk_solution':quality.get('rtk_solution'),'rtk_satellites':quality.get('rtk_satellites'),
        'cloud':details.get('cloud') or dict.fromkeys(('enabled','connection','state','service_status','signal_percent')),
        'reference':{
            'installed_position_reported':native.get('reference') is not None,
            'available':details.get('reference_available'),'channel':details.get('reference_channel'),
            'signal_percent':signal if type(signal) is int and 0<=signal<=100 else None}}


def register(native,site):
    tower,entry=native['tower'],native['entry']
    require(tower is not None and entry is not None and math.dist(tower,entry)>100,'No distinct charger and docking-entry positions were reported.')
    matches=[]
    for feature in site.get('features',[]):
        points=feature.get('points') or []
        if feature.get('shape')!='polyline' or feature.get('kind')!='connection' or len(points)<2: continue
        for ends in ((points[0],points[-1]),(points[-1],points[0])):
            try: error=max(math.dist(tower,ends[0]),math.dist(entry,ends[1]))
            except (ValueError,TypeError): continue
            if math.isfinite(error) and error<=1:
                matches.append((error,feature['id']))
    require(matches,'Charger coordinates do not match this exported map. The previous locations were retained.')
    calibration={'frame':'native_east_north_mm_matches_export','dock_endpoint_error_mm':min(m[0] for m in matches),
                 'matched_connection_ids':sorted({m[1] for m in matches}),'native_global_error_mm':None,'geographic_verified':False,
                 'reference_current_offset_m':None}
    if native['origin'] and native['position'] is not None and native['global_position'] and native['ready'] and native['reliable']:
        error=math.dist(native['position'],geo_to_local(native['origin'],native['global_position']))
        require(error<=max(1000,min(10000,3*max(native['accuracy_mm'] or 0,0))),
                'The local and geographic positions disagree. The previous locations were retained.')
        calibration.update(native_global_error_mm=error,geographic_verified=True)
        if native['reference'] and native['reference_current']:
            calibration['reference_current_offset_m']=math.dist(geo_to_local(native['origin'],native['reference']),
                geo_to_local(native['origin'],native['reference_current']))/1000
    return calibration


def marker(marker_id,label,point=None,*,source='native_installation',read_at=None,accuracy=None,stale=False,note=''):
    return {'id':marker_id,'label':label,'available':point is not None,'point':list(point) if point is not None else None,
            'source':source,'read_at':read_at,'accuracy_mm':accuracy,'stale':stale,'note':note}


class LocationCache:
    def __init__(self,root):
        self.root=Path(root)
        self.lock=threading.RLock()

    def path(self,mower_id):
        return self.root/'registered'/(hashlib.sha256(mower_id.encode()).hexdigest()+'.json')

    def read(self,mower_id):
        return self._read(self.path(mower_id),mower_id)

    def _recover_geography(self,cached,site):
        """Recover only the fixed transform. Never substitute a past mower fix."""
        latest=cached['native']
        if not latest.get('origin') or latest.get('version')!=VERSION:
            return cached
        try:
            register(latest,site)
        except LocationError:
            return cached
        for path in sorted(self.root.glob('locations-*.json'),reverse=True)[:64]:
            try:
                if path.is_symlink() or path.stat().st_size>65536:
                    continue
                prior=decode_capture(json.loads(path.read_bytes()),cached['serial_number'],legacy_quality=True)
                if timestamp(prior['read_at'])>=timestamp(latest['read_at']):
                    continue
                if any(prior[key]!=latest[key] for key in ('origin','tower','entry','reference')):
                    continue
                proof=register(prior,site)
                if proof['geographic_verified']:
                    calibration={**cached['calibration'],'geographic_verified':True,
                                 'native_global_error_mm':proof['native_global_error_mm'],
                                 'geographic_verified_at':prior['read_at']}
                    return {**cached,'calibration':calibration}
            except (OSError,LocationError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
                continue
        return cached

    def for_site(self,snapshot,site):
        """Reuse a saved frame only after checking identity and unchanged dock anchors."""
        mid=snapshot['mower']['id']
        cached=self.read(mid)
        if (not cached or cached.get('serial_number')!=serial_number(snapshot['mower'].get('serial_number'))
            or not site or site.get('mower_id')!=mid or not site.get('source_sha256')):
            return None
        if not cached['calibration']['geographic_verified']:
            cached=self._recover_geography(cached,site)
        if site['source_sha256']==cached.get('map_sha256'):
            return cached
        try:
            calibration=register(cached['native'],site)
        except LocationError:
            return None
        if cached['calibration']['geographic_verified'] and not calibration['geographic_verified']:
            calibration.update(geographic_verified=True,
                native_global_error_mm=cached['calibration']['native_global_error_mm'],
                reference_current_offset_m=cached['calibration'].get('reference_current_offset_m'))
        # This is a read-only frame view; never relabel or rewrite the saved capture.
        return {**cached,'map_sha256':site['source_sha256'],'source_map_sha256':cached['map_sha256'],
                'calibration':calibration,'calibration_revalidated':True}

    @staticmethod
    def _read(path,mower_id):
        try:
            if path.stat().st_size>65536: return None
            data=json.loads(path.read_text(encoding='utf-8'))
            return data if data.get('mower_id')==mower_id and data.get('schema_version')==1 else None
        except (OSError,ValueError,AttributeError): return None

    @staticmethod
    def _write(path,document):
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_suffix('.tmp')
        temporary.write_text(json.dumps(document,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(path)

    def _epos_path(self,mower_id):
        return self.root/'epos-status'/self.path(mower_id).name

    def accept_epos_status(self,snapshot,record):
        mid=snapshot['mower']['id']
        serial=serial_number(snapshot['mower'].get('serial_number'))
        require(serial is not None,'The account did not supply a usable mower serial number.')
        observation=epos_observation(decode_capture(record,serial))
        path=self._epos_path(mid)
        with self.lock:
            saved=self._read(path,mid)
            if (saved and saved.get('serial_number')==serial and saved.get('version')==VERSION and
                timestamp(saved['observation']['read_at'])>timestamp(observation['read_at'])):
                return
            self._write(path,{'schema_version':1,'mower_id':mid,'serial_number':serial,'version':VERSION,'observation':observation})

    def epos_status(self,snapshot,now=None):
        now=now or datetime.now(timezone.utc)
        mid=snapshot['mower']['id']
        serial=serial_number(snapshot['mower'].get('serial_number'))
        saved=self._read(self._epos_path(mid),mid)
        registered=self.read(mid)
        observations=[]
        if serial and saved and saved.get('serial_number')==serial and saved.get('version')==VERSION:
            observations.append(saved['observation'])
        if serial and registered and registered.get('serial_number')==serial and registered['native'].get('version')==VERSION:
            observations.append(epos_observation(registered['native']))
        if not observations:
            return {'status':'needs_read','mower_id':mid}
        observation=max(observations,key=lambda report:timestamp(report['read_at']))
        oldest=timestamp(observation['oldest_read_at'])
        read=timestamp(observation['read_at'])
        age=(now-oldest).total_seconds()
        if (read-now).total_seconds()>5 or oldest>read:
            freshness='clock_mismatch'
        else:
            freshness='stale' if age>FRESH_SECONDS else 'recent'
        remaining=max(0,round((FRESH_SECONDS-age)*1000)) if freshness=='recent' else 0
        return {'status':'ready','mower_id':mid,'freshness':freshness,'fresh_for_ms':remaining,'observation':observation}

    def accept(self,snapshot,site,record,now=None):
        mid=snapshot['mower']['id']
        serial=serial_number(snapshot['mower'].get('serial_number'))
        require(serial is not None,'The connected account did not supply a usable mower serial number.')
        require(site and site.get('mower_id')==mid,'Download the selected mower map first.')
        native=decode_capture(record,serial)
        calibration=register(native,site)
        with self.lock:
            previous=self.for_site(snapshot,site)
            last_position=None
            last_gps=None
            if previous and all(previous['native'].get(k)==native.get(k) for k in ('origin','tower','entry','reference','version')):
                last_position=previous.get('last_position')
                last_gps=previous.get('last_gps')
                # A low-quality sample may update installation data, not erase a verified transform.
                if not calibration['geographic_verified'] and previous['calibration']['geographic_verified'] and previous['native']['origin']==native['origin']:
                    calibration.update(geographic_verified=True,native_global_error_mm=previous['calibration']['native_global_error_mm'])
                    calibration['geographic_verified_at']=previous['calibration'].get('geographic_verified_at',previous['native']['read_at'])
            if native['position'] is not None and native['ready'] and native['reliable']:
                last_position={'point':native['position'],'read_at':native['position_read_at'],'accuracy_mm':native['accuracy_mm']}
            if native['gps'] and calibration['geographic_verified'] and native['origin']:
                last_gps={**native['gps'],'point':geo_to_local(native['origin'],native['gps']['geographic'])}
            document={'schema_version':1,'mower_id':mid,'serial_number':serial,'map_sha256':site['source_sha256'],
                      'native':native,'calibration':calibration,'last_position':last_position,'last_gps':last_gps}
            self._write(self.path(mid),document)
        return self.view(snapshot,site,now=now)

    def view(self,snapshot,site,now=None):
        now=now or datetime.now(timezone.utc)
        mid=snapshot['mower']['id']
        labels=(('mower','Mower'),('charging_station','Charging station'),('epos_reference','EPOS reference station'))
        result={'status':'needs_read','mower_id':mid,'map_sha256':site.get('source_sha256') if site else None,
                'markers':[marker(key,label,note='Read nearby installation positions first.') for key,label in labels],
                'calibration':None,'captured_at':None,'cloud_separation_m':None}
        cached=self.read(mid)
        if not cached or cached.get('serial_number')!=serial_number(snapshot['mower'].get('serial_number')): return result
        registered=self.for_site(snapshot,site)
        if registered is None:
            result.update(status='map_changed',message='The map or charging-station anchors changed. Read nearby positions again before overlaying them.')
            return result
        cached=registered
        native=registered['native'];calibration=registered['calibration'];read_at=native['read_at']
        if registered.get('calibration_revalidated'):
            result['calibration_revalidated']=True
        result.update(status='ready',captured_at=read_at,calibration=calibration)
        result.update(position_ready=native['ready'],position_reliable=native['reliable'],latest_accuracy_mm=native['accuracy_mm'])
        result['quality']=native.get('quality') or {}
        last=cached.get('last_position')
        gps=cached.get('last_gps')
        def fresh(date):
            try: age=(now-timestamp(date)).total_seconds()
            except LocationError: return False
            return -5<=age<=FRESH_SECONDS
        rtk_current=last and fresh(last['read_at']) and native['ready'] and native['reliable']
        gps_current=gps and fresh(gps['fix_at']) and native.get('gps') is not None
        use_gps=gps and not rtk_current and (gps_current or not last or timestamp(gps['fix_at'])>timestamp(last['read_at']))
        if use_gps:
            result['markers'][0]=marker('mower','Mower',gps['point'],source='nearby_gps',read_at=gps['read_at'],accuracy=gps['accuracy_mm'],
                stale=not gps_current,note='Timestamped receiver GPS estimate. This is not a fixed RTK position.')
            result['markers'][0]['fix_at']=gps['fix_at']
        elif last:
            note='The latest nearby position is unreliable; the previous reliable point is shown.' if not native['ready'] or not native['reliable'] else 'Read from the mower; accuracy is its estimate, not independent measurement.'
            result['markers'][0]=marker('mower','Mower',last['point'],source='nearby_rtk',read_at=last['read_at'],
                                       accuracy=last['accuracy_mm'],stale=not rtk_current,note=note)
        result['markers'][1]=marker('charging_station','Charging station',native['tower'],read_at=read_at,
                                    note='Installed tower position; both dock anchors match this map.')
        if calibration['geographic_verified'] and native['origin'] and native['reference']:
            result['markers'][2]=marker('epos_reference','EPOS reference station',geo_to_local(native['origin'],native['reference']),read_at=read_at,
                                        note='Installed reference position reported by the mower.')
        else:
            result['markers'][2]=marker('epos_reference','EPOS reference station',note='No verified installed reference position was reported. Cloud corrections may not use a local station.')
        if last and use_gps:
            result['markers'].append(marker('last_rtk','Last reliable RTK',last['point'],source='nearby_rtk',read_at=last['read_at'],
                accuracy=last['accuracy_mm'],stale=True,note='Previous precise RTK point; not the current mower position.'))
        cloud=None
        if calibration['geographic_verified'] and native['origin']:
            for position in snapshot.get('positions',[])[:1]:
                try: cloud=geo_to_local(native['origin'],position)
                except LocationError: pass
        if cloud is not None:
            observed=snapshot.get('observed_at')
            cloud_marker=marker('cloud_gps','Cloud GPS',cloud,source='cloud_gps',read_at=observed,stale=not fresh(observed),
                                note='Approximate reported GPS position. The cloud provides no individual fix timestamp or accuracy.')
            primary=result['markers'][0]
            try: cloud_newer=timestamp(observed)>timestamp(primary.get('fix_at') or primary['read_at'])
            except LocationError: cloud_newer=False
            if not primary['available'] or primary['stale'] and cloud_newer:
                result['markers'][0]={**cloud_marker,'id':'mower','label':'Mower'}
                if last and not any(m['id']=='last_rtk' for m in result['markers']):
                    result['markers'].append(marker('last_rtk','Last reliable RTK',last['point'],source='nearby_rtk',read_at=last['read_at'],
                        accuracy=last['accuracy_mm'],stale=True,note='Previous precise RTK point; not the current mower position.'))
            else:
                result['cloud_separation_m']=math.dist(primary['point'],cloud)/1000
                result['markers'].append(cloud_marker)
        if not all(m['available'] for m in result['markers'][:3]) or result['markers'][0]['stale'] or not native['reliable'] or result['markers'][0]['source']=='cloud_gps': result['status']='partial'
        return result


class NativeLocationBridge:
    """One process, fixed reader, private serial/address configuration, no RPC input."""
    def __init__(self,root=ROOT):
        self.root=Path(root)
        self.python=self.root/'firmware-research/tools/ble-venv/Scripts/python.exe'
        self.script=self.root/'firmware-research/capture_map_locations.py'
        self.config=self.root/'app/private/ble-locations.json'
        self.capture_root=self.root/'app/private/locations'
        self.lock=threading.Lock()

    @property
    def busy(self): return self.lock.locked()

    def configuration(self,snapshot):
        serial=serial_number(snapshot['mower'].get('serial_number'))
        if serial is None or not self.python.is_file() or not self.script.is_file() or not self.config.is_file(): return None
        try:
            if self.config.stat().st_size>16384: return None
            device=json.loads(self.config.read_text(encoding='utf-8'))['devices'][str(serial)]
            if device.get('version')!=VERSION or not isinstance(device.get('address'),str) or not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',device['address']): return None
            return serial,device['address']
        except (OSError,ValueError,KeyError,TypeError,AttributeError): return None

    def configured(self,snapshot): return self.configuration(snapshot) is not None

    def capture(self,snapshot):
        config=self.configuration(snapshot)
        require(config is not None,'The nearby location reader is not configured for this mower.')
        require(self.lock.acquire(blocking=False),'A nearby position read is already running.')
        try:
            serial,address=config
            completed=subprocess.run([str(self.python),str(self.script),'--execute','--quality','--address',address,'--serial',str(serial)],
                cwd=self.script.parent,capture_output=True,text=True,encoding='utf-8',timeout=70,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            lines=completed.stdout.strip().splitlines()
            summary=json.loads(lines[-1]) if lines else {}
            require(isinstance(summary,dict) and completed.returncode==0 and summary.get('status')=='PUBLIC_LOCATIONS_CAPTURED',
                    'The nearby read failed. Keep the mower awake within Bluetooth range; the previous positions were retained.')
            path=Path(summary['output']).resolve()
            require(path.is_relative_to(self.capture_root.resolve()) and path.suffix=='.json' and path.stat().st_size<2*1024*1024,
                    'The location reader returned an invalid capture path.')
            return json.loads(path.read_text(encoding='utf-8'))
        except (subprocess.SubprocessError,OSError,ValueError,KeyError):
            raise LocationError('The nearby location reader did not complete. The previous positions were retained.') from None
        finally: self.lock.release()
