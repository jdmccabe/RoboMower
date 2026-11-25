export type ReplayStatus={state:string;activity:string;inactive_reason:string;error_code:number|null;error_confirmable:boolean|null;area_alias:string|null}
export type ReplayObservation={observed_at:string;source_timestamp:number|null;connected:boolean|null;battery_percent:number|null;status:ReplayStatus;areas:{alias:string|null;progress:number|null}[]}
export type DiagnosticPayload={schema_version:1;created_at:string;source:'cloud'|'demo';mower_alias:string;model_family:string;observations:ReplayObservation[];
 events:{id:string;observed_at:string;kind:string;data:Record<string,unknown>}[];commands:{id:string;created_at:string;kind:string;status:string;http_status:number|null}[];
 messages:{code:number|null;time:number|null;severity:string}[];redaction:Record<string,string>;limits:Record<string,number|boolean>}
const MAX_FILE=4*1024*1024
function require(value:unknown,message='The diagnostic file has unsupported fields or values.'):asserts value{if(!value)throw new Error(message)}
function object(value:unknown,keys:string[],exact=true):asserts value is Record<string,unknown>{require(value!==null&&typeof value==='object'&&!Array.isArray(value));const names=Object.keys(value);require(names.every(k=>keys.includes(k))&&(!exact||names.length===keys.length))}
const text=(v:unknown,max=80)=>typeof v==='string'&&v.length<=max
const date=(v:unknown)=>text(v,64)&&/(?:Z|[+-][0-9]{2}:[0-9]{2})$/.test(v as string)&&Number.isFinite(Date.parse(v as string))
const numeric=(v:unknown,max=1e18)=>v===null||typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=max
const bool=(v:unknown)=>v===null||typeof v==='boolean'
const alias=(v:unknown)=>v===null||typeof v==='string'&&/^area-[1-9][0-9]{0,5}$/.test(v)
function list(value:unknown,max:number):asserts value is unknown[]{require(Array.isArray(value)&&value.length<=max)}
function status(value:unknown){object(value,['state','activity','inactive_reason','error_code','error_confirmable','area_alias']);require(['state','activity','inactive_reason'].every(k=>text(value[k])&&/^[A-Z][A-Z0-9_]*$/.test(value[k] as string)));require(numeric(value.error_code,0xffffffff)&&bool(value.error_confirmable)&&alias(value.area_alias))}

export async function parseDiagnosticFile(contents:string):Promise<DiagnosticPayload>{
 require(new TextEncoder().encode(contents).byteLength<=MAX_FILE,'Choose a diagnostic file no larger than 4 MiB.')
 let envelope:unknown;try{envelope=JSON.parse(contents)}catch{throw new Error('This is not a valid diagnostic JSON file.')}
 object(envelope,['format','payload_json','sha256']);require(envelope.format==='robomower-diagnostic-v1'&&typeof envelope.payload_json==='string'&&typeof envelope.sha256==='string'&&/^[0-9a-f]{64}$/.test(envelope.sha256),'Choose a RoboMower diagnostic export, version 1.')
 const bytes=new TextEncoder().encode(envelope.payload_json);require(bytes.length<=2*1024*1024,'The diagnostic payload exceeds 2 MiB.')
 const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(v=>v.toString(16).padStart(2,'0')).join('')
 require(digest===envelope.sha256,'The diagnostic checksum does not match. The previous replay was retained.')
 let p:unknown;try{p=JSON.parse(envelope.payload_json)}catch{throw new Error('The diagnostic payload is not valid JSON.')}
 object(p,['schema_version','created_at','source','mower_alias','model_family','observations','events','commands','messages','redaction','limits'])
 require(p.schema_version===1&&date(p.created_at)&&['cloud','demo'].includes(p.source as string)&&p.mower_alias==='mower-1'&&text(p.model_family))
 list(p.observations,500);let previous=-Infinity
 for(const row of p.observations){object(row,['observed_at','source_timestamp','connected','battery_percent','status','areas']);require(date(row.observed_at)&&numeric(row.source_timestamp)&&bool(row.connected)&&numeric(row.battery_percent,100));const at=Date.parse(row.observed_at as string);require(at>=previous,'Observation timestamps are not ordered.');previous=at;status(row.status);list(row.areas,100);for(const area of row.areas){object(area,['alias','progress']);require(alias(area.alias)&&numeric(area.progress,100))}}
 list(p.events,200)
 for(const event of p.events){object(event,['id','observed_at','kind','data']);require(text(event.id)&&date(event.observed_at)&&text(event.kind));object(event.data,['error_code','previous_error','seconds','duration_seconds','across_gap','online','first_observed','from','previous','current','area_alias'],false);for(const [key,value] of Object.entries(event.data)){if(['previous','current'].includes(key))status(value);else if(['first_observed','from'].includes(key))require(date(value));else if(['across_gap','online'].includes(key))require(typeof value==='boolean');else if(key==='area_alias')require(alias(value));else require(numeric(value))}}
 list(p.commands,100);for(const command of p.commands){object(command,['id','created_at','kind','status','http_status']);require(text(command.id)&&date(command.created_at)&&text(command.kind)&&text(command.status)&&numeric(command.http_status,599))}
 list(p.messages,100);for(const message of p.messages){object(message,['code','time','severity']);require(numeric(message.code,0xffffffff)&&numeric(message.time)&&text(message.severity))}
 object(p.redaction,['identifiers','coordinates','free_text','credentials','timestamps']);require(Object.values(p.redaction).every(v=>text(v,160)))
 object(p.limits,['observations','events','commands','messages','observations_truncated','events_truncated','commands_truncated','messages_truncated']);require(Object.entries(p.limits).every(([k,v])=>k.endsWith('_truncated')?typeof v==='boolean':typeof v==='number'&&Number.isInteger(v)&&v>0&&v<=500))
 return p as unknown as DiagnosticPayload
}
