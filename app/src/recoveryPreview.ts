import type {MowerCommand, Snapshot} from './types'

export type ScenarioEvidence = 'unknown'|'active'|'clear'
export type RecoveryReportSnapshot = Pick<Snapshot,'source'|'observed_at'|'source_timestamp'|'connected'|'battery_percent'|'capabilities'> & {
  mower:Pick<Snapshot['mower'],'id'>;
  status:Pick<Snapshot['status'],'state'|'activity'|'inactive_reason'|'error_code'|'error_confirmable'>;
}
export type RecoveryScenario = {
  snapshot:RecoveryReportSnapshot; selectedMowerId:string; view:'current'|'saved'; nowMs:number;
  cause:ScenarioEvidence; interlocks:ScenarioEvidence; commands?:readonly MowerCommand[];
}
type CheckId = 'source'|'state'|'cloud'|'cause'|'interlocks'|'attempts'|'trigger'|'battery'|'expiry'
type CheckStatus = 'pass'|'pending'|'blocked'
type RecoveryCheck = {id:CheckId; status:CheckStatus; detail:string}
export type RecoveryPreview = {decision:'scenario_pass'|'saved_only'|'blocked'; code:number|null; condition:string; checks:RecoveryCheck[]}
export type RecoveryRule = {
  error_code:number; action:'notify'|'offer_acknowledgement'; minimum_battery_percent:number|null;
  lifetime_hours:number; expires_at:string|null;
}
export type SavedRecoveryRule = RecoveryRule & {saved_at:string; expires_at:string}
export type RecoveryRuleInput = {code:string; battery:string; action:RecoveryRule['action']; lifetime:string; saved?:SavedRecoveryRule}
type RuleDecision = 'would_notify'|'would_offer_acknowledgement'|'expired'|'skipped'|'needs_evidence'|'blocked'
export type RecoveryRulePreview = Omit<RecoveryPreview,'decision'> & {decision:RuleDecision}

const MAX_AGE_MS = 180_000
const inspectedCauses:Record<number,{name:string; evidence:string}> = {
  9:{name:'Trapped',evidence:'Inspect and clear the obstruction and verify that the mower is stable.'},
  12:{name:'Empty battery',evidence:'Verify normal charging and a recovered battery.'},
  16:{name:'Stuck in charging station',evidence:'Inspect the dock and verify the mower and approach are clear.'},
  17:{name:'Charging station blocked',evidence:'Clear the obstruction and verify the dock and approach are clear.'},
}
const localConditions:Record<number,string> = {
  10:'Upside down',14:'Temporary lifted',15:'Lifted',18:'Rear collision sensor',19:'Front collision sensor',
  20:'Right wheel motor blocked',21:'Left wheel motor blocked',24:'Cutting motor drive defect',25:'Cutting means blocked',
  29:'Too steep slope',31:'Failed Start/Stop button',32:'Failed tilt sensor',33:'Maximum tilt angle reached',148:'Chassis collision',
  62:'Battery A temperature outside operating range',63:'Battery B temperature outside operating range',78:'Slipped',
  161:'No charging station signal',
}

export function faultName(code:number) { return inspectedCauses[code]?.name??localConditions[code]??(code===93||code===111?'Positioning problem':`Error ${code}`) }
const check=(id:CheckId,status:CheckStatus,detail:string):RecoveryCheck=>({id,status,detail})
const epochMs=(value:unknown):value is number=>typeof value==='number' && Number.isSafeInteger(value) && value>0
function receiptMs(value:string) {
  return /(?:Z|[+-]\d{2}:\d{2})$/.test(value)?Date.parse(value):NaN
}

export function ruleFromInput(input:RecoveryRuleInput|null):RecoveryRule|null {
  if (!input) return null
  const error_code=Number(input.code),lifetime_hours=Number(input.lifetime)
  const minimum_battery_percent=input.battery===''?null:Number(input.battery)
  if (input.code==='' || !Number.isInteger(error_code) || error_code<0 || error_code>2_147_483_647 ||
      (error_code===0 && input.action!=='notify') ||
      !Number.isInteger(lifetime_hours) || lifetime_hours<1 || lifetime_hours>168 ||
      (minimum_battery_percent!==null && (!Number.isInteger(minimum_battery_percent) || minimum_battery_percent<0 || minimum_battery_percent>100))) return null
  const {saved,action}=input
  const unchanged=saved?.error_code===error_code && saved.action===action && saved.lifetime_hours===lifetime_hours &&
    saved.minimum_battery_percent===minimum_battery_percent
  return {error_code,action,minimum_battery_percent,lifetime_hours,expires_at:unchanged?saved.expires_at:null}
}

