import {useState} from 'react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import {evaluateRecovery,evaluateRecoveryRule,ruleFromInput} from './recoveryPreview'
import type {RecoveryPreview,RecoveryReportSnapshot,RecoveryRule,RecoveryRuleInput,RecoveryRulePreview,RecoveryScenario,ScenarioEvidence} from './recoveryPreview'
import {RecoveryRuleDrafts} from './RecoveryRuleDrafts'
import type {Workspace} from './types'

const names={source:'Source and freshness',state:'Reported state',cloud:'Cloud acknowledgement',cause:'Cause check',
  interlocks:'STOP and interlocks',attempts:'Earlier attempts',trigger:'Fault trigger',battery:'Battery minimum',expiry:'Draft expiry'}
const statusNames={pass:'Pass',pending:'Needs evidence',blocked:'Blocked'}
const decisions={scenario_pass:'Passes the acknowledgement dry run',saved_only:'Saved observation dry run',blocked:'Recovery checks still needed',
  would_notify:'Draft would show a recovery notice',would_offer_acknowledgement:'Draft would offer acknowledgement',expired:'Draft expired',
  skipped:'Draft conditions did not match',needs_evidence:'Draft needs more evidence'}
const reportNames={observation:'Saved observation',transition:'Saved state transition'}
type SavedReport = {id:string; kind:keyof typeof reportNames; across_gap:boolean; snapshot:RecoveryReportSnapshot}
type ReportArchive = {source:'cloud'; mower_id:string; reports:SavedReport[]}

function RecoveryScenarioForm({snapshot,selectedMowerId,view,commands,draftMode,rule,archive}:
  Omit<RecoveryScenario,'nowMs'|'cause'|'interlocks'> & {draftMode:boolean;rule:RecoveryRule|null;archive?:SavedReport}) {
  const display=useDisplay()
  const [cause,setCause]=useState<ScenarioEvidence>('unknown'),[interlocks,setInterlocks]=useState<ScenarioEvidence>('unknown')
  const [result,setResult]=useState<{preview:RecoveryPreview|RecoveryRulePreview;at:number}|null>(null)
  const stamp=snapshot.source_timestamp
  const statusTime=typeof stamp==='number' && Number.isSafeInteger(stamp) && stamp>=1e12 && stamp<=8.64e15?new Date(stamp).toISOString():null
  return <>
    <dl className="definition-list">
      <dt>Report source</dt><dd>{archive?reportNames[archive.kind]:'Current cached report'}</dd>
      <dt>Reported state</dt><dd>{snapshot.status.state??'Unknown'}</dd>
      <dt>Reported activity</dt><dd>{snapshot.status.activity??'Unknown'}</dd>
      <dt>Inactive reason</dt><dd>{snapshot.status.inactive_reason??'Unknown'}</dd>
      <dt>Error code</dt><dd>{snapshot.status.error_code??'Unknown'}</dd>
      <dt>Reported connection</dt><dd>{snapshot.connected===true?'Online':snapshot.connected===false?'Offline':'Unknown'}</dd>
      <dt>Reported battery</dt><dd>{snapshot.battery_percent===null?'Unknown':`${snapshot.battery_percent}%`}</dd>
      <dt>PC receipt time</dt><dd title={snapshot.observed_at}>{display.date(snapshot.observed_at)}</dd>
      <dt>Mower status time</dt><dd title={statusTime??undefined}>{display.date(statusTime)}</dd>
    </dl>
    {archive?.across_gap && <p className="small-note">This report follows an observation gap.</p>}
    <form className="settings-editor" onSubmit={event=>{
      event.preventDefault()
      if (draftMode && !rule) return
      const nowMs=Date.now()
      const scenario={snapshot,selectedMowerId,view,nowMs,cause,interlocks,commands}
      setResult({at:nowMs,preview:rule?evaluateRecoveryRule(rule,scenario):evaluateRecovery(scenario)})
    }}>
      {rule?.action!=='notify' && <div className="editor-fields">
        <label>Assumed cause<select value={cause} onChange={event=>{setCause(event.target.value as ScenarioEvidence);setResult(null)}}>
          <option value="unknown">Unknown</option><option value="active">Still active</option><option value="clear">Inspected and cleared</option>
        </select></label>
        <label>Assumed STOP and interlocks<select value={interlocks} onChange={event=>{setInterlocks(event.target.value as ScenarioEvidence);setResult(null)}}>
          <option value="unknown">Unknown</option><option value="active">Active STOP or interlock</option><option value="clear">Inspected and clear</option>
        </select></label>
      </div>}
      {draftMode && !rule && <p>Enter a valid fault code, battery minimum and lifetime to preview this draft.</p>}
      <button className="button secondary" disabled={draftMode&&!rule}>{draftMode?'Preview rule draft':'Run recovery dry run'}</button>
    </form>
    {result && <div role="status" aria-label="Recovery dry-run result" className="spaced">
      <h3>{result.preview.decision==='saved_only'&&archive?.kind==='transition'?'Saved state transition dry run':decisions[result.preview.decision]}</h3>
      <p>{result.preview.condition} · {view==='saved'?`As of PC receipt ${display.date(snapshot.observed_at)}`:`Evaluated ${display.date(new Date(result.at).toISOString())}`}.</p>
      <div className="table-scroll"><table aria-label="Recovery checks">
        <thead><tr><th scope="col">Check</th><th scope="col">Result</th><th scope="col">Evidence</th></tr></thead>
        <tbody>{result.preview.checks.map(item=><tr key={item.id}><th scope="row">{names[item.id]}</th>
          <td>{statusNames[item.status]}</td><td>{item.detail}</td></tr>)}</tbody>
      </table></div>
      <p className="small-note">Automatic recovery needs a qualified clearance detector and retry policy.</p>
    </div>}
  </>
}

