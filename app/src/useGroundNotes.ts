import {useEffect,useState} from 'react'
import {api} from './api'
import type {Bounds} from './mapGeometry'
export type GroundNote={id:string;source:string;mower_id:string;map_sha256:string;point:[number,number];radius_mm:number;kind:'wet'|'root'|'obstruction'|'note';text:string;expires_at:string|null;updated_at:string;revision:string;current_map:boolean;expired:boolean}
type Notes={source:string;mower_id:string;map_sha256:string|null;entries:GroundNote[]}
type Draft={id:string;point:[number,number]|null;radius_mm:number;kind:GroundNote['kind'];text:string;expires_local:string;revision:string|null}
const empty=():Draft=>({id:crypto.randomUUID(),point:null,radius_mm:1000,kind:'note',text:'',expires_local:'',revision:null})
function localTime(value:string|null){if(!value)return '';const d=new Date(value),pad=(v:number)=>String(v).padStart(2,'0');return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`}
export function useGroundNotes(mowerId:string,mapSha:string,bounds:Bounds){
 const [data,setData]=useState<Notes|null>(null),[error,setError]=useState(''),[message,setMessage]=useState(''),[busy,setBusy]=useState(false),[placing,setPlacing]=useState(false),[draft,setDraft]=useState<Draft>(empty),[showExpired,setShowExpired]=useState(false)
 const [readError,setReadError]=useState('')
 const valid=(r:Notes)=>{if(r.source!=='cloud'||r.mower_id!==mowerId||r.map_sha256!==mapSha)throw new Error('The selected mower or map changed. Refresh the map before editing notes.');return r}
 useEffect(()=>{let active=true;async function load(){try{const r=await api<Notes>('ground-notes');if(r.source!=='cloud'||r.mower_id!==mowerId||r.map_sha256!==mapSha)throw new Error('The selected mower or map changed. Refresh the map before editing notes.');if(active){setData(r);setReadError('')}}catch(e){if(active)setReadError(e instanceof Error?e.message:'Could not load ground notes.')}}const first=setTimeout(()=>void load(),0),timer=setInterval(()=>void load(),10000);return()=>{active=false;clearTimeout(first);clearInterval(timer)}},[mowerId,mapSha])
 function reset(){setDraft(empty());setPlacing(false);setError('')}
 function start(){reset();setError('');setMessage('');setPlacing(true)}
 function edit(note:GroundNote,move=false){setDraft({id:note.id,point:move?null:note.point,radius_mm:note.radius_mm,kind:note.kind,text:note.text,expires_local:localTime(note.expires_at),revision:note.revision});setPlacing(move);setError('');setMessage('')}
 function pick(point:[number,number]){if(point[0]<bounds[0]||point[0]>bounds[2]||point[1]<bounds[1]||point[1]>bounds[3]){setError('Choose a point inside the exported map bounds.');return}setDraft(d=>({...d,point}));setPlacing(false);setError('')}
 async function save(){if(!draft.point){setError('Choose a location on the map first.');return}setBusy(true);setError('');setMessage('');try{const entry={id:draft.id,point:draft.point,radius_mm:draft.radius_mm,kind:draft.kind,text:draft.text,expires_at:draft.expires_local?new Date(draft.expires_local).toISOString():null};setData(valid(await api<Notes>('ground-notes',{entry,expected_mower_id:mowerId,expected_source:'cloud',expected_map_sha256:mapSha,expected_revision:draft.revision})));reset();setMessage('Ground note saved on this PC.')}catch(e){setError(e instanceof Error?e.message:'The note was not saved.')}finally{setBusy(false)}}
 async function remove(note:GroundNote){setBusy(true);setError('');setMessage('');try{setData(valid(await api<Notes>(`ground-notes/${note.id}/remove`,{expected_mower_id:mowerId,expected_source:'cloud',expected_revision:note.revision})));if(draft.id===note.id)reset();setMessage('Ground note removed.')}catch(e){setError(e instanceof Error?e.message:'The note was not removed.')}finally{setBusy(false)}}
 const entries=data?.entries??[],visible=entries.filter(n=>n.current_map&&(!n.expired||showExpired))
 return {entries,visible,error:error||readError,message,busy,placing,setPlacing,draft,setDraft,showExpired,setShowExpired,start,edit,pick,reset,save,remove}
}