function sourceCheck({snapshot,selectedMowerId,view,nowMs}:RecoveryScenario) {
  if (snapshot.source!=='cloud' || !selectedMowerId || snapshot.mower.id!==selectedMowerId) {
    return check('source','blocked','Choose a cloud report for the selected mower.')
  }
  if (snapshot.connected!==true) return check('source','pending',view==='saved'&&snapshot.connected===null?
    'The saved report has no connection reading.':'The report needs a confirmed mower connection.')
  const receipt=receiptMs(snapshot.observed_at), reported=snapshot.source_timestamp
  const at=view==='saved'?receipt:nowMs
  if (!epochMs(receipt) || !epochMs(reported) || !epochMs(at)) {
    return check('source','pending','A PC receipt time and a mower status time in milliseconds are required.')
  }
  if (reported>receipt || receipt>at) return check('source','blocked','The mower and PC timestamps are out of order.')
  if (at-reported>MAX_AGE_MS) return check('source','pending','The mower status is older than the three-minute dry-run limit.')
  return check('source','pass',view==='saved'?'The mower report was fresh at the saved PC receipt time.':'The selected mower report is within the three-minute dry-run limit.')
}

function stateCheck(state:string|null,activity:string|null,code:number|null) {
  if (state==='STOPPED') return check('state','blocked','Review STOP and start requirements for the reported Stopped state.')
  if (state==='FATAL_ERROR' || state==='ERROR_AT_POWER_UP') {
    return check('state','blocked','The reported fatal or startup fault requires local review.')
  }
  if (activity==='MOWING' || activity==='LEAVING' || activity==='GOING_HOME') {
    return check('state','blocked','The report still shows motion-related activity.')
  }
  if (code===0) return check('state','blocked','The report shows error code zero.')
  if (state!=='ERROR' || code===null) return check('state','pending','The model requires Error state and a valid error code.')
  return check('state','pass',`The mower reports Error state with code ${code}.`)
}

function causeCheck(code:number|null,evidence:ScenarioEvidence,battery:number|null) {
  if (code===161) return check('cause','blocked','Check the charging station light and power. The mower cannot confirm this fault remotely.')
  if (code===62 || code===63) return check('cause','blocked','Wait for the battery temperature to return to its operating range. The mower may resume automatically.')
  if (code!==null && localConditions[code]) return check('cause','blocked','This condition requires local inspection.')
  if (code===93 || code===111) return check('cause','pending','Review reliable positioning and the reference signal for this condition.')
  const policy=code===null?undefined:inspectedCauses[code]
  if (!policy) return check('cause','pending','Condition-specific clearance evidence is unavailable for this report.')
  if (code===12 && battery===0) return check('cause','blocked','The report still shows an empty battery.')
  if (evidence==='active') return check('cause','blocked',`The cause is still active in this scenario. ${policy.evidence}`)
  if (evidence!=='clear') return check('cause','pending',policy.evidence)
  return check('cause','pass','The scenario assumes the condition-specific check passed.')
}

function attemptCheck({snapshot,view,commands}:RecoveryScenario,code:number|null) {
  if (view==='saved') return check('attempts','pending','Prior-attempt evidence is unknown for this saved observation.')
  if (!commands) return check('attempts','pending','The selected mower command history is unavailable.')
  if (commands.some(command=>command.status==='preparing'||command.status==='submitting')) {
    return check('attempts','blocked','A command is still being checked or submitted.')
  }
  const previous=commands.find(command=>command.kind==='ConfirmError' && command.params.error_code===code &&
    (command.status==='accepted'||command.status==='uncertain'))
  if (previous) {
    const verified=previous.verification, cleared=verified?.source_timestamp, reported=snapshot.source_timestamp
    const started=receiptMs(previous.created_at), received=receiptMs(verified?.observed_at??'')
    const currentReceipt=receiptMs(snapshot.observed_at)
    if (verified?.matches!==true || verified.newer_source_status!==true || verified.status?.error_code!==0 ||
        !epochMs(cleared) || !epochMs(reported) || !epochMs(started) || !epochMs(received) || !epochMs(currentReceipt) ||
        cleared<started || received<cleared || cleared>=reported || received>currentReceipt) {
      return check('attempts','blocked','Review the earlier acknowledgement. A newer report has yet to verify clearing before this occurrence.')
    }
    return check('attempts','pass','The current fault report follows a verified clearing observation.')
  }
  return check('attempts','pass','The visible command history is clear for this error.')
}

