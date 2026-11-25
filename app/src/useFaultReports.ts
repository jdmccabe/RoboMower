import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from './api'
import {DETOUR_FAULT_CATEGORIES,detourFaultCells,faultCells,selectFaultReports} from './faultReports'
import type {FaultReports} from './faultReports'
import type {DetourGridInput} from './detourPreview'
export function useFaultReports(mowerId:string,mapSha:string,enabled:boolean,positionReadAt:string|null){
 const [data,setData]=useState<FaultReports|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),reading=useRef(false)
 const requestedRegistration=useRef<string|null|undefined>(undefined)
 const [categories,setCategories]=useState(['trapped','collision','position','dock']),[from,setFrom]=useState(''),[to,setTo]=useState(''),[showCells,setShowCells]=useState(true),[showPoints,setShowPoints]=useState(false),[selected,setSelected]=useState<string|null>(null)
 const read=useCallback(async(fresh=false)=>{if(reading.current)return;reading.current=true;setBusy(true);setError('');try{
  if(fresh){const result=await api<{mower_id:string}>('details/messages/download',{});if(result.mower_id!==mowerId)throw new Error('The selected mower changed. Reload the map.')}
  const result=await api<FaultReports>('fault-reports');if(result.status==='not_connected'){setData(null);throw new Error('Connect the mower account to view saved fault reports.')}
  if(result.mower_id!==mowerId||result.map_sha256!==mapSha)throw new Error('The selected mower or map changed. Refresh its map.')
  setData(result)
 }catch(e){setError(e instanceof Error?e.message:'Could not read saved fault reports.')}finally{reading.current=false;setBusy(false)}},[mowerId,mapSha])
 useEffect(()=>{
  if(!enabled||busy||requestedRegistration.current===positionReadAt)return
  const timer=setTimeout(()=>{
   if(reading.current)return
   requestedRegistration.current=positionReadAt
   void read()
  },0)
  return()=>clearTimeout(timer)
 },[enabled,busy,read,positionReadAt])
 const invalidRange=!!from&&!!to&&from>to
 const reports=invalidRange?[]:selectFaultReports(data?.reports??[],categories,from,to)
 const located=data?.status==='ready'?reports.filter(r=>r.point!==null):[]
 const routeInput:DetourGridInput|null=!busy && !error && !invalidRange && data?.status==='ready' &&
   data.mower_id===mowerId && data.map_sha256===mapSha && positionReadAt && data.registration_read_at===positionReadAt
   ? {cellSizeMm:data.cell_size_mm,origins:detourFaultCells(reports,data.cell_size_mm).map(cell=>[cell.x,cell.y])} : null
 const routeFilterKey=JSON.stringify([from,to,...DETOUR_FAULT_CATEGORIES.filter(category=>categories.includes(category))])
 return {data,error,busy,read,categories,setCategories,from,setFrom,to,setTo,showCells,setShowCells,showPoints,setShowPoints,selected,setSelected,
  invalidRange,reports,located,cells:faultCells(located,data?.cell_size_mm??5000),routeInput,routeFilterKey}
}
