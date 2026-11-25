import {RefreshCw} from 'lucide-react'
import {useNearbyReport} from './useNearbyReport'
import {useDisplay} from './preferenceContext'
import type {Workspace} from './types'

type Report={status:'not_connected'}|{status:'needs_read';mower_id:string}|{
  status:'ready';mower_id:string;main_version:string;compatibility:'matched'|'blocked'|'state_changed'|'image_unrecognized';
  freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;minimum_battery_percent:number;
  installation_available:false;board_compatibility_verified:false;
  capture:{started_at:string;finished_at:string;sha256:string};
  image:{status:'matched'|'unrecognized'|'not_checked';matched:'baseline'|'diagnostic'|null;sha256:string|null;blocks_checked:number;image_bytes:number};
  gates:{id:string;label:string;expected:string;before_value:number|boolean|null;before_display:string;
    value:number|boolean|null;display:string;rechecked:boolean;passed:boolean}[];
  packages:{mode:'diagnostic'|'restore';name:string;before_sha256:string;after_sha256:string;changed_sectors:number[];
    files:Record<string,{bytes:number;sha256:string}>}[]
}
const freshness={recent:'Recent check',stale:'Last saved check',clock_mismatch:'PC capture clock mismatch'}
const outcomes={matched:'The complete image matches a fixed project image and both state snapshots passed.',
  blocked:'One or more initial checks failed. The firmware image was not checked.',
  state_changed:'The mower state changed during image checking. Review the failed checks.',
  image_unrecognized:'All fingerprints were read, but the image matches neither fixed project image.'}

export default function FirmwarePreflightPanel({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),{report,loadError,readError,busy,read}=useNearbyReport<Report>(w,'firmware-preflight')
  const sample=report?.status==='ready'?report:null,nearby=w.nearby_firmware_preflight
  return <section className="panel firmware-inventory" aria-label="Firmware compatibility and power checks">
    <div className="panel-heading"><h3>Firmware compatibility and power checks</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {w.mode!=='live'?<p>Connect your mower account to inspect the fixed diagnostic and restore checks.</p>:<>
      {w.access_role==='phone'?<p className="small-note">Run a new check from the PC.</p>:<div className="toolbar-actions">
        <button className="button secondary" type="button" disabled={busy||!nearby?.configured||nearby.busy} onClick={()=>void read()}>
          <RefreshCw size={15} className={busy?'map-loading-icon':''}/>{busy?'Checking firmware…':'Check nearby firmware'}
        </button>
        <p className="small-note">{nearby?.configured?'Keep the mower stopped within Bluetooth range. This checks local signatures and all 128 flash fingerprints, with temporary keep-alive requests. It can take about two minutes.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
      {loadError&&<p className="notice error" role="alert">{loadError}</p>}
      {readError&&<p className="notice error" role="alert">{readError}</p>}
      {sample?<>
        <p className="small-note">Checked {display.date(sample.capture.started_at)} – {display.date(sample.capture.finished_at)} · {sample.main_version}</p>
        <p className={sample.compatibility==='matched'?'notice':'notice error'}>{outcomes[sample.compatibility]}</p>
        <dl className="definition-list" aria-label="Firmware image match">
          <dt>Matched image</dt><dd>{sample.image.matched==='baseline'?'Owner-enabled baseline':sample.image.matched==='diagnostic'?'Diagnostic text patch':sample.image.status==='not_checked'?'Not checked':'Unrecognized'}</dd>
          <dt>Fingerprints checked</dt><dd>{sample.image.blocks_checked} / 128 · {sample.image.image_bytes.toLocaleString()} bytes</dd>
          <dt>Matched full-image SHA-256</dt><dd><code>{sample.image.sha256??'Not established'}</code></dd>
          <dt>Minimum battery</dt><dd>{sample.minimum_battery_percent}% (inclusive)</dd>
        </dl>
        <div className="table-scroll"><table className="firmware-inventory-table" aria-label="Firmware state checks">
          <thead><tr><th scope="col">Check</th><th scope="col">Required</th><th scope="col">Before image read</th><th scope="col">After image read</th><th scope="col">Result</th></tr></thead>
          <tbody>{sample.gates.map(gate=><tr key={gate.id}>
            <th scope="row">{gate.label}</th><td data-label="Required">{gate.expected}</td>
            <td data-label="Before image read">{gate.before_display}</td>
            <td data-label="After image read">{gate.rechecked?gate.display:'Not rechecked'}</td>
            <td data-label="Result">{gate.passed?'Passed':'Blocked'}</td>
          </tr>)}</tbody>
        </table></div>
        <details className="firmware-reference"><summary>Verified local diagnostic and restore packages</summary>
          <p className="small-note">These fixed packages change diagnostic text and restore the owner-enabled image. They do not fix mowing behavior.</p>
          {sample.packages.map(pkg=><div key={pkg.mode}>
            <h4>{pkg.mode==='diagnostic'?'Diagnostic text patch':'Exact baseline restore'}</h4>
            <p>Changed sectors: {pkg.changed_sectors.join(', ')}</p>
            <dl className="definition-list"><dt>Before image</dt><dd><code>{pkg.before_sha256}</code></dd><dt>After image</dt><dd><code>{pkg.after_sha256}</code></dd>
              {Object.entries(pkg.files).map(([name,file])=><div className="definition-pair" key={name}><dt>{name}<br/>{file.bytes.toLocaleString()} bytes</dt><dd><code>{file.sha256}</code></dd></div>)}
            </dl>
          </div>)}
        </details>
        <p className="small-note">This saved check does not authorize an installation. Board/setup qualification, delivery, activation and restore controls are still being integrated. The installer must repeat its checks immediately before use.</p>
      </>:<p>{loadError?'Saved firmware checks are unavailable.':report?'No firmware compatibility check is saved for this mower.':'Loading saved firmware checks…'}</p>}
    </>}
  </section>
}
