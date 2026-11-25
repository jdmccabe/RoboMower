import assert from 'node:assert/strict'
import {test} from 'node:test'
import {estimateMowingTime,recordedMowingProgress,suggestWeeklyWindows} from '../src/mowingTime.ts'
import type {Snapshot} from '../src/types'
import {WEEKDAYS} from '../src/calendar.ts'
import type {CalendarWindow} from '../src/calendar'

const base=Date.parse('2026-11-10T10:00:00Z'),minute=60_000
const sample=(minutes:number,progress:number):Snapshot=>({
  source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Automower 440 iQ'},
  observed_at:new Date(base+minutes*minute+1000).toISOString(),source_timestamp:base+minutes*minute,
  connected:true,battery_percent:80,
  status:{state:'IN_OPERATION',activity:'MOWING',inactive_reason:null,error_code:0,error_confirmable:null,work_area_id:7},
  capabilities:{workAreas:true},positions:[],calendar:{tasks:[]},statistics:{},settings:{},planner:{},note:'Fixture',
  work_areas:[{workAreaId:7,name:'Fixture lawn',type:'SYSTEMATIC',enabled:true,progress,orientation:900}],
})
const window=(start:number,duration:number,day:typeof WEEKDAYS[number],workAreaId=7)=>({
  start,duration,workAreaId,...Object.fromEntries(WEEKDAYS.map(value=>[value,value===day])),
}) as CalendarWindow

test('measures distinct contiguous mowing reports without bridging another area, a gap or a repeated timestamp',()=>{
  const selected=sample(10,30)
  const rows=[sample(0,20),sample(2,22),sample(4,24),sample(6,26),sample(8,28),sample(10,30)]
  const repeated={...rows[3],observed_at:new Date(base+7*minute).toISOString()}
  const other=sample(12,32)
  other.status.work_area_id=8
  const stale={...sample(40,90),observed_at:new Date(base+50*minute).toISOString()}
  const evidence=recordedMowingProgress([...rows.slice(0,4),repeated,...rows.slice(4),other,sample(20,70),stale].reverse(),selected,7,base+51*minute)
  assert.equal(evidence.pairs,5)
  assert.equal(evidence.mowingMinutes,10)
  assert.equal(evidence.progressPoints,10)
})

test('uses a full-pass estimate for recurring time and keeps the reported remaining pass separate',()=>{
  const result=estimateMowingTime({model:'Husqvarna Automower 440 iQ',pattern:'systematic',areaM2:1000,progress:30,
    passesPerWeek:2,measuredMinutes:null,evidence:{pairs:5,mowingMinutes:10,progressPoints:10}})
  assert.ok(result.status==='ready')
  assert.equal(result.basis,'observed')
  assert.equal(result.operatingMinutes,140)
  assert.equal(result.remainingMinutes,98)
  assert.equal(result.weeklyMinutes,280)
})

test('requires a usable measurement for systematic mowing and uses the exact iQ capacity for irregular mowing',()=>{
  const input={model:'440 iQ',pattern:'systematic' as const,areaM2:4046.8564224,progress:25,passesPerWeek:1,
    measuredMinutes:null,evidence:{pairs:0,mowingMinutes:0,progressPoints:0}}
  assert.equal(estimateMowingTime(input).status,'needs_measurement')
  const measured=estimateMowingTime({...input,measuredMinutes:180})
  assert.ok(measured.status==='ready')
  assert.equal(measured.weeklyMinutes,180)
  assert.equal(measured.remainingMinutes,135)
  assert.equal(estimateMowingTime({...input,areaM2:null,measuredMinutes:180}).status,'ready')
  const irregular=estimateMowingTime({...input,pattern:'irregular'})
  assert.ok(irregular.status==='ready')
  assert.equal(irregular.weeklyMinutes,10080)
  assert.equal(irregular.remainingMinutes,null)
  assert.equal(estimateMowingTime({...input,pattern:'irregular',areaM2:null}).status,'needs_area')
  assert.equal(estimateMowingTime({...input,pattern:'irregular',model:'Automower 440'}).status,'needs_measurement')
})

test('credits only unshared existing minutes and avoids midnight and week-boundary conflicts',()=>{
  const draft=[window(1410,60,'sunday')]
  const other=window(0,45,'monday',8)
  const result=suggestWeeklyWindows({draft,reported:{tasks:[...draft,other]},areaId:7,
    from:0,through:120,days:['monday'],requiredMinutes:90})
  assert.ok(result.status==='ready')
  assert.equal(result.scheduledMinutes,30)
  assert.equal(result.overlapMinutes,30)
  assert.equal(result.missingMinutes,0)
  assert.deepEqual(result.additions,[window(45,60,'monday')])
})

test('spreads additions across chosen days and leaves time unavailable when the calendar cannot be checked',()=>{
  const options={draft:[],reported:{tasks:[]},areaId:7,from:480,through:540,days:['monday','wednesday'] as const,requiredMinutes:90}
  const result=suggestWeeklyWindows(options)
  assert.ok(result.status==='ready')
  assert.deepEqual(result.additions,[{...window(480,45,'monday'),wednesday:true}])
  assert.equal(result.missingMinutes,0)
  assert.equal(suggestWeeklyWindows({...options,reported:{}}).status,'calendar_unavailable')
  const constrained=suggestWeeklyWindows({...options,requiredMinutes:200})
  assert.ok(constrained.status==='ready')
  assert.equal(constrained.missingMinutes,80)
})
