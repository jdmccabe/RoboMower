import assert from 'node:assert/strict'
import {test} from 'node:test'
import {exceptionDeadline,localMinute,scheduledWindow} from '../src/scheduleException.ts'

test('uses an unambiguous local deadline and rejects expired or excessive intervals',()=>{
  const saved=process.env.TZ
  process.env.TZ='America/Chicago'
  try {
    const now=Date.parse('2026-11-10T20:00:00Z')
    assert.equal(localMinute(now),'2026-11-10T14:00')
    assert.equal(exceptionDeadline('2026-11-10T15:00',now)?.toISOString(),'2026-11-10T21:00:00.000Z')
    assert.equal(exceptionDeadline('2026-11-10T14:00',now),null)
    assert.equal(exceptionDeadline('2027-01-01T00:00',now),null)
    assert.equal(exceptionDeadline('2026-02-30T14:00',now),null)
    assert.equal(exceptionDeadline('2026-11-10T15:00Z',now),null)
  } finally {
    if (saved===undefined) delete process.env.TZ
    else process.env.TZ=saved
  }
})

test('rejects missing or repeated clock minutes across daylight saving changes',()=>{
  const saved=process.env.TZ
  process.env.TZ='America/Chicago'
  try {
    assert.equal(exceptionDeadline('2026-03-08T02:30',Date.parse('2026-03-08T06:00:00Z')),null)
    const now=Date.parse('2026-11-01T05:00:00Z')
    assert.equal(exceptionDeadline('2026-11-01T01:30',now),null)
    assert.equal(exceptionDeadline('2026-11-01T02:30',now)?.toISOString(),'2026-11-01T08:30:00.000Z')
  } finally {
    if (saved===undefined) delete process.env.TZ
    else process.env.TZ=saved
  }
})

test('keeps a future event in UTC and bounds its window independently of its lead time',()=>{
  const saved=process.env.TZ
  process.env.TZ='America/Chicago'
  try {
    const now=Date.parse('2026-11-10T20:00:00Z')
    assert.deepEqual(scheduledWindow('2027-02-03T16:00','2027-02-03T18:00',now),{
      start_at:'2027-02-03T22:00:00.000Z',end_at:'2027-02-04T00:00:00.000Z',
    })
    assert.equal(scheduledWindow('2026-11-10T14:00','2026-11-10T15:00',now),null)
    assert.equal(scheduledWindow('2027-11-11T16:00','2027-11-11T18:00',now),null)
    assert.equal(scheduledWindow('2027-02-03T16:00','2027-04-03T18:00',now),null)
    assert.equal(scheduledWindow('2027-02-03T16:00','2027-02-03T16:00',now),null)
    assert.equal(scheduledWindow('2027-03-14T02:15','2027-03-14T05:00',now),null)
  } finally {
    if (saved===undefined) delete process.env.TZ
    else process.env.TZ=saved
  }
})