export default function RecoveryDryRun({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay()
  const [saved,setSaved]=useState<SavedReport[]|null>(null),[selection,setSelection]=useState('current')
  const [loading,setLoading]=useState(false),[error,setError]=useState('')
  const [draft,setDraft]=useState<RecoveryRuleInput|null>(null)
  const selectedMowerId=w.snapshot.mower.id
  async function readSaved() {
    if (loading) return
    setLoading(true);setError('')
    try {
      const query=new URLSearchParams({expected_mower_id:selectedMowerId})
      const archive=await api<ReportArchive>(`recovery-reports?${query}`)
      if (archive.source!=='cloud'||archive.mower_id!==selectedMowerId) throw new Error('The selected mower changed. Reload its saved reports.')
      setSaved(archive.reports.filter(report=>report.snapshot.source==='cloud'&&report.snapshot.mower.id===selectedMowerId))
      setSelection('current')
    } catch (failure) {
      setError(failure instanceof Error?failure.message:'Could not load saved recovery reports.')
    } finally {setLoading(false)}
  }
  const historical=saved?.find(report=>report.id===selection)
  const snapshot=historical?.snapshot??w.snapshot, view=historical?'saved':'current'
  const commands=view==='current'?w.commands:undefined
  const rule=ruleFromInput(draft)
  const key=JSON.stringify([view,historical?.id,snapshot.source,snapshot.mower.id,snapshot.observed_at,snapshot.source_timestamp,snapshot.connected,
    snapshot.battery_percent,snapshot.status,snapshot.capabilities.canConfirmError,commands,!!draft,rule])
  return <section className="panel" aria-label="Recovery policy dry run">
    <span className="eyebrow">READ-ONLY SIMULATION</span><h3>Recovery policy dry run</h3>
    <p>Compare a current report, saved observation, or saved state transition with the acknowledgement checks. Cause and interlock choices are scenario assumptions.</p>
    <RecoveryRuleDrafts snapshot={w.snapshot} input={draft} rule={rule} onEdit={setDraft}/>
    <div className="toolbar-actions">
      <button className="button secondary" disabled={loading||w.mode!=='live'} onClick={()=>void readSaved()}>{loading?'Loading…':'Load saved reports'}</button>
      <label>Recovery report<select value={selection} onChange={event=>setSelection(event.target.value)}>
        <option value="current">Current cached report</option>
        {saved?.map(({id,kind,snapshot:report})=><option key={id} value={id}>{reportNames[kind]} · {display.date(report.observed_at)} · {report.status.state??'Unknown'} · Error {report.status.error_code??'unknown'}</option>)}
      </select></label>
    </div>
    {error && <p className="notice error" role="alert">{error}</p>}
    {saved?.length===0 && <p>There are no saved cloud reports for this mower.</p>}
    <RecoveryScenarioForm key={key} snapshot={snapshot} selectedMowerId={selectedMowerId} view={view} commands={commands} draftMode={!!draft} rule={rule} archive={historical}/>
  </section>
}
