import {mowerClockDay as clockDay} from './time.ts'
export type FaultReport={id:string;code:number;category:string;time:number;severity:string;point:[number,number]|null;location:string;off_map:boolean;duration_seconds:null}
export type NativeFaultReport={id:string;code:number;category:string;point:[number,number]|null;first_received_at:string;last_received_at:string;source:'onboard_wifi';accuracy_mm:number|null}
export type FaultReports={status:'ready'|'needs_registration'|'not_connected';native_reports?:NativeFaultReport[];mower_id?:string;map_sha256?:string|null;registration_read_at?:string|null;categories:{id:string;label:string;codes:number[]}[];counts:Record<string,number>;reports:FaultReport[];unclassified_reports:number;unlocated_reports:number;off_map_reports:number;archived_messages:number;truncated:boolean;cell_size_mm:number;messages_read_at?:string|null;note:string}
export type FaultCell={key:string;x:number;y:number;count:number}
export const MAX_DETOUR_CELLS_PER_SOURCE=200
export const DETOUR_FAULT_CATEGORIES:readonly string[]=['trapped','collision']
export function mowerClockDay(time:number){return clockDay(time,'message')}
export function selectFaultReports(reports:FaultReport[],categories:string[],from:string,to:string){return reports.filter(r=>{if(!categories.includes(r.category))return false;const day=mowerClockDay(r.time);return (!from||!!day&&day>=from)&&(!to||!!day&&day<=to)})}
export function faultCells(reports:Pick<FaultReport,'id'|'point'>[],size:number):FaultCell[]{
 if(!Number.isFinite(size)||size<=0)return []
 const cells=new Map<string,FaultCell>(),seen=new Set<string>()
 for(const report of reports){if(seen.has(report.id)||!report.point)continue;seen.add(report.id);const [x,y]=report.point;if(!Number.isFinite(x)||!Number.isFinite(y))continue;const left=Math.floor(x/size)*size,top=Math.floor(y/size)*size,key=`${left}:${top}`,cell=cells.get(key);if(cell)cell.count++;else cells.set(key,{key,x:left,y:top,count:1})}
 return [...cells.values()]
}

export function detourFaultCells(reports:FaultReport[],size:number) {
 const usable=reports.filter(report=>DETOUR_FAULT_CATEGORIES.includes(report.category) &&
   report.location==='reported_gps' && report.off_map===false)
 return faultCells(usable,size)
}
