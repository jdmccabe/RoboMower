import test from 'node:test'
import assert from 'node:assert/strict'
import {borderRetreat,compareEscape,rockIncident,tactics,type Scene} from '../src/wheelExperiment.ts'

const base:Scene={slope:11.4,margin:.25,patch:'firm',left:0,right:0}
const border={...base,slope:2,angle:0,overrun:.305,uncertainty:.05,clearTrack:true,permittedMargin:.8,safetyClear:true}
test('the recorded excursion and an actual outside position never initiate a retreat',()=>{
  const recorded=borderRetreat({...border,...rockIncident})
  assert.equal(recorded.travel,0)
  assert.match(recorded.outcome,/position unbounded/)
  for(const permittedMargin of [null,NaN,Infinity,-.305,0,.55,.72,.775]){
    const r=borderRetreat({...border,permittedMargin})
    assert.match(r.outcome,/permitted route/)
    assert.equal(r.path.length,1)
  }
  assert.equal(borderRetreat({...border,safetyClear:false}).travel,0)
})
test('a verified interior grass edge allows a straight retreat inside the permitted area',()=>{
  const result=borderRetreat(border)
  assert.equal(result.outcome,'Inside · stop and verify position')
  assert.ok(Math.abs(result.travel-.45)<.001)
  assert.ok(result.path.every(([x,y],i)=>y===0&&(!i||x<result.path[i-1][0])))
  assert.ok(result.path.at(-1)![0]+.05+.1*result.travel<=-.05)
  assert.equal(borderRetreat({...border,patch:'hung'}).outcome,'No progress')
  assert.equal(borderRetreat({...border,angle:60}).outcome,'Retreat limit')
})
test('no speculative retreat with bad localization, a blocked track or the wrong heading',()=>{
  for(const delta of [{uncertainty:null},{uncertainty:.22},{clearTrack:false},{angle:90},{angle:-120}]){
    const r=borderRetreat({...border,...delta})
    assert.equal(r.travel,0)
    assert.equal(r.path.length,1)
    assert.match(r.outcome,/^Hold/)
  }
  assert.throws(()=>borderRetreat({...border,angle:NaN}))
  assert.throws(()=>borderRetreat({...border,uncertainty:-.1}))
})
test('no credit for reaching the edge without clearance across terrain cases',()=>{
  for(const patch of ['firm','mud','hung'] as const)for(const angle of [-70,-25,0,30,75])
    for(const overrun of [.1,.305,.55])for(const slope of [0,2,11,20])for(const left of [0,1]){
      const r=borderRetreat({...border,patch,angle,overrun,slope,left})
      assert.ok(r.seconds<=4.0001)
      if(r.outcome.startsWith('Inside')){
        assert.ok(r.path.at(-1)![0]+.05+.1*r.travel<=-.05)
        assert.ok(r.path.every(([x],i)=>!i||x<=r.path[i-1][0]+1e-6))
      }
    }
})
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
