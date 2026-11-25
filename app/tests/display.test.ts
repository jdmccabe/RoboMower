import {strict as assert} from 'node:assert'
import {test} from 'node:test'
import {defaultPreferences,formatDistance,formatObserved,inQuietHours,notificationAllowed} from '../src/display.ts'

test('quiet hours span midnight in the selected zone, with an exclusive end',()=>{
 const p={...defaultPreferences,timezone:'America/Chicago',quiet_hours:true,quiet_start:'22:00',quiet_end:'07:00'}
 assert.equal(inQuietHours(new Date('2026-11-03T04:00:00Z'),p),true)
 assert.equal(inQuietHours(new Date('2026-11-03T12:59:00Z'),p),true)
 assert.equal(inQuietHours(new Date('2026-11-03T13:00:00Z'),p),false)
 assert.equal(inQuietHours(new Date('2026-11-03T13:00:00Z'),{...p,quiet_start:'07:00'}),true)
 assert.equal(notificationAllowed('fault',new Date('2026-11-03T14:00:00Z'),{...p,desktop_notifications:true}),true)
 assert.equal(notificationAllowed('charging',new Date('2026-11-03T14:00:00Z'),{...p,desktop_notifications:true}),false)
})
test('display format changes do not rewrite stored timestamps or native mower clocks',()=>{
 const p={...defaultPreferences,timezone:'UTC',time_format:'24' as const}
 assert.match(formatObserved('2026-11-03T23:30:00Z',p),/23:30/)
 assert.match(formatObserved('2026-11-03T23:30:00Z',{...p,time_format:'12'}),/11:30/)
 assert.equal(formatDistance(0.3048,{units:'imperial'}),'1 ft')
 assert.equal(formatDistance(1500,{units:'metric'}),'1.5 km')
})
