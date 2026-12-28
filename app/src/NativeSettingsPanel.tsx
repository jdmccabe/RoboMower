import {useEffect,useRef,useState} from 'react'
import {RefreshCw} from 'lucide-react'
import {useDisplay} from './preferenceContext'
import {useNearbyReport} from './useNearbyReport'
import {CommandResult,type Action} from './CommandPanel'
import type {Workspace} from './types'
import type {NativeSetting,NativeSettingsReport} from './nativeSettingsTypes'
import {operatorSettingLabels} from './nativeSettingLabels'
import {OwnerSessionNotice,useOwnerSession} from './OwnerSessionNotice'

function ScalarSettingEditor({field,busy,blocked,credentialsReady=true,spot=false,onSave}:{field:NativeSetting;
  busy:boolean;blocked:boolean;credentialsReady?:boolean;spot?:boolean;onSave:(value:number|boolean)=>Promise<unknown>}) {
  const [value,setValue]=useState(field.value as number|boolean),sending=useRef(false)
  async function save(event:React.SubmitEvent) {
    event.preventDefault()
    if(sending.current||busy||blocked||!credentialsReady||value===field.value)return
    sending.current=true
    try{await onSave(value)}
    finally{sending.current=false}
  }
  const boolean=field.kind==='boolean',booleanNames=field.id==='mower_house'?['No','Yes']:['Disabled','Enabled']
  return <form className={`native-scalar-editor ${spot?'native-spot-editor':'native-operator-editor'}`} onSubmit={event=>void save(event)}>
    <label>{spot?'New sensitivity':`New ${field.label.toLowerCase()}`}<select aria-label={spot?'Spot sensitivity':`New ${field.label.toLowerCase()}`} value={String(value)} disabled={busy||blocked}
      onChange={event=>setValue(boolean?event.target.value==='true':Number(event.target.value))}>
      {boolean?booleanNames.map((label,index)=><option key={label} value={String(!!index)}>{label}</option>):
        field.choices.map(choice=><option key={choice.value} value={choice.value}>{choice.label}</option>)}</select></label>
    <button className="button secondary" type="submit" disabled={busy||blocked||!credentialsReady||value===field.value}>
      {spot?'Apply sensitivity':`Apply ${field.label.toLowerCase()}`}</button>
    {blocked&&<p className="small-note">Read nearby settings or check the previous change before another edit.</p>}
  </form>
}
const freshness={recent:'Recent read',stale:'Last saved read',clock_mismatch:'Clock mismatch'}

