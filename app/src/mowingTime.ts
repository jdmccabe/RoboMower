import {WEEKDAYS} from './calendar.ts'
import type {CalendarWindow,Weekday} from './calendar'
import type {Snapshot,WorkArea} from './types'

const minuteMs=60_000,dayMinutes=1440,weekMinutes=7*dayMinutes
const gapMs=3*minuteMs,lookbackMs=14*dayMinutes*minuteMs
const acreM2=4046.8564224
const maxWindows=64
const areaSettings=['name','type','cuttingHeight','orientation','orientationShift','currentOrientation','overlap','lastTimeCompleted','lastTimeAbandoned'] as const
export const CAPACITY_SOURCE='https://www.husqvarna.com/us/robotic-lawn-mowers/automower-440-iq/?article=970727601'
export const CAPACITY_GUIDANCE='https://www.husqvarna.com/us/support/articles/understanding-the-work-area-capacity-and-maximum-cutting-time-of-your-automower-robotic-lawn-mower-ka-01508/'
export type MowingPattern = 'systematic'|'irregular'
export type ProgressEvidence = {pairs:number;mowingMinutes:number;progressPoints:number}
type ProgressSample = {received:number;reported:number;progress:number}

export function capacityForModel(model:string) {
  const normalized=model.toLowerCase().replaceAll('®','').trim().replace(/\s+/g,' ')
  return /^(?:husqvarna )?(?:automower )?440 *iq$/.test(normalized)?{
    irregularM2:acreM2,systematicM2:2*acreM2,activeMinutes:dayMinutes,typicalMowMinutes:138,typicalChargeMinutes:54,
  }:null
}

export function reportedProgress(value:unknown) {
  return typeof value==='number' && Number.isInteger(value) && value>=0 && value<=100?value:null
}

function uniqueArea(areas:WorkArea[],id:number) {
  const matches=areas.filter(area=>area.workAreaId===id)
  return matches.length===1?matches[0]:null
}

function progressSample(row:Snapshot,selected:Snapshot,area:WorkArea,now:number):ProgressSample|null {
  if (row.source!=='cloud' || row.mower.id!==selected.mower.id || row.mower.model!==selected.mower.model || row.connected!==true ||
      row.status.activity!=='MOWING' || row.status.work_area_id!==area.workAreaId || (row.status.error_code??0)>0) return null
  const current=uniqueArea(row.work_areas,area.workAreaId)
  if (!current || areaSettings.some(key=>current[key]!==area[key])) return null
  const progress=reportedProgress(current.progress),received=Date.parse(row.observed_at),reported=row.source_timestamp
  if (progress===null || reported===null || !Number.isSafeInteger(reported) || reported<=0 || !Number.isFinite(received) ||
      received<now-lookbackMs || received>now+1000 || received-reported< -1000 || received-reported>gapMs) return null
  return {received,reported,progress}
}

export function recordedMowingProgress(newestFirst:Snapshot[],selected:Snapshot,areaId:number,now:number):ProgressEvidence {
  const area=uniqueArea(selected.work_areas,areaId)
  let pairs=0,mowingMs=0,progressPoints=0,previous:ProgressSample|null=null
  if (selected.source==='cloud' && area?.type==='SYSTEMATIC') {
    for (const row of newestFirst.slice(0,100).reverse()) {
      const next=progressSample(row,selected,area,now)
      if (next && previous) {
        const elapsed=next.reported-previous.reported,receiptGap=next.received-previous.received
        const increase=next.progress-previous.progress
        if (increase<0) {pairs=0;mowingMs=0;progressPoints=0}
        if (elapsed===0 && increase===0 && receiptGap>=0) continue
        if (elapsed>0 && elapsed<=gapMs && receiptGap>0 && receiptGap<=gapMs && increase>=0) {
          pairs++;mowingMs+=elapsed;progressPoints+=increase
        }
      }
      previous=next
    }
  }
  return {pairs,mowingMinutes:mowingMs/minuteMs,progressPoints}
}

type EstimateInput = {model:string;pattern:MowingPattern|null;areaM2:number|null;progress:number|null;
  passesPerWeek:number;measuredMinutes:number|null;evidence:ProgressEvidence}

export function estimateMowingTime({model,pattern,areaM2,progress,passesPerWeek,measuredMinutes,evidence}:EstimateInput) {
  if (!pattern) return {status:'needs_pattern'} as const
  if (pattern==='systematic' && (!Number.isInteger(passesPerWeek) || passesPerWeek<1 || passesPerWeek>14)) {
    return {status:'invalid_passes'} as const
  }
  if (measuredMinutes!==null && (!Number.isFinite(measuredMinutes) || measuredMinutes<1 || measuredMinutes>(pattern==='systematic'?weekMinutes:dayMinutes))) {
    return {status:'invalid_measurement'} as const
  }
  const capacity=capacityForModel(model)
  let minutes=measuredMinutes,basis:'measured'|'observed'|'capacity'='measured'
  if (minutes===null && capacity) {
    if (pattern==='irregular') {
      if (areaM2===null || !Number.isFinite(areaM2) || areaM2<=0 || areaM2>1_000_000) return {status:'needs_area'} as const
      minutes=areaM2/capacity.irregularM2*capacity.activeMinutes
      basis='capacity'
    } else if (evidence.pairs>=3 && evidence.mowingMinutes>=10 && evidence.progressPoints>=5) {
      minutes=evidence.mowingMinutes*100/evidence.progressPoints*(capacity.typicalMowMinutes+capacity.typicalChargeMinutes)/capacity.typicalMowMinutes
      basis='observed'
    }
  }
  if (minutes===null) return {status:'needs_measurement'} as const
  const operatingMinutes=Math.ceil(minutes)
  const current=reportedProgress(progress)
  return {status:'ready',basis,operatingMinutes,weeklyMinutes:operatingMinutes*(pattern==='systematic'?passesPerWeek:7),
    remainingMinutes:pattern==='systematic' && current!==null?Math.ceil(minutes*(100-current)/100):null} as const
}

