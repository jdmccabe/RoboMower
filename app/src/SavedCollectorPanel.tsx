import {useEffect, useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import {CollectorDeliveryDiagnostics} from './CollectorDeliveryDiagnostics'
import type {DeliveryStatus} from './CollectorDeliveryDiagnostics'

type FileInfo = {sha256:string; imported_at:string; sample_count:number; raw_ms_span:number|null}
type Sample = {ms_raw:number; sc_raw:number|null; roll_deg:number|null; pitch_deg:number|null; slope_deg:number|null}
type SavedFiles = {
  mower_id:string; files:FileInfo[]; truncated:boolean;
  delivery?:DeliveryStatus;
  capacity_percent?:number|null;
  file:(FileInfo & {
    main_version:string; samples:Sample[]; native_sequence_counter_present:boolean;
    source?:string;
    maximum_raw_ms_step:number|null; counter_or_clock_breaks:{record:number; kind:string}[];
  }) | null;
}

const PAGE_SIZE = 50
const degrees = (n:number|null) => n === null ? 'Unavailable' : `${n.toLocaleString(undefined,{maximumFractionDigits:1})}°`

export function SavedCollectorPanel({mowerId}:{mowerId:string}) {
  const display = useDisplay()
  const [data,setData] = useState<SavedFiles|null>(null)
  const [digest,setDigest] = useState('')
  const [refresh,setRefresh] = useState(0)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(true)
  const [page,setPage] = useState(0)
  const file = data?.file

  useEffect(() => {
    let active = true
    const query = new URLSearchParams({expected_mower_id:mowerId})
    if (digest) query.set('file_sha256',digest)
    api<SavedFiles>(`native-telemetry/collector?${query}`).then(result => {
      if (result.mower_id !== mowerId || (digest && result.file?.sha256 !== digest)) {
        throw new Error('The selected mower or saved file changed. Refresh the list.')
      }
      if (active) {setData(result);setError('')}
    }).catch(reason => {
      if (active) {setData(null);setError(reason instanceof Error ? reason.message : 'Could not read saved collector files.')}
    }).finally(() => {if (active) setBusy(false)})
    return () => {active = false}
  },[mowerId,digest,refresh])

  return <section className="native-sensor-panel" aria-label="Saved onboard collector files">
    <div className="panel-heading">
      <div><span className="eyebrow">SAVED ONBOARD MEASUREMENTS</span><h3>Collector files copied over Wi-Fi</h3></div>
      <button className="button secondary" disabled={busy} onClick={() => {setBusy(true);setRefresh(n=>n+1)}}>
        <RefreshCw size={14}/>Refresh saved files
      </button>
    </div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {data?.delivery && <p role="status">{data.delivery.message}
      {data.delivery.last_received_at && ` Last successful transfer ${display.date(data.delivery.last_received_at)}.`}</p>}
    {data?.delivery&&<CollectorDeliveryDiagnostics status={data.delivery}/>}
    {data?.delivery?.last_native_failure==='OnboardFull'?<p className="notice error" role="alert">PC log archive full. The last upload was refused. Preserve the archive before making room.</p>:
      typeof data?.capacity_percent==='number'&&<p className={data.capacity_percent>=85?'notice error':'small-note'}>PC log archive · {data.capacity_percent}% of capacity used.{data.capacity_percent>=85?' Back up the archive and plan additional space before uploads stop.':''}</p>}
    {busy && <p role="status">Reading files saved on this PC…</p>}
    {data && !file && <p>No verified Wi-Fi collector files are saved for this mower.</p>}
    {file && data && <>
      <label>Saved file<select disabled={busy} value={digest || file.sha256} onChange={event => {
        setBusy(true);setPage(0);setDigest(event.target.value)
      }}>
        {data.files.map(entry => <option key={entry.sha256} value={entry.sha256}>
          {display.date(entry.imported_at)} · {entry.sample_count} samples · {entry.sha256.slice(0,8)}
        </option>)}
      </select></label>
      <p className="small-note">{file.sample_count} samples · {file.raw_ms_span === null ? 'Native clock span unknown' : `${(file.raw_ms_span/1000).toLocaleString()} s native clock span`}
        {file.maximum_raw_ms_step !== null && ` · largest interval ${file.maximum_raw_ms_step.toLocaleString()} ms`}</p>
      <p className="small-note">{file.native_sequence_counter_present ? 'Native sequence counter recorded.' : 'This channel omitted the sequence counter.'}
        {file.counter_or_clock_breaks.length > 0 && ` ${file.counter_or_clock_breaks.length} clock or counter breaks.`}</p>
      <div className="table-scroll"><table><thead><tr><th>Sample</th><th>Native tick (ms)</th><th>Roll</th><th>Pitch</th><th>Reported slope</th></tr></thead>
        <tbody>{file.samples.slice(page*PAGE_SIZE,(page+1)*PAGE_SIZE).map((sample,index) => <tr key={page*PAGE_SIZE+index}>
          <td>{page*PAGE_SIZE+index+1}</td><td>{sample.ms_raw.toLocaleString()}</td>
          <td>{degrees(sample.roll_deg)}</td><td>{degrees(sample.pitch_deg)}</td><td>{degrees(sample.slope_deg)}</td>
        </tr>)}</tbody>
      </table></div>
      {file.sample_count > PAGE_SIZE && <div className="toolbar-actions">
        <button className="button secondary" disabled={page===0} onClick={()=>setPage(n=>n-1)}>Previous samples</button>
        <button className="button secondary" disabled={(page+1)*PAGE_SIZE>=file.sample_count} onClick={()=>setPage(n=>n+1)}>Next samples</button>
      </div>}
      {data.truncated && <p className="small-note">Showing the 50 most recently imported files.</p>}
      <p className="small-note">Saved from Main {file.main_version}. The PC import date and native sample ticks use separate clocks.
        {file.source==='authenticated_native_wifi'?' This file was authenticated and committed by the onboard receiver. History → Onboard Wi-Fi runs joins its readings with the other files from this boot.':' This is an archived verified Wi-Fi copy.'}
        {' '}EPOS placement and calibrated terrain need additional measurements.</p>
    </>}
  </section>
}
