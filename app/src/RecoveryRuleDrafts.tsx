import {useCallback,useEffect,useState} from 'react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import type {RecoveryRule,RecoveryRuleInput,SavedRecoveryRule} from './recoveryPreview'
import type {Snapshot} from './types'

type DraftDocument = {source:Snapshot['source']; mower_id:string; revision:string; drafts:SavedRecoveryRule[]}

const endpoint='recovery-rule-drafts'
const actions = {offer_acknowledgement:'Offer acknowledgement in the app',notify:'Show a recovery notice'}

function inputFor(draft:SavedRecoveryRule):RecoveryRuleInput {
  return {code:String(draft.error_code),battery:draft.minimum_battery_percent?.toString()??'',
    action:draft.action,lifetime:String(draft.lifetime_hours),saved:draft}
}

export function RecoveryRuleDrafts({snapshot,input,rule,onEdit}:
  {snapshot:Snapshot;input:RecoveryRuleInput|null;rule:RecoveryRule|null;onEdit:(input:RecoveryRuleInput|null)=>void}) {
  const display=useDisplay(), source=snapshot.source, mowerId=snapshot.mower.id
  const [doc,setDoc]=useState<DraftDocument|null>(null),[busy,setBusy]=useState(true)
  const [error,setError]=useState(''),[message,setMessage]=useState('')
  const load=useCallback(async()=>{
    setBusy(true);setError('');setMessage('')
    try {
      const query=new URLSearchParams({expected_source:source,expected_mower_id:mowerId})
      const next=await api<DraftDocument>(`${endpoint}?${query}`)
      setDoc(next);onEdit(null)
    } catch (failure) {
      setError(failure instanceof Error?failure.message:'Could not load the saved rule drafts.')
    } finally {setBusy(false)}
  },[source,mowerId,onEdit])
  useEffect(()=>{
    const pending=window.setTimeout(()=>void load(),0)
    return ()=>window.clearTimeout(pending)
  },[load])

  const duplicate=rule && !input?.saved && doc?.drafts.some(draft=>draft.error_code===rule.error_code)
  const stopNotice=!!input?.code && Number(input.code)===0

  function select(value:string) {
    setError('');setMessage('')
    if (value==='new') {
      const code=snapshot.status.error_code
      const stopped=code===0 && snapshot.status.state==='STOPPED'
      onEdit({code:stopped || (code!==null && code>0)?String(code):'',battery:'',lifetime:'24',
        action:stopped?'notify':'offer_acknowledgement'})
    } else {
      const saved=doc?.drafts.find(draft=>String(draft.error_code)===value)
      onEdit(saved?inputFor(saved):null)
    }
  }

  async function change(remove:boolean) {
    if (!doc || !rule || busy) return
    setBusy(true);setError('');setMessage('')
    const key={expected_source:source,expected_mower_id:mowerId,expected_revision:doc.revision,error_code:rule.error_code}
    try {
      const next=await api<DraftDocument>(remove?`${endpoint}/remove`:endpoint,remove?key:{...key,
        action:rule.action,minimum_battery_percent:rule.minimum_battery_percent,lifetime_hours:rule.lifetime_hours})
      const saved=next.drafts.find(draft=>draft.error_code===rule.error_code)
      setDoc(next);onEdit(saved?inputFor(saved):null)
      setMessage(remove?'Rule draft removed.':'Rule draft saved on this PC.')
    } catch (failure) {
      setError(failure instanceof Error?failure.message:'Could not change the saved rule drafts.')
    } finally {setBusy(false)}
  }

  return <section className="spaced" aria-label="Recovery rule drafts">
    <h3>Recovery rule drafts</h3>
    <p>Choose a fault and an action to preview against the report below. Drafts are stored on this PC for the selected mower.</p>
    <div className="toolbar-actions">
      <label>Rule draft<select value={input?(input.saved?String(input.saved.error_code):'new'):''} disabled={busy} onChange={event=>select(event.target.value)}>
        <option value="">General recovery checks</option>
        <option value="new">New rule draft</option>
        {doc?.drafts.map(draft=><option key={draft.error_code} value={draft.error_code}>{draft.error_code===0?'Stopped (code 0)':`Error ${draft.error_code}`} · {actions[draft.action]}</option>)}
      </select></label>
      <button className="button secondary" disabled={busy} onClick={()=>void load()}>{busy&&!doc?'Loading drafts…':'Reload saved drafts'}</button>
    </div>
    {input && <form className="settings-editor" onSubmit={event=>{event.preventDefault();void change(false)}}>
      <div className="editor-fields">
        <label>Fault code (0 for Stopped)<input required type="number" min="0" max="2147483647" step="1" value={input.code} disabled={busy||!!input.saved}
          onChange={event=>{
            const code=event.target.value
            onEdit({...input,code,action:code && Number(code)===0?'notify':input.action})
          }}/></label>
        <label>Minimum battery (%)<input type="number" min="0" max="100" step="1" placeholder="Any" value={input.battery} disabled={busy}
          onChange={event=>onEdit({...input,battery:event.target.value})}/></label>
        <label>Proposed action<select value={input.action} disabled={busy} onChange={event=>onEdit({...input,action:event.target.value as RecoveryRule['action']})}>
          <option value="offer_acknowledgement" disabled={stopNotice}>{actions.offer_acknowledgement}</option><option value="notify">{actions.notify}</option>
        </select></label>
        <label>Lifetime after save (hours)<input required type="number" min="1" max="168" step="1" value={input.lifetime} disabled={busy}
          onChange={event=>onEdit({...input,lifetime:event.target.value})}/></label>
      </div>
      <p className="small-note">{rule?.expires_at?`Saved expiry ${display.date(rule.expires_at)}.`:'Saving starts the selected lifetime.'}</p>
      {duplicate && <p>Open the saved draft for this fault code to edit it.</p>}
      <div className="toolbar-actions">
        <button className="button secondary" disabled={!doc||!rule||!!duplicate||busy}>Save rule draft</button>
        {input.saved && <button type="button" className="button secondary" disabled={!rule||busy} onClick={()=>void change(true)}>Delete saved draft</button>}
      </div>
    </form>}
    {message && <p role="status">{message}</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
  </section>
}