function validWindow(value:unknown):value is CalendarWindow {
  if (!value || typeof value!=='object' || Array.isArray(value)) return false
  const task=value as CalendarWindow
  return Number.isInteger(task.start) && task.start>=0 && task.start<dayMinutes && Number.isInteger(task.duration) &&
    task.duration>=1 && task.duration<=dayMinutes && WEEKDAYS.every(day=>typeof task[day]==='boolean') &&
    (task.workAreaId===undefined || Number.isInteger(task.workAreaId) && task.workAreaId>=0)
}

function reserve(mask:Uint8Array,tasks:CalendarWindow[]) {
  for (const task of tasks) WEEKDAYS.forEach((day,index)=>{
    if (!task[day]) return
    const start=index*dayMinutes+task.start,end=start+task.duration
    mask.fill(1,start,Math.min(weekMinutes,end))
    if (end>weekMinutes) mask.fill(1,0,end-weekMinutes)
  })
}

type WeeklyInput = {draft:CalendarWindow[];reported:unknown;areaId:number|null;from:number;through:number;days:readonly Weekday[];requiredMinutes:number}
type Span = {start:number;minutes:number}

export function suggestWeeklyWindows({draft,reported,areaId,from,through,days,requiredMinutes}:WeeklyInput) {
  if (!days.length || ![from,through].every(value=>Number.isInteger(value)&&value>=0&&value<dayMinutes) || from===through) {
    return {status:'needs_availability'} as const
  }
  if (!draft.every(validWindow) || draft.length>maxWindows) return {status:'invalid_draft'} as const
  const other=new Uint8Array(weekMinutes),existing=new Uint8Array(weekMinutes)
  if (areaId!==null) {
    const raw=Array.isArray(reported) && reported.length?reported:
      reported && typeof reported==='object' && 'tasks' in reported?reported.tasks:null
    if (!Array.isArray(raw) || raw.length>512 || !raw.every(validWindow)) return {status:'calendar_unavailable'} as const
    reserve(other,raw.filter(task=>task.workAreaId!==areaId))
  }
  reserve(existing,draft)
  let scheduledMinutes=0,overlapMinutes=0
  for (let position=0;position<weekMinutes;position++) {
    if (!existing[position]) continue
    if (other[position]) overlapMinutes++
    else scheduledMinutes++
  }
  const needed=Math.max(0,requiredMinutes-scheduledMinutes)
  const length=(through-from+dayMinutes)%dayMinutes
  const openings=WEEKDAYS.flatMap((day,index)=>{
    if (!days.includes(day)) return []
    const spans:Span[]=[],start=index*dayMinutes+from,stop=start+length
    let open=start
    for (let minute=start;minute<stop;minute++) {
      const position=minute%weekMinutes
      if (!other[position] && !existing[position]) continue
      if (minute>open) spans.push({start:open,minutes:minute-open})
      open=minute+1
    }
    if (stop>open) spans.push({start:open,minutes:stop-open})
    return [{spans,available:spans.reduce((sum,span)=>sum+span.minutes,0),target:0}]
  })
  let remaining=needed
  const byCapacity=[...openings].sort((a,b)=>a.available-b.available)
  byCapacity.forEach((entry,index)=>{
    entry.target=Math.min(entry.available,Math.ceil(remaining/(byCapacity.length-index)))
    remaining-=entry.target
  })
  const additions=new Map<string,CalendarWindow>()
  let addedMinutes=0
  for (const {spans,target} of openings) {
    let want=target
    for (const span of spans) {
      if (!want) break
      const position=span.start%weekMinutes,start=position%dayMinutes,duration=Math.min(want,span.minutes)
      const day=WEEKDAYS[Math.floor(position/dayMinutes)],key=`${start}:${duration}`
      let task=additions.get(key)
      if (!task) {
        if (draft.length+additions.size>=maxWindows) continue
        task={start,duration,...Object.fromEntries(WEEKDAYS.map(value=>[value,false])),...(areaId===null?{}:{workAreaId:areaId})} as CalendarWindow
        additions.set(key,task)
      }
      if (task[day]) continue
      task[day]=true
      addedMinutes+=duration
      want-=duration
    }
  }
  return {status:'ready',additions:[...additions.values()],scheduledMinutes,overlapMinutes,addedMinutes,missingMinutes:needed-addedMinutes} as const
}
