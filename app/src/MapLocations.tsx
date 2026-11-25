import {Fragment,useEffect,useRef,useState} from 'react'
import {CircleDot,House,MapPin,Maximize,Radio,RefreshCw,TriangleAlert} from 'lucide-react'
import type {Camera} from './mapGeometry'
import {projectPoint} from './mapGeometry'
import type {LocationMarker,MapLocations} from './locationTypes'
import {locationAge,locationSource,reportedAccuracy} from './locationTypes'
import {useDisplay} from './preferenceContext'

function Symbol({marker}:{marker:LocationMarker}) {
  return marker.source==='ground_note'?<TriangleAlert size={16}/>:['cloud_gps','nearby_gps'].includes(marker.source)?<MapPin size={16}/>:marker.id==='charging_station'?<House size={16}/>:marker.id==='epos_reference'?<Radio size={16}/>:<CircleDot size={16}/>
}

export function MapMarkerLayer({markers,camera,onLocate}:{markers:LocationMarker[];camera:Camera;onLocate:(marker:LocationMarker)=>void}) {
  const layer=useRef<HTMLDivElement>(null)
  const [size,setSize]=useState({width:0,height:0})
  useEffect(()=>{
    const element=layer.current;if(!element)return
    const resize=new ResizeObserver(entries=>{const r=entries[0]?.contentRect;if(r)setSize({width:r.width,height:r.height})})
    resize.observe(element);return()=>resize.disconnect()
  },[])
  return <div ref={layer} className="map-marker-layer" aria-label="Reported map positions">
    {size.width>0&&markers.filter(m=>m.available&&m.point!==null).map(marker=>{
      const point=projectPoint(marker.point!,camera,size.width,size.height)
      if(point.x<0||point.y<0||point.x>size.width||point.y>size.height)return null
      const scale=Math.min(size.width/camera.width,size.height/camera.height)
      const radius=marker.source==='nearby_gps'&&marker.accuracy_mm!==null?Math.min(marker.accuracy_mm*scale,Math.max(size.width,size.height)*3):0
      const groundRadius=marker.source==='ground_note'&&marker.radius_mm?Math.min(marker.radius_mm*scale,Math.max(size.width,size.height)*3):0
      return <Fragment key={marker.id}>
      {radius>2&&<div className="map-accuracy-circle" data-accuracy-for={marker.id} aria-hidden="true" style={{left:point.x,top:point.y,width:radius*2,height:radius*2}}/>}
      {groundRadius>0&&<div className="map-ground-note-circle" aria-hidden="true" style={{left:point.x,top:point.y,width:groundRadius*2,height:groundRadius*2}}/>}
      <button className={`map-position-marker marker-${marker.id}${marker.stale?' stale':''} source-${marker.source}`}
        data-marker-id={marker.id} data-marker-source={marker.source} style={{left:point.x,top:point.y}}
        aria-label={`${marker.label}: ${locationSource(marker)}`} title={`${marker.label} · ${locationSource(marker)} · ${locationAge(marker.fix_at??marker.read_at)}`}
        onClick={()=>onLocate(marker)}><Symbol marker={marker}/></button></Fragment>
    })}
  </div>
}

