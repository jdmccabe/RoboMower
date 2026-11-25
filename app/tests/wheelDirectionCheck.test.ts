import assert from 'node:assert/strict'
import {test} from 'node:test'
import {checkWheelDirection,compareWheelSigns} from '../src/wheelDirectionCheck.ts'
import type {SavedMotionWindow} from '../src/wheelDirectionCheck'

const forward:SavedMotionWindow={
  id:'test/0',sample_index:0,started_at:'2026-11-10T18:00:00.000Z',speed_read_span_ms:35,
  anchor:{point:[5000,5000],headingDeg:90,positionErrorMm:10,headingErrorDeg:1},
  step:{endMs:300,leftMmS:400,rightMmS:400,driverMmS:400,
    fix:{point:[5120,5000],headingDeg:90,positionErrorMm:10,headingErrorDeg:1,reliable:true,sameFrame:true}},
}

test('checks forward travel and clockwise turning across north',()=>{
  const turn:SavedMotionWindow={...forward,anchor:{...forward.anchor,headingDeg:350},
    step:{...forward.step,leftMmS:600,rightMmS:200,
      fix:{...forward.step.fix!,point:[5000,5120],headingDeg:10}}}
  const check=checkWheelDirection(turn)
  assert.deepEqual(check.observed,{travel:1,turn:1})
  assert.deepEqual(check.predicted,{travel:1,turn:1})
  assert.deepEqual(check.agreement,{travel:'agrees',turn:'agrees'})
})

test('requires displacement and heading changes outside reported uncertainty',()=>{
  const close:SavedMotionWindow={...forward,step:{...forward.step,
    fix:{...forward.step.fix!,point:[5010,5000],headingDeg:91}}}
  assert.deepEqual(checkWheelDirection(close).agreement,{travel:'unclear',turn:'unclear'})
  const sideways:SavedMotionWindow={...forward,anchor:{...forward.anchor,headingDeg:0,headingErrorDeg:8,positionErrorMm:1},
    step:{...forward.step,fix:{...forward.step.fix!,point:[5200,5010],headingDeg:0,headingErrorDeg:8,positionErrorMm:1}}}
  assert.equal(checkWheelDirection(sideways).observed.travel,0)
})

test('leaves short-arc and near-zero wheel interpretations unresolved',()=>{
  const wrapped:SavedMotionWindow={...forward,step:{...forward.step,fix:{...forward.step.fix!,headingDeg:269}}}
  assert.deepEqual(checkWheelDirection(wrapped).observed,{travel:0,turn:0})
  const slow:SavedMotionWindow={...forward,step:{...forward.step,leftMmS:19,rightMmS:20}}
  assert.deepEqual(checkWheelDirection(slow).predicted,{travel:0,turn:0})
  const otherFrame:SavedMotionWindow={...forward,step:{...forward.step,fix:{...forward.step.fix!,sameFrame:false}}}
  assert.deepEqual(checkWheelDirection(otherFrame).agreement,{travel:'unclear',turn:'unclear'})
})

test('compares all four sign choices and excludes overlapping receipt windows',()=>{
  const reverse:SavedMotionWindow={...forward,id:'reverse/0',started_at:'2026-11-10T18:00:01.000Z',
    step:{...forward.step,leftMmS:-400,rightMmS:-400,driverMmS:-400}}
  const overlap:SavedMotionWindow={...forward,id:'overlap/0',started_at:'2026-11-10T18:00:00.200Z'}
  const result=compareWheelSigns([forward,reverse,overlap])
  assert.equal(result.comparedWindows,1)
  assert.equal(result.excludedWindows,2)
  assert.deepEqual(result.conventions.map(row=>[row.id,row.travel]),[
    ['reported',{agrees:0,conflicts:1,unclear:0}],
    ['left-inverted',{agrees:0,conflicts:0,unclear:1}],
    ['right-inverted',{agrees:0,conflicts:0,unclear:1}],
    ['both-inverted',{agrees:1,conflicts:0,unclear:0}],
  ])
  assert.ok(result.conventions.every(row=>row.turn.unclear===1))
})