export default function NativeSettingsPanel({workspace:w,act,busy:commandBusy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const display=useDisplay(),{report,loadError,readError,busy,read,acceptReport}=useNearbyReport<NativeSettingsReport>(w,'native-settings')
  const [pin,setPin]=useState(''),[rememberPin,setRememberPin]=useState(false)
  useEffect(()=>{
    if(w.native_settings_update?.report)acceptReport(w.native_settings_update.report)
  },[w.native_settings_update,acceptReport])
  const sample=report?.status==='ready'?report:null,nearby=w.nearby_settings
  const latest=w.commands?.find(command=>['SetNativeSpotSensitivity','SetNativeOperatorSetting'].includes(command.kind))
  const pending=latest&&['preparing','submitting'].includes(latest.status)
  const needsRead=latest?.native_verification?.requires_read===true&&(!sample||
    !(Date.parse(sample.capture.started_at)>Date.parse(latest.native_verification.completed_at)))
  const session=useOwnerSession(w)
  const credentialsReady=session!=='pending'&&(pin.length>0?/^[0-9]{4}$/.test(pin):session==='verified'||!!w.native_owner_pin?.saved)
  const hasOperatorFields=sample?.groups.some(group=>group.available===true&&group.settings.some(field=>field.id in operatorSettingLabels))
  async function changeOperator(field:NativeSetting,value:number|boolean) {
    const secret=pin||null,remember=pin.length>0&&rememberPin
    setPin('');setRememberPin(false)
    await act('native-settings/operator-setting',{request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,
      setting:field.id,expected_value:field.value,value,pin:secret,remember_pin:remember})
  }
  return <section className="panel native-settings-panel" aria-label="Nearby mowing and accessory settings">
    <div className="panel-heading"><h3>Nearby mowing and accessory settings</h3>
      {sample&&<span className={`badge ${sample.freshness==='recent'?'ready':'planned'}`}>{freshness[sample.freshness]}</span>}
    </div>
    {w.mode!=='live'?<p>Connect your mower account to inspect its saved nearby settings.</p>:<>
      {w.access_role==='phone'?<p className="small-note">Read a new sample from the PC.</p>:<div className="toolbar-actions">
        <button className="button secondary" type="button" disabled={busy||commandBusy||!nearby?.configured||nearby.busy} onClick={()=>void read()}>
          <RefreshCw size={15} className={busy?'map-loading-icon':''}/>{busy?'Reading nearby…':'Read nearby settings'}
        </button>
        <p className="small-note">{nearby?.configured?'Keep the mower awake and within Bluetooth range.':'Configure the nearby Bluetooth reader on this PC.'}</p>
      </div>}
      {loadError&&<p className="notice error" role="alert">{loadError}</p>}
      {readError&&<p className="notice error" role="alert">{readError}</p>}
      {sample?<>
        <p className="small-note">Nearby snapshot · {sample.main_version}. Changes are checked against a fresh mower read.</p>
        {hasOperatorFields&&w.access_role!=='phone'&&<fieldset className="native-owner-pin" disabled={busy||commandBusy||!!nearby?.busy}>
          <legend>Owner settings access</legend>
          <OwnerSessionNotice workspace={w}/>
          <p className="small-note">Lighting, automatic timer and charging-station settings use the mower PIN over nearby Bluetooth.</p>
          <label>Mower PIN<input type="password" inputMode="numeric" autoComplete="off" maxLength={4} pattern="[0-9]{4}"
            value={pin} onChange={event=>setPin(event.target.value)} placeholder={w.native_owner_pin?.saved?'Leave empty to use the saved PIN':'Four digits'}/></label>
          <label className="native-pin-checkbox"><input type="checkbox" checked={rememberPin} onChange={event=>setRememberPin(event.target.checked)}/>
            Save PIN on this PC after verified login</label>
          <p className="small-note">Saved PINs use Windows encryption and are bound to this mower.</p>
          {w.native_owner_pin?.error&&<p className="notice error" role="alert">{w.native_owner_pin.error}</p>}
          {w.native_owner_pin?.saved&&<div className="toolbar-actions"><span>PIN saved on this PC.</span>
            <button type="button" className="button secondary" onClick={()=>void act('native-settings/operator-pin/forget',{expected_mower_id:w.snapshot.mower.id})}>Forget saved PIN</button></div>}
        </fieldset>}
        <div className="native-settings-groups">{sample.groups.map(group=><section key={group.id} className="native-settings-card" aria-label={group.label}>
          <div className="panel-heading"><h4>{group.label}</h4>
            <span className="badge">{group.available===null?'Not read':group.available===false?'Reports unavailable':group.availability_source==='flag'?'Reports available':'Read'}</span></div>
          {group.available===false&&<p className="small-note">The firmware reports this option unavailable. Stored values are shown for reference.</p>}
          <dl className="definition-list">{group.settings.map(setting=><div className="definition-pair" key={setting.id}>
            <dt>{setting.label}</dt><dd>{setting.display}</dd>
          </div>)}</dl>
          <p className="small-note">Read {display.date(group.read_at)}</p>
          {group.available===true&&w.access_role!=='phone'&&group.settings.map(field=>field.id in operatorSettingLabels&&
            field.availability==='reported'&&(typeof field.value==='boolean'||typeof field.value==='number'&&field.choices.some(choice=>choice.value===field.value))&&
            <ScalarSettingEditor key={`${sample.capture.sha256}:${field.id}`} field={field} onSave={value=>changeOperator(field,value)}
              busy={busy||commandBusy||!nearby?.configured||!!nearby?.busy} credentialsReady={credentialsReady}
              blocked={!!pending||!!needsRead||sample.freshness==='clock_mismatch'}/>)}
          {group.id==='spot_cutting'&&group.available===true&&w.access_role!=='phone'&&group.settings.map(field=>
            field.id==='spot_cutting_sensitivity'&&field.availability==='reported'&&typeof field.value==='number'&&field.choices.some(choice=>choice.value===field.value)&&
            typeof group.settings.find(item=>item.id==='spot_cutting_enabled')?.value==='boolean'&&
            <ScalarSettingEditor key={`${sample.capture.sha256}:${field.id}`} field={field} spot onSave={value=>act('native-settings/spot-sensitivity',{
              request_id:crypto.randomUUID(),expected_mower_id:w.snapshot.mower.id,expected_value:field.value,
              expected_enabled:group.settings.find(item=>item.id==='spot_cutting_enabled')!.value as boolean,value})}
              busy={busy||commandBusy||!nearby?.configured||!!nearby?.busy} blocked={!!pending||!!needsRead||sample.freshness==='clock_mismatch'}/>)}
        </section>)}</div>
      </>:<p>{loadError?'Saved nearby settings are unavailable.':report?'No nearby settings report is saved for this mower.':'Loading saved nearby settings…'}</p>}
      <CommandResult workspace={w} act={act} busy={busy||commandBusy} kind={latest?.kind??'SetNativeSpotSensitivity'}/>
    </>}
  </section>
}
