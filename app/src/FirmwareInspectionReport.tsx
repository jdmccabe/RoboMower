import {useDisplay} from './preferenceContext'

type Inspection={id:string;status:'claimed'|'captured'|'failed';started_at:string;finished_at:string|null;error:string|null;
  summary:{captured_at:string;finished_at:string;image_relation:'before'|'target'|'unrecognized'|'not_checked';image_sha256:string|null;
    blocks_checked:number;main_version:string;conditions_passed:boolean;installer_state:'unverified';job_released:false;
    conditions:{id:string;label:string;display:string;passed:boolean;rechecked:boolean}[]}|null}
export type FirmwareInspectionHistory={latest_attempt:Inspection|null;latest_capture:Inspection|null}

const matches={before:'Matches the reviewed before image',target:'Matches the reviewed target image',
  unrecognized:'Full fingerprints do not match either reviewed image',not_checked:'Image was not checked because the initial conditions did not pass'}

export default function FirmwareInspectionReport({history,closedBeforeActivation=false}:{history?:FirmwareInspectionHistory;closedBeforeActivation?:boolean}) {
  const display=useDisplay(),attempt=history?.latest_attempt,saved=history?.latest_capture,summary=saved?.summary
  if(!attempt&&!saved)return null
  return <section className="firmware-reference" aria-label="Saved read-only firmware inspection">
    <h5>Saved read-only inspection</h5>
    {attempt?.status==='claimed'&&<p className="notice">An inspection was claimed. No completed result has been saved for that request.</p>}
    {attempt?.status==='failed'&&<p className="notice error" role="status">{attempt.error==='read_interrupted'?'The inspection was interrupted.':'The latest inspection failed.'}{summary?' The previous saved report is shown below.':''}</p>}
    {summary&&<>
      <p className="small-note">Read {display.date(summary.captured_at)} – {display.date(summary.finished_at)} · {summary.main_version}</p>
      <p>{matches[summary.image_relation]}</p>
      <dl className="definition-list"><dt>Flash fingerprints</dt><dd>{summary.blocks_checked} / 128</dd>
        <dt>Matched full-image SHA-256</dt><dd><code>{summary.image_sha256??'Not established'}</code></dd>
        <dt>Installation conditions</dt><dd>{summary.conditions_passed?'Passed during this read':'Not all conditions passed or were rechecked'}</dd>
        <dt>Installer staging area</dt><dd>Unverified</dd></dl>
      <details><summary>Inspected conditions</summary><div className="table-scroll"><table className="firmware-inventory-table" aria-label="Inspected firmware conditions">
        <thead><tr><th scope="col">Condition</th><th scope="col">Last value</th><th scope="col">Result</th></tr></thead>
        <tbody>{summary.conditions.map(row=><tr key={row.id}><th scope="row">{row.label}</th><td>{row.display}</td>
          <td>{row.passed?(row.rechecked?'Passed and rechecked':'Passed initially'):'Blocked'}</td></tr>)}</tbody>
      </table></div></details>
    </>}
    <p className="small-note">{closedBeforeActivation?'The job was closed separately before activation. This inspection report is retained.':
      'This read does not prove installer retirement. The job remains unresolved and cannot be replayed.'}</p>
  </section>
}
