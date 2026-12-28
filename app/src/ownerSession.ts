import type {Workspace} from './types'

// Private to the current JS document. Only the two explicit owner actions can
// use a verified PIN. Never populate a form, URL or browser storage with it.
type Delivery = {id:string;operation?:string;status:string;delivery?:string}
type Pending = {id:string;kind:'wifi'|'setting';pin:string;reused:boolean}
export function createOwnerSession(){
  let scope='',verified='',pending:Pending|null=null
  const listeners=new Set<()=>void>()
  const signal=()=>listeners.forEach(fn=>fn())
  const forget=()=>{verified='';pending=null;signal()}
  const key=(w:Workspace)=>w.mode==='live'&&w.access_role!=='phone'&&w.snapshot.source==='cloud'
    ?JSON.stringify([w.snapshot.mower.id,w.connection?.connected_at]):''
  function sync(w:Workspace){
    const next=key(w)
    if(next!==scope){scope=next;forget()}
  }
  function begin(w:Workspace,kind:Pending['kind'],id:string,input:string,persistent:boolean){
    if(!scope||key(w)!==scope||!id||pending)throw Error('Check the selected mower and previous owner action first.')
    if(input&&!/^\d{4}$/.test(input))throw Error('Enter four digits.')
    const pin=input||verified
    const reused=!input&&!!verified
    verified=''
    pending={id,kind,pin:persistent?'':pin,reused}
    signal()
    return pin||null
  }
  function setting(w:Workspace,id:string){
    if(pending?.kind!=='setting'||pending.id!==id)return
    const result=w.commands?.find(c=>c.id===id&&c.kind==='SetNativeOperatorSetting')
    const auth=result?.owner_auth
    verified=key(w)===scope&&result?.status==='accepted'&&auth?.status==='verified'&&auth.logout_verified&&!auth.used_saved_pin?pending.pin:''
    pending=null;signal()
  }
  function delivery(w:Workspace,jobs:Delivery[]){
    if(pending?.kind!=='wifi'||key(w)!==scope)return
    const job=jobs.find(j=>j.id===pending?.id&&j.operation==='wifi_delivery')
    if(!job||['review','reserved','running'].includes(job.status))return
    verified=job.status==='verified'&&(job.delivery==='wifi_uploaded'||(pending.reused&&job.delivery==='already_cached'))?pending.pin:''
    pending=null;signal()
  }
  return {sync,begin,setting,delivery,forget,end:()=>{scope='';forget()},
    status:(w:Workspace)=>scope&&key(w)===scope?(pending?'pending':verified?'verified':'empty'):'empty',
    failed:(id:string)=>{if(pending?.id===id)forget()},
    subscribe:(fn:()=>void)=>{listeners.add(fn);return ()=>{listeners.delete(fn)}}}
}
export const ownerSession=createOwnerSession()
if(typeof window!=='undefined')window.addEventListener('pagehide',ownerSession.end)
