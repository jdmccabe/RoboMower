import assert from 'node:assert/strict'
import {test} from 'node:test'
import {evaluateRecovery,evaluateRecoveryRule,ruleFromInput} from '../src/recoveryPreview.ts'
import type {RecoveryRule,RecoveryScenario} from '../src/recoveryPreview.ts'
import type {MowerCommand,Snapshot} from '../src/types'

const now=Date.parse('2026-11-10T16:00:00Z')
const snapshot:Snapshot={source:'cloud',observed_at:new Date(now-1000).toISOString(),source_timestamp:now-2000,
  mower:{id:'fixture',name:'Test mower',model:'Test'},connected:true,battery_percent:70,
  status:{state:'ERROR',activity:'NOT_APPLICABLE',inactive_reason:null,error_code:9,error_confirmable:true,work_area_id:null},
  capabilities:{canConfirmError:true},positions:[],calendar:[],work_areas:[],statistics:{},settings:{},planner:{},note:''}
const scenario:RecoveryScenario={snapshot,selectedMowerId:'fixture',view:'current',nowMs:now,cause:'clear',interlocks:'clear',commands:[]}

test('simulated station recovery never enables direct confirmation of 161',()=>{
  for(const error_confirmable of [true,false]){
    const status={...snapshot.status,error_code:161,error_confirmable}
    const r=evaluateRecovery({...scenario,snapshot:{...snapshot,status}})
    assert.equal(r.decision,'blocked')
    assert.equal(r.checks.find(c=>c.id==='cause')?.status,'blocked')
  }
})

test('an inspected cleared fault can pass the modeled acknowledgement checks',()=>{
  const result=evaluateRecovery(scenario)
  assert.equal(result.decision,'scenario_pass')
  assert.equal(result.condition,'Trapped')
  assert.ok(result.checks.every(check=>check.status==='pass'))
})

test('confirmability alone cannot clear an active cause or unknown interlocks',()=>{
  const result=evaluateRecovery({...scenario,cause:'active',interlocks:'unknown'})
  assert.equal(result.decision,'blocked')
  assert.equal(result.checks.find(check=>check.id==='cloud')?.status,'pass')
  assert.equal(result.checks.find(check=>check.id==='cause')?.status,'blocked')
  assert.equal(result.checks.find(check=>check.id==='interlocks')?.status,'pending')
})

test('stopped without an error and fatal safety conditions stay separate',()=>{
  const stopped={...snapshot,status:{...snapshot.status,state:'STOPPED',error_code:0,error_confirmable:false}}
  const result=evaluateRecovery({...scenario,snapshot:stopped})
  assert.equal(result.decision,'blocked')
  assert.match(result.checks.find(check=>check.id==='state')?.detail??'',/STOP and start requirements/)
  const lifted={...snapshot,status:{...snapshot.status,state:'FATAL_ERROR',error_code:15}}
  const fatal=evaluateRecovery({...scenario,snapshot:lifted})
  assert.equal(fatal.decision,'blocked')
  assert.match(fatal.checks.find(check=>check.id==='cause')?.detail??'',/local inspection/)
})

test('battery temperature faults stay blocked even with otherwise clear evidence',()=>{
  for (const error_code of [62,63]) {
    const result=evaluateRecovery({...scenario,snapshot:{...snapshot,status:{...snapshot.status,error_code}}})
    assert.equal(result.decision,'blocked')
    assert.match(result.checks.find(check=>check.id==='cause')?.detail??'',/battery temperature/)
  }
})

test('missing station signal blocks remote acknowledgement',()=>{
  const result=evaluateRecovery({...scenario,snapshot:{...snapshot,status:{...snapshot.status,error_code:161}}})
  assert.equal(result.condition,'No charging station signal')
  assert.equal(result.decision,'blocked')
  assert.match(result.checks.find(check=>check.id==='cause')?.detail??'',/charging station light/)
})

test('requires current identity, connection and two valid clocks',()=>{
  const invalid:Partial<RecoveryScenario>[]=[
    {selectedMowerId:'another'}, {snapshot:{...snapshot,source:'demo'}}, {snapshot:{...snapshot,connected:null}},
    {snapshot:{...snapshot,source_timestamp:now/1000}}, {snapshot:{...snapshot,source_timestamp:now+100}},
    {snapshot:{...snapshot,source_timestamp:now-180_001}}, {snapshot:{...snapshot,observed_at:'2026-11-10T16:00:00'}},
    {nowMs:now+181_000},
  ]
  for (const changed of invalid) {
    const result=evaluateRecovery({...scenario,...changed})
    assert.equal(result.decision,'blocked')
    assert.notEqual(result.checks.find(check=>check.id==='source')?.status,'pass')
  }
})

test('an accepted or uncertain acknowledgement needs a verified clearing report before another attempt',()=>{
  const attempt:MowerCommand={id:'attempt',kind:'ConfirmError',params:{error_code:9},created_at:new Date(now-7000).toISOString(),
    status:'accepted',message:'Accepted'}
  for (const command of [attempt,{...attempt,status:'uncertain'} as const,{...attempt,status:'submitting'} as const]) {
    assert.equal(evaluateRecovery({...scenario,commands:[command]}).checks.find(check=>check.id==='attempts')?.status,'blocked')
  }
  const verification={observed_at:new Date(now-4000).toISOString(),source_timestamp:now-5000,
    status:{...snapshot.status,error_code:0},matches:true,newer_source_status:true}
  const verified={...attempt,verification}
  assert.equal(evaluateRecovery({...scenario,commands:[verified]}).decision,'scenario_pass')
  assert.equal(evaluateRecovery({...scenario,commands:[{...verified,verification:{...verification,newer_source_status:false}}]}).decision,'blocked')
})

