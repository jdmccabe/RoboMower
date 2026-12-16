import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from './api'
import type {MapLocations} from './locationTypes'

export function useMapLocations(mowerId:string,mapSha:string) {
  const [data,setData]=useState<MapLocations|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[live,setLive]=useState(false)
  const active=useRef(false),reading=useRef(false)
  const validate=useCallback((result:MapLocations)=>{
    if(result.mower_id&&result.mower_id!==mowerId)throw new Error('The selected mower changed. Reload its map.')
    return result.map_sha256&&result.map_sha256!==mapSha?{...result,status:'map_changed' as const,markers:[],message:'The saved map changed. Refresh the map before showing positions.'}:result
  },[mowerId,mapSha])
  const load=useCallback(async()=>{
    try{const result=validate(await api<MapLocations>('map-locations'));if(active.current){setData(result);setError('');if(result.status==='map_changed')setLive(false)}}
    catch(e){if(active.current)setError(e instanceof Error?e.message:'Could not load saved positions.')}
  },[validate])
  const read=useCallback(async()=>{
    if(reading.current)return true
    reading.current=true;setBusy(true);setError('')
    try{
      const result=validate(await api<MapLocations>('map-locations/read',{expected_mower_id:mowerId}))
      if(active.current)setData(result)
      if(result.status==='map_changed'){if(active.current)setLive(false);return false}
      return true
    }catch(e){
      if(active.current){setError(e instanceof Error?e.message:'Nearby position read failed.');setLive(false);await load()}
      return false
    }finally{reading.current=false;if(active.current)setBusy(false)}
  },[mowerId,validate,load])
  useEffect(()=>{active.current=true;const first=window.setTimeout(()=>void load(),0);const timer=window.setInterval(()=>void load(),10000);return()=>{active.current=false;window.clearTimeout(first);window.clearInterval(timer)}},[load])
  useEffect(()=>{
    if(!live)return
    let cancelled=false,timer:ReturnType<typeof setTimeout>|undefined
    async function cycle(){const ok=await read();if(!cancelled&&ok)timer=setTimeout(()=>void cycle(),30000)}
    const first=window.setTimeout(()=>void cycle(),0)
    return()=>{cancelled=true;window.clearTimeout(first);if(timer)clearTimeout(timer)}
  },[live,read])
  return {data,error,busy:busy||data?.busy===true,live,setLive,read}
}
