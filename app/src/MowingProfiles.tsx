import {useState} from 'react'
import {CommandResult} from './CommandPanel'
import type {Action} from './CommandPanel'
import {DetailHeading} from './CloudDetails'
import {isProfileEdit} from './display'
import type {ProfileEditKind} from './display'
import {useDetail} from './useDetail'
import type {Workspace} from './types'

type Profile={profile_id:string;name:string;active:boolean|null}
type ProfileList={profiles:Profile[];current_profile_id:string|null;revision:string}
type ProfileAction='ActivateProfile'|ProfileEditKind
const confirmLabels={ActivateProfile:'Activate profile',CreateProfile:'Create profile',RenameProfile:'Rename profile',DeleteProfile:'Delete profile'}

function profileLabel(profile:Profile,profiles:Profile[]) {
  return profiles.some(other=>other.profile_id!==profile.profile_id&&other.name===profile.name)
    ? `${profile.name} (${profile.profile_id})` : profile.name
}

function ProfileReview({action,current,target,name}:{action:ProfileAction;current:string;target:string;name:string}) {
  if(action==='CreateProfile')return <>
    <strong>Create {name} from {current}</strong>
    <p>Husqvarna will copy the current profile’s settings into a new inactive profile.</p>
  </>
  if(action==='RenameProfile')return <>
    <strong>Rename {current} to {name}</strong>
    <p>The new name applies to the current profile.</p>
  </>
  if(action==='DeleteProfile')return <>
    <strong>Delete {target}</strong>
    <p>This removes the saved profile and its installation settings. Check the profile name before confirming.</p>
  </>
  return <>
    <strong>Switch from {current} to {target}</strong>
    <p>The mower will load the selected profile’s work areas, map and settings. Choose the profile that matches the mower’s installation.</p>
    <p>Husqvarna supplies names and active flags for this review. Refresh the map and review the settings once the selected profile is reported as current.</p>
  </>
}