test('a saved report uses its receipt time and keeps historical attempts unknown',()=>{
  const result=evaluateRecovery({...scenario,view:'saved',nowMs:now+86400_000})
  assert.equal(result.decision,'saved_only')
  assert.equal(result.checks.find(check=>check.id==='source')?.status,'pass')
  assert.equal(result.checks.find(check=>check.id==='attempts')?.status,'pending')
})

test('a clear assumption cannot override reported motion or an empty battery',()=>{
  const moving={...snapshot,status:{...snapshot.status,activity:'GOING_HOME'}}
  assert.equal(evaluateRecovery({...scenario,snapshot:moving}).checks.find(check=>check.id==='state')?.status,'blocked')
  const empty={...snapshot,battery_percent:0,status:{...snapshot.status,error_code:12}}
  assert.equal(evaluateRecovery({...scenario,snapshot:empty}).checks.find(check=>check.id==='cause')?.status,'blocked')
})

const draft:RecoveryRule={error_code:9,action:'offer_acknowledgement',minimum_battery_percent:70,lifetime_hours:24,
  expires_at:new Date(now+60_000).toISOString()}

test('an acknowledgement draft needs an exact trigger and all existing recovery checks',()=>{
  assert.equal(evaluateRecoveryRule(draft,scenario).decision,'would_offer_acknowledgement')
  assert.equal(evaluateRecoveryRule({...draft,error_code:16},scenario).decision,'skipped')
  const stopped={...snapshot,status:{...snapshot.status,state:'STOPPED',error_code:0}}
  assert.equal(evaluateRecoveryRule(draft,{...scenario,snapshot:stopped}).decision,'skipped')
  assert.equal(evaluateRecoveryRule(draft,{...scenario,interlocks:'active'}).decision,'blocked')
  assert.equal(evaluateRecoveryRule(draft,{...scenario,cause:'unknown'}).decision,'needs_evidence')
})

test('a battery condition needs a known value at or above its threshold',()=>{
  assert.equal(evaluateRecoveryRule(draft,{...scenario,snapshot:{...snapshot,battery_percent:69}}).decision,'skipped')
  const unknown={...scenario,snapshot:{...snapshot,battery_percent:null}}
  assert.equal(evaluateRecoveryRule(draft,unknown).decision,'needs_evidence')
  assert.equal(evaluateRecoveryRule({...draft,minimum_battery_percent:null},unknown).decision,'would_offer_acknowledgement')
})

test('a saved report retains unknown attempts and a rule expires at the evaluation time',()=>{
  const saved={...scenario,view:'saved' as const}
  assert.equal(evaluateRecoveryRule(draft,saved).decision,'needs_evidence')
  assert.equal(evaluateRecoveryRule(draft,{...saved,nowMs:now+60_000}).decision,'expired')
  assert.equal(evaluateRecoveryRule({...draft,expires_at:null},saved).decision,'needs_evidence')
})

test('a notification draft still needs a matching, fresh report for the selected mower',()=>{
  const notify={...draft,action:'notify' as const}
  const historical={...scenario,view:'saved' as const,cause:'active' as const,interlocks:'active' as const}
  assert.equal(evaluateRecoveryRule(notify,historical).decision,'would_notify')
  assert.equal(evaluateRecoveryRule(notify,{...historical,selectedMowerId:'another'}).decision,'blocked')
  const edge={...snapshot,source_timestamp:now-181_000}
  assert.equal(evaluateRecoveryRule(notify,{...historical,snapshot:edge}).decision,'would_notify')
  const stale={...edge,source_timestamp:edge.source_timestamp-1}
  assert.equal(evaluateRecoveryRule(notify,{...historical,snapshot:stale}).decision,'needs_evidence')
})

test('a zero-code notice matches Stopped without matching healthy or Paused reports',()=>{
  const form={code:'0',battery:'',lifetime:'24',action:'notify' as const}
  assert.equal(ruleFromInput({...form,code:''}),null)
  assert.equal(ruleFromInput({...form,action:'offer_acknowledgement'}),null)
  assert.equal(ruleFromInput(form)?.error_code,0)
  const stopNotice={...draft,error_code:0,action:'notify' as const}
  for (const [state,decision] of [['STOPPED','would_notify'],['PAUSED','skipped'],['IN_OPERATION','skipped']]) {
    const report={...snapshot,status:{...snapshot.status,state,error_code:0}}
    assert.equal(evaluateRecoveryRule(stopNotice,{...scenario,snapshot:report}).decision,decision)
  }
})

test('a saved Stopped transition with missing connection keeps the notice pending',()=>{
  const archived={...snapshot,connected:null,battery_percent:null,capabilities:{},
    status:{...snapshot.status,state:'STOPPED',error_code:0,error_confirmable:null}}
  const report=evaluateRecoveryRule({...draft,error_code:0,action:'notify',minimum_battery_percent:null},
    {...scenario,snapshot:archived,view:'saved'})
  assert.equal(report.decision,'needs_evidence')
  assert.equal(report.checks.find(check=>check.id==='trigger')?.status,'pass')
  assert.match(report.checks.find(check=>check.id==='source')?.detail??'',/saved report has no connection reading/i)
})
