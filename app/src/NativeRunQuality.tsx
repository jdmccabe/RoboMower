export type NativeRunSummary = {
  samples:number; source_span_ms:number|null; consecutive_sample_ms:number; quality_sample_ms:number; longest_quality_run_ms:number;
  qualified_samples:Record<string,number>; window_truncated:boolean; error_observations_truncated:boolean;
  error_observations:{cycle:string;native_tick_ms:string;error:number;previous_error:number|null;continuity_known:boolean;first_received_at:string;file_sha256:string}[];
}
const names:Record<string,string> = {position:'Ready, reliable and trusted position',orientation:'Ready roll and pitch sensor',speed:'Drive speed',blade_rpm:'Measured blade RPM',state:'Mower state',activity:'Activity',error:'Error code'}
const duration=(ms:number|null)=>ms===null?'Unavailable':`${(ms/60000).toLocaleString(undefined,{maximumFractionDigits:2})} min`
export function NativeRunQuality({summary:s}:{summary:NativeRunSummary}) {
  return <section aria-label="Saved run quality" className="telemetry-sampling">
    <h4>Saved run quality</h4>
    <p className="small-note">This summary covers the selected saved window. It does not certify 30 minutes of mowing, an outage test, calibrated terrain or cutting coverage.</p>
    <dl className="definition-list">
      <dt>Source clock span</dt><dd>{duration(s.source_span_ms)}</dd>
      <dt>Consecutive sample intervals</dt><dd>{duration(s.consecutive_sample_ms)}</dd>
      <dt>Complete intervals with usable position and tilt</dt><dd>{duration(s.quality_sample_ms)}</dd>
      <dt>Longest stretch with that quality</dt><dd>{duration(s.longest_quality_run_ms)}</dd>
      {Object.entries(s.qualified_samples).map(([key,count])=><div key={key} style={{display:'contents'}}><dt>{names[key]??key}</dt><dd>{count} of {s.samples} samples</dd></div>)}
    </dl>
    {s.error_observations.length>0&&<details><summary>Recorded fault-code observations ({s.error_observations.length})</summary>
      <p className="small-note">Numeric native error codes are observations. A gap starts a new observation; it does not prove when a fault began or cleared.</p>
      <div className="table-scroll"><table><thead><tr><th>Cycle</th><th>Native tick (ms)</th><th>Previous code</th><th>Observed code</th></tr></thead><tbody>
        {s.error_observations.map(row=><tr key={row.cycle}><td>{row.cycle}</td><td>{row.native_tick_ms}</td><td>{row.continuity_known?row.previous_error:'Unknown / gap'}</td><td>{row.error}</td></tr>)}
      </tbody></table></div>
      {s.error_observations_truncated&&<p>Showing the latest 32 fault-code observations.</p>}
    </details>}
    {s.window_truncated&&<p className="small-note">Older samples exist outside this window.</p>}
  </section>
}
