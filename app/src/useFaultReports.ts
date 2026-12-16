import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from './api'
import {DETOUR_FAULT_CATEGORIES,detourFaultCells,faultCells,selectFaultReports} from './faultReports'
import type {FaultReports} from './faultReports'
import type {DetourGridInput} from './detourPreview'
export function useFaultReports(mowerId:string,mapSha:string,enabled:boolean,positionReadAt:string|null){
 const [data,setData]=useState<FaultReports|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),reading=useRef(false)
 const refreshAttempt=useRef(0)
 const [categories,setCategories]=useState(['trapped','collision','position','dock','lift','other']),[from,setFrom]=useState(''),[to,setTo]=useState(''),[showCells,setShowCells]=useState(true),[showPoints,setShowPoints]=useState(false),[selected,setSelected]=useState<string|null>(null)
 const read=useCallback(async(fresh=false)=>{if(reading.current)return;reading.current=true;setBusy(true);setError('');try{
  const accept=(result:FaultReports)=>{
   if(result.status==='not_connected'){setData(null);throw new Error('Connect the mower account to view saved fault reports.')}
   if(result.mower_id!==mowerId||result.map_sha256!==mapSha)throw new Error('The selected mower or map changed. Refresh its map.')
   setData(result)
  }
  const result=await api<FaultReports>('fault-reports');accept(result)
  const stale=!result.messages_read_at||Date.now()-Date.parse(result.messages_read_at)>300_000
  if(fresh || stale&&Date.now()-refreshAttempt.current>300_000){
   refreshAttempt.current=Date.now()
   const refreshed=await api<{mower_id:string}>('details/messages/download',{});if(refreshed.mower_id!==mowerId)throw new Error('The selected mower changed. Reload the map.')
   accept(await api<FaultReports>('fault-reports'))
  }
 }catch(e){setError(e instanceof Error?e.message:'Could not refresh reports. Saved reports remain visible.')}finally{reading.current=false;setBusy(false)}},[mowerId,mapSha])
 useEffect(()=>{if(!enabled)return;const first=setTimeout(()=>void read(),0),timer=setInterval(()=>{if(!document.hidden)void read()},30_000);return()=>{clearTimeout(first);clearInterval(timer)}},[enabled,read,positionReadAt])
 const invalidRange=!!from&&!!to&&from>to
 const reports=invalidRange?[]:selectFaultReports(data?.reports??[],categories,from,to)
 const nativeReports=invalidRange?[]:(data?.native_reports??[]).filter(r=>categories.includes(r.category)&&(!from||r.last_received_at.slice(0,10)>=from)&&(!to||r.last_received_at.slice(0,10)<=to))
 const located=data?.status==='ready'?reports.filter(r=>r.point!==null):[]
 const routeInput:DetourGridInput|null=!busy && !error && !invalidRange && data?.status==='ready' &&
   data.mower_id===mowerId && data.map_sha256===mapSha && positionReadAt && data.registration_read_at===positionReadAt
   ? {cellSizeMm:data.cell_size_mm,origins:detourFaultCells(reports,data.cell_size_mm).map(cell=>[cell.x,cell.y])} : null
 const routeFilterKey=JSON.stringify([from,to,...DETOUR_FAULT_CATEGORIES.filter(category=>categories.includes(category))])
 return {data,error,busy,read,categories,setCategories,from,setFrom,to,setTo,showCells,setShowCells,showPoints,setShowPoints,selected,setSelected,
  invalidRange,reports,located,nativeReports,cells:faultCells([...located,...nativeReports],data?.cell_size_mm??5000),routeInput,routeFilterKey}
}
