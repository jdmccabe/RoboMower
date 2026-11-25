import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from './api'
import type {Workspace} from './types'

type NativeReport={status:'not_connected'|'needs_read'|'ready';mower_id?:string;
  freshness?:'recent'|'stale'|'clock_mismatch';fresh_for_ms?:number;capture?:{finished_at:string}}

export function useNearbyReport<T extends NativeReport>(workspace:Workspace,endpoint:string) {
  const mowerId=workspace.snapshot.mower.id
  const [report,setReport]=useState<T|null>(null),[loadError,setLoadError]=useState(''),[readError,setReadError]=useState('')
  const [busy,setBusy]=useState(false),reading=useRef(false),generation=useRef(0)
  const acceptReport=useCallback((result:T)=>{
    generation.current++
    if(result.status!=='not_connected'&&result.mower_id!==mowerId){
      setReport(null);setLoadError('The selected mower changed. Reload its nearby report.');return
    }
    setReport(previous=>previous?.status==='ready'&&result.status==='ready'&&previous.capture&&result.capture&&
      previous.freshness!=='clock_mismatch'&&result.freshness!=='clock_mismatch'&&
      Date.parse(previous.capture.finished_at)>Date.parse(result.capture.finished_at)?previous:result)
    setLoadError('');setReadError('')
  },[mowerId])
  useEffect(()=>{
    if(workspace.mode!=='live')return
    let active=true,polling=false
    async function load() {
      if(reading.current||polling)return
      polling=true
      const sequence=generation.current
      try{
        const query=new URLSearchParams({expected_mower_id:mowerId})
        const result=await api<T>(`${endpoint}?${query}`)
        if(!active||sequence!==generation.current)return
        if(result.status!=='not_connected'&&result.mower_id!==mowerId){
          setReport(null)
          setLoadError('The selected mower changed. Reload its nearby report.')
        }else{setReport(result);setLoadError('')}
      }catch(cause){
        if(active&&sequence===generation.current)setLoadError(cause instanceof Error?cause.message:'The saved nearby report is unavailable.')
      }finally{polling=false}
    }
    void load()
    const timer=window.setInterval(()=>void load(),10000)
    return ()=>{active=false;window.clearInterval(timer)}
  },[workspace.mode,mowerId,endpoint])
  useEffect(()=>{
    if(report?.status!=='ready'||report.freshness!=='recent'||typeof report.fresh_for_ms!=='number')return
    const timer=window.setTimeout(()=>setReport(previous=>previous===report?{...report,freshness:'stale',fresh_for_ms:0}:previous),report.fresh_for_ms)
    return ()=>window.clearTimeout(timer)
  },[report])
  async function read() {
    if(reading.current||workspace.mode!=='live')return
    reading.current=true;const sequence=++generation.current;setBusy(true);setReadError('')
    try{
      const result=await api<T>(`${endpoint}/read`,{expected_mower_id:mowerId})
      if(sequence!==generation.current)return
      if(result.status==='not_connected'||result.mower_id!==mowerId){
        setReport(null)
        throw new Error('The selected mower changed. Reload its nearby report.')
      }
      setReport(result);setLoadError('')
    }catch(cause){if(sequence===generation.current)setReadError(cause instanceof Error?cause.message:'The nearby read failed.')}
    finally{reading.current=false;setBusy(false)}
  }
  return {report,loadError,readError,busy,read,acceptReport}
}
