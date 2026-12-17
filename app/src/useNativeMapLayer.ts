import {useCallback, useEffect, useRef, useState} from 'react'
import {api} from './api'

export function useNativeMapLayer<View extends {mower_id:string;map_sha256:string}, References extends object>(
  endpoint:string,mowerId:string,mapSha:string,enabled:boolean,captureCount:number,positionReadAt:string|null,query='',initiallyShown=true,preload=true,
) {
  const [data,setData] = useState<View|null>(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [showCells,setShowCells] = useState(initiallyShown)
  const request = useRef({version:0,pending:0})
  const read = useCallback(async (references?:References) => {
    const state = request.current
    const version = ++state.version
    state.pending++
    setBusy(true);setError('')
    const target = {expected_mower_id:mowerId,expected_map_sha256:mapSha}
    try {
      const params = new URLSearchParams(query)
      for (const [name,value] of Object.entries(target)) params.set(name,value)
      const result = references ? await api<View>(`${endpoint}/calibration`,{...target,...references}) :
        await api<View>(`${endpoint}?${params}`)
      if (result.mower_id!==mowerId || result.map_sha256!==mapSha) throw new Error('The selected mower or map changed.')
      if (state.version===version) setData(result)
    } catch (e) {
      if (state.version===version) {
        if (!references) setData(null)
        setError(e instanceof Error ? e.message : 'The saved map layer is unavailable.')
      }
    } finally {state.pending--;if (state.version===version) setBusy(false)}
  },[endpoint,mowerId,mapSha,query])
  const requested=enabled&&(showCells||preload)
  useEffect(() => {
    if (!requested) return
    const state = request.current
    const timer = setTimeout(() => void read(),0)
    const poll = setInterval(() => {if (showCells && !document.hidden && !state.pending) void read()},30_000)
    return () => {clearTimeout(timer);clearInterval(poll);state.version++}
  },[requested,read,captureCount,positionReadAt,showCells])
  return {data,error,busy,read,showCells,setShowCells}
}
