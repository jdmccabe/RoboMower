import type {MowerCommand} from './types'

export const commandStatuses:Record<MowerCommand['status'],string> = {
 preparing:'Checking',submitting:'Submitting',not_sent:'Not sent',accepted:'API accepted',uncertain:'Outcome unknown',rejected:'Rejected',
}
export const profileEditLabels={CreateProfile:'Copy mowing profile',RenameProfile:'Rename mowing profile',DeleteProfile:'Delete mowing profile'}
export type ProfileEditKind=keyof typeof profileEditLabels
export const isProfileEdit=(kind:string)=>Object.hasOwn(profileEditLabels,kind)

export type DisplayPreferences={units:'metric'|'imperial';time_format:'system'|'12'|'24';timezone:string;text_scale:1|1.15|1.3;reduced_motion:boolean;
 desktop_notifications:boolean;quiet_hours:boolean;quiet_start:string;quiet_end:string;fault_alerts:boolean;completion_alerts:boolean;charging_alerts:boolean;connection_alerts:boolean;satellite_alerts:boolean;firmware_alerts:boolean}
export const defaultPreferences:DisplayPreferences={units:'metric',time_format:'system',timezone:'system',text_scale:1,reduced_motion:false,
 desktop_notifications:false,quiet_hours:false,quiet_start:'22:00',quiet_end:'07:00',fault_alerts:true,completion_alerts:true,charging_alerts:false,connection_alerts:true,satellite_alerts:true,firmware_alerts:true}
function zone(p:DisplayPreferences){return p.timezone==='system'?undefined:p.timezone}
export function formatObserved(value:string|null|undefined,p:DisplayPreferences,timeOnly=false){
 if(!value)return 'Not reported';const date=new Date(value);if(!Number.isFinite(date.getTime()))return 'Invalid timestamp'
 return new Intl.DateTimeFormat(undefined,{...(timeOnly?{}:{year:'numeric',month:'short',day:'numeric'}),hour:'2-digit',minute:'2-digit',
  timeZone:zone(p),hourCycle:p.time_format==='24'?'h23':p.time_format==='12'?'h12':undefined}).format(date)
}
export function formatDistance(metres:number,p:Pick<DisplayPreferences,'units'>){
 if(!Number.isFinite(metres))return 'Unknown'
 if(p.units==='imperial'){const feet=metres/0.3048;return `${(Math.abs(feet)>=5280?feet/5280:feet).toLocaleString(undefined,{maximumFractionDigits:1})} ${Math.abs(feet)>=5280?'mi':'ft'}`}
 return `${(Math.abs(metres)>=1000?metres/1000:metres).toLocaleString(undefined,{maximumFractionDigits:1})} ${Math.abs(metres)>=1000?'km':'m'}`
}
export function inQuietHours(date:Date,p:DisplayPreferences){
 if(!p.quiet_hours)return false
 const parts=new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:zone(p)}).formatToParts(date)
 const now=Number(parts.find(v=>v.type==='hour')?.value)*60+Number(parts.find(v=>v.type==='minute')?.value)
 const minutes=(s:string)=>Number(s.slice(0,2))*60+Number(s.slice(3))
 const start=minutes(p.quiet_start),end=minutes(p.quiet_end)
 return start===end||start<end&&now>=start&&now<end||start>end&&(now>=start||now<end)
}
export function notificationAllowed(category:string,date:Date,p:DisplayPreferences){
 return p.desktop_notifications&&!inQuietHours(date,p)&&p[`${category}_alerts` as keyof DisplayPreferences]===true
}
