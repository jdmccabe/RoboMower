import {useCallback,useEffect,useRef,useState} from 'react'
import {api} from './api'
import type {NativeTelemetryData} from './nativeTelemetry'
export function useNativeTelemetry(mowerId:string,mapSha:string,enabled:boolean){
 const [data,setData]=useState<NativeTelemetryData|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[showPoints,setShowPoints]=useState(false)
 const reading=useRef(false),mounted=useRef(true)
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
 const read=useCallback(async(capture:boolean|'wheels'=false)=>{if(reading.current)return;reading.current=true;setBusy(true);setError('');try{
  const result=await api<NativeTelemetryData>(capture==='wheels'?'native-telemetry/wheel-study':capture?'native-telemetry/read':'native-telemetry',capture?{expected_mower_id:mowerId,expected_map_sha256:mapSha}:undefined)
  if(!mounted.current)return
  if(result.status==='not_connected'||result.mower_id!==mowerId||result.map_sha256!==mapSha)throw new Error('The selected mower or map changed. Refresh before reading sensors.')
  setData(result)
 }catch(e){if(mounted.current)setError(e instanceof Error?e.message:'The native sensor read failed.')}finally{reading.current=false;if(mounted.current)setBusy(false)}},[mowerId,mapSha])
 useEffect(()=>{if(!enabled)return;const timer=setTimeout(()=>void read(),0);return()=>clearTimeout(timer)},[enabled,read])
 return {data,busy,error,read,showPoints,setShowPoints,located:data?.samples.filter(s=>s.point!==null)??[]}
}