function ProfileControls({workspace:w,act,busy}:{workspace:Workspace;act:Action;busy:boolean}) {
  const mowerId=w.snapshot.mower.id
  const latest=w.commands?.find(command=>command.kind==='ActivateProfile'||isProfileEdit(command.kind))
  const cacheRevision=w.commands?.find(command=>isProfileEdit(command.kind)&&command.profile_verification)?.profile_verification?.observed_at
  const {result,busy:loading,error,download}=useDetail<{review:ProfileList}>('profiles',mowerId,w.mode==='live',undefined,cacheRevision)
  const [action,setAction]=useState<ProfileAction>('ActivateProfile')
  const [selection,setSelection]=useState('')
  const [name,setName]=useState('')
  const [reviewedRevision,setReviewedRevision]=useState<string|null>(null)
  const list=result?.data.review
  const profiles=list?.profiles??[]
  const current=profiles.find(profile=>profile.profile_id===list?.current_profile_id)
  const inactive=profiles.filter(profile=>profile.active===false)
  const edit=action!=='ActivateProfile'
  const needsName=action==='CreateProfile'||action==='RenameProfile'
  const newName=name.trim()
  const target=needsName?current:inactive.find(profile=>profile.profile_id===selection)
  const stale=!!result&&(result.installation_revision??null)!==(w.installation_revision??null)
  const locked=loading||busy||stale||w.read_only||w.snapshot.connected!==true
  const ready=!!target&&!!current&&!!list&&(!needsName||!!newName)&&(action!=='RenameProfile'||newName!==current.name)
  const reviewed=ready&&reviewedRevision===list?.revision

  function choose(next:ProfileAction) {
    setAction(next);setSelection('');setName('');setReviewedRevision(null)
  }

  async function refresh() {
    choose('ActivateProfile')
    await download()
  }

  async function submit() {
    if (locked||!reviewed||!list||!target) return
    const params={profile_id:target.profile_id,expected_profile_revision:list.revision,...(needsName?{name:newName}:{})}
    choose('ActivateProfile')
    await act('commands',{request_id:crypto.randomUUID(),expected_mower_id:mowerId,kind:action,params})
  }

  if(w.mode!=='live') return <p>Connect the mower account to view its profiles.</p>
  return <>
    <DetailHeading title="Saved profiles" stamp={result?.observed_at} busy={loading||busy} download={refresh}/>
    {error&&<p className="notice error" role="alert">{error}</p>}
    {list&&list.profiles.length>0&&<ul className="condition-list" aria-label="Reported profiles">
      {profiles.map(profile=><li key={profile.profile_id}>{profileLabel(profile,profiles)}{profile.profile_id===current?.profile_id&&
        <> · <strong>{stale?'Previously reported current':'Current profile'}</strong></>}</li>)}
    </ul>}
    {list&&list.profiles.length===0&&<p>Husqvarna returned no profiles for this mower.</p>}
    {list&&list.profiles.length===1&&<p>Only one profile was reported.</p>}
    {list&&list.profiles.length>0&&!current&&<p>The report does not identify one current profile. Refresh the profile list.</p>}
    {stale&&<p>Refresh the list to review another profile change.</p>}
    {w.snapshot.connected!==true&&current&&<p>Wait for the mower to report a connection before changing profiles.</p>}
    {!edit&&current&&inactive.length>0&&<div className="toolbar-actions profile-selection">
      <label className="editor-label">Profile to activate<select aria-label="Profile to activate" value={selection} disabled={locked}
        onChange={event=>{setSelection(event.target.value);setReviewedRevision(null)}}>
        <option value="">Choose a profile</option>{inactive.map(profile=><option value={profile.profile_id} key={profile.profile_id}>{profileLabel(profile,profiles)}</option>)}
      </select></label>
      <button className="button secondary" type="button" disabled={locked||!target||!list}
        onClick={()=>setReviewedRevision(list?.revision??null)}>Review profile change</button>
    </div>}
    {!edit&&current&&<div className="toolbar-actions profile-selection">
      <button className="button secondary" type="button" disabled={locked} onClick={()=>choose('CreateProfile')}>Copy current profile</button>
      <button className="button secondary" type="button" disabled={locked} onClick={()=>choose('RenameProfile')}>Rename current profile</button>
      {inactive.length>0&&<button className="button secondary" type="button" disabled={locked} onClick={()=>choose('DeleteProfile')}>Delete an inactive profile</button>}
    </div>}
    {edit&&!reviewed&&<form className="command-options" aria-label="Profile edit" onSubmit={event=>{
      event.preventDefault();if (ready&&!locked) setReviewedRevision(list?.revision??null)
    }}>
      <div className="editor-fields">
        {needsName?<label>New profile name<input type="text" required disabled={locked} value={name}
          onChange={event=>{setName(event.target.value);setReviewedRevision(null)}}/></label>:
          <label>Profile to delete<select aria-label="Profile to delete" required disabled={locked} value={selection}
            onChange={event=>{setSelection(event.target.value);setReviewedRevision(null)}}>
            <option value="">Choose an inactive profile</option>{inactive.map(profile=><option value={profile.profile_id} key={profile.profile_id}>{profileLabel(profile,profiles)}</option>)}
          </select></label>}
      </div>
      <div className="toolbar-actions profile-selection">
        <button className="button secondary" disabled={locked||!ready}>Review profile edit</button>
        <button className="button secondary" type="button" onClick={()=>choose('ActivateProfile')}>Cancel edit</button>
      </div>
    </form>}
    {reviewed&&current&&target&&<div className="command-result" aria-label="Profile change review">
      <ProfileReview action={action} current={profileLabel(current,profiles)} target={profileLabel(target,profiles)} name={newName}/>
      <button className={`button ${action==='DeleteProfile'?'delete-profile':'primary'}`} type="button" disabled={locked} onClick={()=>void submit()}>{confirmLabels[action]}</button>
      <button className="button secondary spaced" type="button" onClick={()=>choose('ActivateProfile')}>{edit?'Cancel edit':'Cancel review'}</button>
    </div>}
    {latest&&<CommandResult workspace={w} act={act} busy={busy} kind={latest.kind}/>}
  </>
}

export default function MowingProfiles(props:{workspace:Workspace;act:Action;busy:boolean}) {
  const [opened,setOpened]=useState(false)
  return <section className="panel" aria-label="Mowing profiles"><details onToggle={event=>{if(event.currentTarget.open)setOpened(true)}}>
    <summary>Mowing profiles</summary>
    {opened&&<ProfileControls {...props}/>}
  </details></section>
}