export function MapLocationPanel({data,error,busy,live,setLive,onRead,onLocate,onFit,showCloud,setShowCloud,showLastRtk,setShowLastRtk,compact=false}:{
  data:MapLocations|null;error:string;busy:boolean;live:boolean;setLive:(value:boolean)=>void;onRead?:()=>Promise<boolean>;
  onLocate:(marker:LocationMarker)=>void;onFit:()=>void;showCloud:boolean;setShowCloud:(value:boolean)=>void;compact?:boolean;
  showLastRtk:boolean;setShowLastRtk:(value:boolean)=>void;
}) {
  const display=useDisplay()
  const markers=data?.markers??[]
  const configured=data?.configured===true
  const main=markers.filter(m=>['mower','charging_station','epos_reference'].includes(m.id))
  const cloud=markers.find(m=>m.id==='cloud_gps')
  const lastRtk=markers.find(m=>m.id==='last_rtk')
  const gpsFallback=main.find(m=>m.id==='mower')?.source==='nearby_gps'
  return <div className={`map-locations-panel${compact?' compact':''}`} role="region" aria-label="Map positions">
    <div className="location-heading"><div><strong>Mower & station positions</strong><small>{data?.captured_at?`Installation read ${display.date(data.captured_at)}`:'Nearby installation positions have not been read.'}</small></div>
      {onRead&&<button className="button secondary" disabled={!configured||busy} onClick={()=>void onRead()}><RefreshCw size={14} className={busy?'map-loading-icon':''}/>{busy?'Reading nearby…':'Read nearby positions'}</button>}</div>
    {(error||data?.last_error)&&<div className="notice error" role="alert">{error||data?.last_error}{live?'':' Updates remain paused until you try again.'}</div>}
    {data?.status==='map_changed'&&<div className="notice error" role="alert">{data.message||'Refresh the map and read nearby positions again.'}</div>}
    {data?.position_reliable===false&&<div className="notice" role="status">Precise RTK is not reliable. {gpsFallback?'The mower marker uses the receiver’s timestamped GPS estimate; its reported uncertainty is shown.':'The last reliable point is shown when available, with its original time.'}</div>}
    <div className="position-cards">{main.map(marker=><div key={marker.id} className={`position-card marker-${marker.id}${marker.stale?' stale':''}`}>
      <span className="position-symbol"><Symbol marker={marker}/></span><div><strong>{marker.label}</strong><span>{marker.available?locationSource(marker):'Not reported'}</span>
        {marker.available?<small>{locationAge(marker.fix_at??marker.read_at)}{marker.id==='mower'&&marker.accuracy_mm!==null&&marker.accuracy_mm>=0?` · ${(display.values.units==='imperial'?display.distance(marker.accuracy_mm/1000):reportedAccuracy(marker.accuracy_mm))} reported accuracy`:''}</small>:<small>{marker.note}</small>}
        {marker.id==='mower'&&marker.stale&&<small className="stale-position-note">Last known point; read nearby for a current position.</small>}</div>
      <button className="icon-button" disabled={!marker.available} aria-label={`Locate ${marker.label}`} onClick={()=>onLocate(marker)}><MapPin size={15}/></button>
    </div>)}</div>
    {!compact&&<><div className="location-options">{onRead&&<label><input type="checkbox" checked={live} disabled={!configured} onChange={e=>setLive(e.target.checked)}/>Live nearby updates (30s)</label>}
      {cloud?.available&&<label><input type="checkbox" checked={showCloud} onChange={e=>setShowCloud(e.target.checked)}/>Show approximate cloud GPS</label>}
      {lastRtk?.available&&<label><input type="checkbox" checked={showLastRtk} onChange={e=>setShowLastRtk(e.target.checked)}/>Show last reliable RTK</label>}
      <button className="button secondary" disabled={!main.some(m=>m.available)} onClick={onFit}><Maximize size={13}/>Fit map & positions</button></div>
      {(data?.quality?.gps_satellites!==null&&data?.quality?.gps_satellites!==undefined||data?.quality?.rtk_solution)&&<p className="position-note">{typeof data?.quality?.gps_satellites==='number'?`GNSS: ${data.quality.gps_satellites} satellites. `:''}{data?.quality?.rtk_solution?`RTK: ${data.quality.rtk_solution}. `:''}{typeof data?.quality?.reference_signal_percent==='number'?`Reference signal: ${data.quality.reference_signal_percent}%.`:''}</p>}
      {cloud?.available&&data?.cloud_separation_m!==null&&data?.cloud_separation_m!==undefined&&<p className="position-note">The cloud GPS report is {display.distance(data.cloud_separation_m)} from the displayed nearby point. Its fix time and accuracy are not supplied; the points may describe different times.</p>}
      {onRead?<p className="position-note">Nearby reads keep settings and motion unchanged. Keep the mower awake within this PC’s Bluetooth range. Live updates pause after a failed read.</p>:
        <p className="position-note">Capture nearby positions from the PC app.</p>}
      {onRead&&!configured&&<p className="position-note">The nearby location reader is not configured for this mower.</p>}</>}
  </div>
}
