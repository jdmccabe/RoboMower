import {strict as assert} from 'node:assert'
import {test} from 'node:test'
import {mowerClock} from '../src/time.ts'

test('mower-local epoch fields do not shift through the PC timezone',()=>{
  assert.equal(mowerClock(Date.UTC(2026,10,2,23,30,45)),'2026-11-02 23:30:45')
  assert.equal(mowerClock(0),'Not reported')
  assert.equal(mowerClock(NaN),'Not reported')
})

// Vendor Message.time example and owner capture use seconds despite the schema prose.
test('message clocks accept observed seconds and documented milliseconds separately from planner fields',()=>{
  const ms=Date.UTC(2026,10,3,1,30,45)
  assert.equal(mowerClock(ms/1000,'message'),'2026-11-03 01:30:45')
  assert.equal(mowerClock(ms,'message'),'2026-11-03 01:30:45')
  assert.equal(mowerClock(ms),'2026-11-03 01:30:45')
  assert.equal(mowerClock(1724158848,'message'),'2024-08-20 13:00:48')
})
test('unknown message units remain explicit rather than silently becoming a 1970 date',()=>{
  assert.equal(mowerClock(1234,'message'),'Raw clock 1234 (unit unknown)')
  assert.equal(mowerClock(Infinity,'message'),'Not reported')
  assert.equal(mowerClock(8.64e15+1),'Not reported')
})
