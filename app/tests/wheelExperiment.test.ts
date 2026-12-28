import test from 'node:test'
import assert from 'node:assert/strict'
import {compareEscape,tactics,type Scene} from '../src/wheelExperiment.ts'

const base:Scene={slope:11.4,margin:.25,patch:'firm',left:0,right:0}
test('a firm symmetric patch allows both turns and straight retreat',()=>{
  for(const t of tactics){
    const result=compareEscape(base,t)
    assert.equal(result.outcome,'Cleared')
    assert.ok(result.x<=-.75&&Math.cos(result.yaw*Math.PI/180)<-.95)
  }
})
test('independent packing changes wheel loss and mirrors the path',()=>{
  const a=compareEscape({...base,left:1},'Pivot left')
  const b=compareEscape({...base,right:1},'Pivot right')
  assert.ok(a.L.spin>a.R.spin)
  assert.equal(a.L.spin,b.R.spin)
  assert.equal(a.x,b.x)
  assert.equal(a.y,-b.y)
  assert.equal(a.yaw,-b.yaw)
})
test('grass, soft soil and chassis contact have distinct outcomes',()=>{
  const grass={...base,patch:'grass' as const}
  assert.equal(compareEscape(grass,'Back then left').outcome,'Cleared')
  assert.notEqual(compareEscape(grass,'Pivot left').outcome,'Cleared')
  const mud=compareEscape({...base,patch:'mud'},'Pivot right')
  assert.ok(mud.L.fill>0&&mud.R.fill>0&&Math.max(mud.L.rut,mud.R.rut)>0)
  for(const t of tactics){
    const hung=compareEscape({...base,patch:'hung'},t)
    assert.equal(hung.outcome,'No progress')
    assert.ok(hung.time<2&&hung.x===0&&hung.yaw===0)
    assert.equal(compareEscape({...base,margin:0},t).path.length,1)
  }
})
test('parameter sweep bounds motion and never calls a downhill slide an escape',()=>{
  for(const patch of ['firm','grass','mud','rut','hung'] as const)
    for(const left of [0,.5,1])for(const right of [0,.5,1])for(const slope of [0,11.4,16.5,25])for(const t of tactics){
      const r=compareEscape({...base,left,right,slope,patch},t)
      assert.ok(r.path.length<=301&&r.path.every(p=>p.every(Number.isFinite)))
      if(r.outcome==='Cleared')assert.ok(r.x<=-.75&&Math.abs(r.y)<=.35)
      for(const wheel of [r.L,r.R])assert.ok(wheel.fill>=0&&wheel.fill<=1&&wheel.rut>=0)
    }
})
