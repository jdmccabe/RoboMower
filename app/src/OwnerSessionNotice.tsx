import {useSyncExternalStore} from 'react'
import {ownerSession} from './ownerSession'
import type {Workspace} from './types'

export function useOwnerSession(w:Workspace){
  return useSyncExternalStore(ownerSession.subscribe,()=>ownerSession.status(w))
}
export function OwnerSessionNotice({workspace}:{workspace:Workspace}){
  const status=useOwnerSession(workspace)
  return status==='empty'?<p className="small-note">After verification this tab reuses the PIN for owner settings and signed Wi-Fi delivery. Reload or close the tab to clear it.</p>:
    <div className="toolbar-actions"><span>{status==='verified'?'PIN verified for this tab. Leave the field empty to reuse it.':'Waiting for the owner action to finish.'}</span>
    <button type="button" className="button secondary" onClick={ownerSession.forget}>Forget tab PIN</button></div>
}
