import assert from 'node:assert/strict'
import { test } from 'node:test'
import { calendarTasks } from '../src/calendar.ts'

test('extracts per-area tasks from the actual cloud Calendar envelope', () => {
  const tasks = [
    {start: 0, duration: 480, monday: true, workAreaId: 11},
    {start: 480, duration: 60, tuesday: true, workAreaId: 22},
    {start: 600, duration: 120, sunday: true, workAreaId: 33},
  ]
  assert.deepEqual(calendarTasks({tasks}), tasks)
  assert.equal(calendarTasks({tasks})[0].start, 0)
})

test('keeps the example and previously recorded bare-array schedules readable', () => {
  const tasks = [{start: 480, duration: 420, friday: true}]
  assert.deepEqual(calendarTasks(tasks), tasks)
})

test('handles unavailable, malformed and empty schedules without inventing tasks', () => {
  for (const value of [undefined, null, {}, {tasks: null}, {tasks: 'unavailable'}, [], {tasks: []}]) {
    assert.deepEqual(calendarTasks(value), [])
  }
  assert.deepEqual(calendarTasks({tasks: [null, 7, [], 'invalid', {start: 0, duration: 1}]}), [{start: 0, duration: 1}])
})

test('does not mutate the original vendor observation', () => {
  const resource = Object.freeze({tasks: Object.freeze([Object.freeze({start: 0, duration: 1})])})
  assert.deepEqual(calendarTasks(resource), [{start: 0, duration: 1}])
})