export function evaluateRecovery(scenario:RecoveryScenario):RecoveryPreview {
  const {snapshot,view,cause,interlocks}=scenario
  const {state,activity,error_code:raw,error_confirmable}=snapshot.status
  const code=typeof raw==='number' && Number.isInteger(raw) && raw>=0 && raw<=2_147_483_647 ? raw : null
  const offered=code!==null && code>0 && error_confirmable===true && snapshot.capabilities.canConfirmError===true
  const condition=code===null?'Error code unavailable':code===0?(state==='STOPPED'?'Stopped with no reported error':'No reported error'):
    faultName(code)
  const checks=[sourceCheck(scenario),stateCheck(state,activity,code),
    offered?check('cloud','pass','Cloud capability and the current error flag offer acknowledgement.'):
      check('cloud','pending','Both cloud capability and the specific error must offer acknowledgement.'),
    causeCheck(code,cause,snapshot.battery_percent),
    interlocks==='clear'?check('interlocks','pass','The scenario assumes STOP, lift, tilt and motor interlocks are clear.'):
      interlocks==='active'?check('interlocks','blocked','The scenario has an active STOP or interlock.'):
        check('interlocks','pending','Verify STOP, lift, tilt and motor interlocks separately from the cloud report.'),
    attemptCheck(scenario,code),
  ]
  const decision=view==='saved'?'saved_only':checks.every(item=>item.status==='pass')?'scenario_pass':'blocked'
  return {decision,code,condition,checks}
}

function expiryCheck(rule:RecoveryRule,nowMs:number) {
  if (!epochMs(nowMs)) return check('expiry','pending','A valid PC evaluation time is required.')
  if (rule.expires_at===null) return check('expiry','pass',`This draft gets a ${rule.lifetime_hours}-hour lifetime when saved.`)
  const expires=receiptMs(rule.expires_at)
  if (!epochMs(expires)) return check('expiry','pending','A valid draft expiry is required.')
  return nowMs>=expires ? check('expiry','blocked','The saved draft has expired.') :
    check('expiry','pass','The saved draft is within its lifetime.')
}

function triggerCheck(expected:number,code:number|null,state:string|null) {
  if (code===null) return check('trigger','pending','The report needs a valid error code.')
  if (expected===0) {
    return code===0 && state==='STOPPED' ? check('trigger','pass','The mower reports Stopped with error code zero.') :
      check('trigger','blocked','This draft requires Stopped with error code zero.')
  }
  return code===expected ? check('trigger','pass',`The report matches error ${expected}.`) :
    check('trigger','blocked',`The draft is for error ${expected}. The report has error ${code}.`)
}

export function evaluateRecoveryRule(rule:RecoveryRule,scenario:RecoveryScenario):RecoveryRulePreview {
  const {code,condition,checks:recovery}=evaluateRecovery(scenario)
  const trigger=triggerCheck(rule.error_code,code,scenario.snapshot.status.state)
  const minimum=rule.minimum_battery_percent, level=scenario.snapshot.battery_percent
  const battery = minimum===null ? check('battery','pass','Any battery level can match this draft.') :
    typeof level!=='number' || !Number.isFinite(level) || level<0 || level>100 ?
      check('battery','pending',`The draft requires a battery report of at least ${minimum}%.`) : level>=minimum ?
      check('battery','pass',`The reported ${level}% meets the ${minimum}% minimum.`) :
      check('battery','blocked',`The reported ${level}% is below the ${minimum}% minimum.`)
  const expiry=expiryCheck(rule,scenario.nowMs)
  const [source,...acknowledgement]=recovery
  const notify=rule.action==='notify'
  const checks=[source,trigger,battery,expiry,...(notify?[]:acknowledgement)]
  let decision:RuleDecision=notify?'would_notify':'would_offer_acknowledgement'
  if (expiry.status==='blocked') decision='expired'
  else if (trigger.status==='blocked' || battery.status==='blocked') decision='skipped'
  else if (checks.some(item=>item.status==='blocked')) decision='blocked'
  else if (checks.some(item=>item.status==='pending')) decision='needs_evidence'
  return {decision,code,condition,checks}
}
