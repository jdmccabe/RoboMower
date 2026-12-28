import {Activity,ArrowDownToLine,Radio,RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import type {Camera} from './mapGeometry'
import type {useNativeTelemetry} from './useNativeTelemetry'
import './native-sensors.css'
type Controller=ReturnType<typeof useNativeTelemetry>
const value=(v:number|null|undefined,suffix='')=>typeof v==='number'?`${v.toLocaleString(undefined,{maximumFractionDigits:1})}${suffix}`:'Not reported'
const bladeStates=['Idle','Starting','Running','Braking','Failed']
export function NativeSensorLayer({telemetry:t,camera}:{telemetry:Controller;camera:Camera}){
 if(!t.showPoints)return null
 const r=Math.min(camera.width,camera.height)/180
 return <g pointerEvents="none" aria-label="Native sensor observation positions">{t.located.map(s=><circle key={s.id} data-native-sample={s.id} cx={s.point![0]} cy={s.point![1]} r={r} fill="white" stroke="#466b91" strokeWidth="2" vectorEffect="non-scaling-stroke"><title>Sensor observation only; no cutting credit</title></circle>)}</g>
}
export function NativeSensorPanel({telemetry:t,mowerId,allowCapture=true}:{telemetry:Controller;mowerId:string;allowCapture?:boolean}){
 const display=useDisplay(),data=t.data,sample=data?.samples[0],error=t.error||data?.last_error,uploads=data?.onboard_uploads,saved=data?.last_wheel_study,study=saved?.summary
 return <section className="native-sensor-panel" aria-label="Nearby native sensor telemetry"><div className="panel-heading"><div><span className="eyebrow">MEASURE BEFORE MAPPING</span><h3>Nearby sensor telemetry</h3><p>{data?`${data.sample_count.toLocaleString()} saved native samples · ${data.capture_count.toLocaleString()} captures`:'Reading saved sensor history…'}</p></div><div className="toolbar-actions"><button className="button secondary" disabled={t.busy} onClick={()=>void t.read()}><RefreshCw size={14}/>Refresh saved sensors</button>{allowCapture&&<button className="button secondary" disabled={t.busy||!data?.configured||data.busy} onClick={()=>void t.read(true)}><Radio size={14}/>{t.busy?'Reading sensors…':'Capture 3 sensor samples'}</button>}</div></div>
  {allowCapture?<p>Reads the awake mower over Bluetooth without a PIN, Pico or mower-control command. Each capture is bounded and stops on connection failure. It does not start continuous recording.</p>:
    <p>Capture new nearby sensor samples from the PC app.</p>}
  {allowCapture&&<div className="toolbar-actions">
    <button className="button secondary" disabled={t.busy||!data?.configured||data.busy} onClick={()=>void t.read('wheels')}><Radio size={14}/>Record wheel motion for 30 seconds</button>
    <p className="small-note">Reads both wheel speeds, raw counters, position, heading and tilt. The mower stays under normal control. Keep the PC in Bluetooth range.</p>
  </div>}
  {saved&&study&&<div className="notice" role="status"><Activity size={17}/><div><strong>Wheel study · {study.paired} of {study.samples} speed pairs</strong>
    <p>Saved {new Date(saved.observed_at).toLocaleString()}{saved.status==='partial'?' · Partial capture':''}. {study.qualified} usable position and timing samples. Median interval {value(study.median_period_ms,' ms')} · longest pair read {value(study.max_pair_span_ms,' ms')}.</p>
    <p>{study.usable_motion} usable drive samples · {study.pivots} balanced pivot pairs · longest comparable drive {value(study.longest_run_ms/1000,' s')}.</p>
    {!!study.turns?.length&&<>
      <div className="table-scroll"><table aria-label="Turns with opposing wheel speeds"><thead><tr><th>Samples</th><th>Wheel model</th><th>Heading change</th><th>Orientation change</th><th>Comparison</th></tr></thead>
      <tbody>{study.turns.map(c=><tr key={c.start}><td>{c.start+1}–{c.end+1}</td><td>{value(c.model_deg,'°')}</td><td>{value(c.heading_deg,'°')}</td><td>{value(c.orientation_deg,'°')}</td><td>{c.review?'Review shortfall':c.orientation_deg===null?'Missing orientation':'Observed'}</td></tr>)}</tbody></table></div>
      <p>Includes slower and uneven turns. The model uses {study.model_track_mm} mm wheel spacing. Sampling delays, wheel spacing and slip can all affect the comparison.</p>
    </>}
    {study.weak_turns.map(c=><p key={c.start}>Slow turn at samples {c.start+1}–{c.end+1}. Heading changed {value(c.yaw_deg,'°')} over {value(c.differential_mm,' mm')} of differential wheel travel. The simulation predicts {value(c.model_deg,'°')} assuming {study.model_track_mm} mm between wheels. Verify on firm ground before inferring slip.</p>)}
    {!!study.pivot_drift.length&&<p>Possible drift during a turn from sample {study.pivot_drift.map(c=>c.start+1).join(', ')}. Position changed with little heading change.</p>}
    <p>{study.candidates.length?`Review low movement starting at sample ${study.candidates.map(c=>c.start+1).join(', ')}. Wheel spin and a physical obstruction can look alike.`:
      !study.paired?'Both wheel speeds are required.':!study.moving?'No drive above the screening thresholds. A stationary capture checks sensors only.':study.longest_run_ms<3000?'No comparable three-second drive window. Slip is unresolved.':study.pivot_drift.length||study.weak_turns.length?'Check the surface and turn against an independent observation.':'No sustained low movement flagged. Brief slips may go undetected.'}</p>
    <details><summary>Compare wheels in time order</summary><div className="table-scroll"><table><thead><tr><th>Sample</th><th>Left mm/s</th><th>Right mm/s</th><th>Left count</th><th>Right count</th><th>Heading</th><th>Slope</th></tr></thead>
    <tbody>{saved.rows.map((s,i)=><tr key={s.id}><td>{i+1}</td><td>{value(s.motion.left_mm_s)}</td><td>{value(s.motion.right_mm_s)}</td><td>{value(s.motion.left_rotation_raw)}</td><td>{value(s.motion.right_rotation_raw)}</td><td>{value(s.position.heading_deg,'°')}</td><td>{value(s.orientation.slope_deg,'°')}</td></tr>)}</tbody></table></div></details>
  </div></div>}
  {error&&<div className="notice error" role="alert">{error} Earlier saved samples remain available.</div>}
  {t.busy&&<p role="status">The sensor capture can take up to a minute. No failed request will be retried automatically.</p>}
  {data&&!data.configured&&<div className="notice">The fixed native reader needs this mower's Bluetooth configuration and supported Main firmware.</div>}
  {sample?<><p className="small-note">Latest sample received {display.date(sample.observed_at)} · sequential read span {value(sample.duration_ms,' ms')} · {sample.quality.unavailable_getters.length} unavailable getters.</p>
   <div className="native-sensor-grid"><dl className="definition-list"><dt>Roll / pitch</dt><dd>{value(sample.orientation.roll_deg,'°')} / {value(sample.orientation.pitch_deg,'°')}</dd><dt>Reported slope</dt><dd>{value(sample.orientation.slope_deg,'°')}</dd><dt>Orientation sensor</dt><dd>{sample.orientation.sensor_ok?'Reports OK':'Not confirmed'}</dd><dt>Heading</dt><dd>{value(sample.position.heading_deg,'°')}</dd></dl>
   <dl className="definition-list"><dt>Right / left wheel speed</dt><dd>{value(sample.motion.right_mm_s,' mm/s')} / {value(sample.motion.left_mm_s,' mm/s')}</dd><dt>Rotation counters (raw)</dt><dd>{value(sample.motion.right_rotation_raw)} / {value(sample.motion.left_rotation_raw)}</dd><dt>Measured blade speed</dt><dd data-native-blade-rpm>{value(sample.blade.measured_rpm,' RPM')}</dd><dt>Blade state</dt><dd>{sample.blade.running_state!==null?(bladeStates[sample.blade.running_state]??`Raw state ${sample.blade.running_state}`):'Not reported'}</dd></dl>
   <dl className="definition-list"><dt>Local position</dt><dd>{sample.position.reliable?'Reports reliable':'Unreliable or unavailable'}</dd><dt>Reported position estimate</dt><dd>{sample.position.accuracy_mm!==null?display.distance(sample.position.accuracy_mm/1000):'Not reported'}</dd><dt>Saved map frame</dt><dd>{sample.quality.frame_matches?'Matches installation':'Not matched'}</dd><dt>IMU reliability flag</dt><dd>{value(sample.orientation.imu_reliability_raw)} (raw)</dd></dl></div>
   <div className="notice"><Activity size={17}/><div>Individual sensor observations. {sample.quality.cutting_note} {sample.quality.terrain_note}</div></div>
   <details className="native-sample-history"><summary>Inspect saved sensor samples ({Math.min(data.samples.length,15)} shown)</summary><div className="table-scroll"><table><thead><tr><th>PC receipt time</th><th>Roll / pitch</th><th>Measured RPM</th><th>Read span</th><th>Position evidence</th></tr></thead><tbody>{data.samples.slice(0,15).map(s=><tr key={s.id}><td>{display.date(s.observed_at)}</td><td>{value(s.orientation.roll_deg,'°')} / {value(s.orientation.pitch_deg,'°')}</td><td>{value(s.blade.measured_rpm)}</td><td>{value(s.duration_ms,' ms')}</td><td>{s.point?'Registered sample point':'Unmapped / insufficient quality'}</td></tr>)}</tbody></table></div></details>
   <details className="native-read-windows"><summary>Latest sample getter timing and availability</summary><div className="table-scroll"><table><thead><tr><th>Getter</th><th>PC reply time</th><th>Round trip</th><th>Result code</th></tr></thead><tbody>{Object.entries(sample.read_windows).map(([name,r])=><tr key={name}><td>{name.replaceAll('_',' ')}</td><td>{display.date(r.observed_at,true)}</td><td>{value(r.elapsed_ms,' ms')}</td><td>{r.result}</td></tr>)}</tbody></table></div></details>
  </>:<p className="small-note">No native samples are saved for this map yet. Capture reads orientation, position, wheel motion and blade feedback together, retaining each getter's timing.</p>}
  <div className="toolbar-actions"><label className="native-points-toggle"><input type="checkbox" checked={t.showPoints} onChange={e=>t.setShowPoints(e.target.checked)}/>Show sensor observation locations</label><a className="button secondary" href={`/api/native-telemetry/export?expected_mower_id=${encodeURIComponent(mowerId)}`} download><ArrowDownToLine size={14}/>Export native sensor history</a></div>
  {uploads&&<div className="notice" aria-label="Saved onboard uploads"><Activity size={17}/><div>
   <strong>Saved onboard uploads</strong>
   {uploads.status==='received'?<><p>{uploads.records.toLocaleString()} records from {uploads.sessions.toLocaleString()} boot sessions · Last PC receipt {display.date(uploads.last_new_record_received_at)}.</p>
    {uploads.sessions_with_uncertain_source_counters>0&&<p>Some boot sessions have incomplete source counters.</p>}
    <p>{uploads.map_frame_ready?`${(uploads.frame_matched_records??0).toLocaleString()} records match the current EPOS frame. Map layers also require verified sensor quality.`:'Read nearby installation positions to verify the current EPOS frame. The original records remain saved.'}</p>
    <a className="button secondary" href={`/api/native-telemetry/onboard/export?expected_mower_id=${encodeURIComponent(mowerId)}`} download><ArrowDownToLine size={14}/>Export onboard upload history</a>
   </>:<p>{uploads.status==='unavailable'?'The saved upload database is currently unavailable.':'This mower has no saved onboard uploads yet.'}</p>}
  </div></div>}
  <p className="small-note">Angles use the firmware's 0.1-degree units. Mounting, heading reference, sensor lag, slip and cutter geometry still need qualification. Observation points are not cut footprints or a dead-reckoning route. Exports contain precise private sensor/location data.</p>
  {data?.truncated&&<p className="small-note">This view shows up to 150 samples from 50 captures for the current map. Other maps and older captures remain in the complete private export.</p>}
 </section>
}
