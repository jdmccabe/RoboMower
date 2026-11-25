import {useCallback,useEffect,useState} from 'react'
import {api} from './api'

export type Detail<T> = {status:'ready';mower_id:string;observed_at:string;fingerprint:string;data:T;installation_revision?:string}
type Missing = {status:'not_downloaded'|'not_connected'}
export function useDetail<T>(kind:string, mowerId:string, enabled:boolean, areaId?:number, cacheRevision?:string) {
  const [result,setResult]=useState<Detail<T>|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const suffix=areaId===undefined ? '' : `?area_id=${areaId}`
  const download=useCallback(async()=>{
    setBusy(true);setError('')
    try {
      const r=await api<Detail<T>|Missing>(`details/${kind}/download${suffix}`,{})
      if(r.status!=='ready'||r.mower_id!==mowerId)throw new Error('Reconnect and select this mower before loading its data.')
      setResult(r)
    }catch(error){setError(error instanceof Error ? error.message : 'The cloud read failed.')}finally{setBusy(false)}
  },[kind,suffix,mowerId])
  useEffect(()=>{
    let active=true
    if(!enabled)return
    const read=async()=>{
      setResult(null);setError('');setBusy(true)
      try {
        let r=await api<Detail<T>|Missing>(`details/${kind}${suffix}`)
        if(active&&r.status==='not_downloaded')r=await api<Detail<T>|Missing>(`details/${kind}/download${suffix}`,{})
        if(!active)return
        if(r.status!=='ready'||r.mower_id!==mowerId)throw new Error('Connect and select this mower before loading its data.')
        setResult(r)
      }catch(error){if(active)setError(error instanceof Error ? error.message : 'The cloud read failed.')}finally{if(active)setBusy(false)}
    }
    void read()
    return()=>{active=false}
  },[kind,suffix,mowerId,enabled,cacheRevision])
  return {result:enabled?result:null,busy,error,download}
}
