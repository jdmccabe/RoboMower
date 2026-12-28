import assert from 'node:assert/strict'
import {test} from 'node:test'
import {confirmPosition,defaultTrial,recoveryHold,scenarios,simulateRecovery} from '../src/satelliteRecovery.ts'
import type {Observation,Scenario,Objective} from '../src/satelliteRecovery'

const run=(scenario:Scenario,objective:Objective='Home',depthMm=400)=>simulateRecovery({scenario,objective,depthMm})
test('a short retreat restores positioning and finishes Home with simulated charge',()=>{
  const r=run('clear'),wait=simulateRecovery(defaultTrial,'wait')
  assert.equal(r.reverseMm,500)
  assert.equal(r.attempts,1)
  assert.equal(r.untrustedMs,7500)
  assert.equal(r.elapsedMs,17000)
  assert.equal(r.fixes,3)
  assert.ok(r.positionVerified&&r.charging&&r.completed)
  assert.equal(r.actualX,-3000)
  assert.equal(r.track.last.point[0],-100)
  assert.ok(r.marginMm>0&&r.errorMm!==null&&r.errorMm<=r.track.last.positionErrorMm)
  assert.equal(wait.reason,'Still searching')
  assert.equal(wait.untrustedMs,60000)
  assert.ok(!wait.positionVerified&&!wait.completed&&wait.reverseMm===0)
  assert.ok(r.spentWh>0&&r.spentWh<wait.spentWh)
  const slip=run('slip')
  assert.ok(slip.charging&&Math.abs(slip.reverseMm-480)<.01&&slip.errorMm!==null&&Math.abs(slip.errorMm-22)<.01)
})

test('avoid a known shadow or wait out a brief loss before reversing',()=>{
  assert.equal(run('known').untrustedMs,0)
  assert.equal(run('known').attempts,0)
  assert.equal(run('known').charging,true)
  assert.equal(run('brief').attempts,0)
  assert.equal(run('brief').fixes,3)
  assert.equal(run('brief').charging,true)
  for(const objective of ['Maintenance','Mow'] as const){
    const r=run('clear',objective)
    assert.ok(r.positionVerified&&!r.completed&&!r.charging)
    assert.equal(r.reason,'Ready to resume '+objective)
  }
  const dock=run('noCharge')
  assert.equal(dock.reason,'Charge unconfirmed')
  assert.ok(dock.positionVerified&&!dock.charging&&!dock.completed)
})

test('unsafe approach, uncertain history, reserve and sensor failures suppress the retreat',()=>{
  for(const scenario of ['restart','stale','edge','exclusion','stop','blade','noReference','slow','low','blocked','reflection'] as const){
    const r=run(scenario)
    assert.equal(r.attempts,0,scenario)
    assert.ok(!r.positionVerified&&!r.charging,scenario)
  }
  assert.match(run('slow').reason,/telemetry_gap/)
  const ok={continuousHistory:true,ageMs:3000,interlocked:false,bladeRpm:0,groundReference:true,rearClear:true,remainingWh:15}
  assert.equal(recoveryHold(ok),null)
  for(const field of [{remainingWh:NaN},{bladeRpm:null},{ageMs:Infinity},{ageMs:-1}]){
    assert.ok(recoveryHold({...ok,...field}))
  }
})

test('stop at first contradiction and never accept inferred progress as a fix',()=>{
  assert.match(run('spin').reason,/inconsistent_motion/)
  assert.match(run('yaw').reason,/heading_conflict/)
  assert.equal(run('gap').reverseMm,60)
  assert.equal(run('lateBlock').reverseMm,60)
  const blind=run('blindSpin')
  assert.equal(blind.reverseMm,0)
  assert.ok(Math.abs(blind.actualX-blind.track.last.point[0])>blind.track.last.positionErrorMm)
  for(const scenario of ['spin','blindSpin','yaw','gap','lateBlock','lost','falseReturn'] as const){
    const r=run(scenario)
    assert.ok(r.attempts===1&&!r.positionVerified&&!r.completed&&r.fixes===0,scenario)
  }
})

test('three fresh independent timestamps, stopped state and mutually compatible fixes are required',()=>{
  const pose={headingDeg:359,point:[0,0] as [number,number],positionErrorMm:200,headingErrorDeg:10}
  const obs:Observation[]=[500,1000,1500].map(timeMs=>({timeMs,stopped:true,trusted:true,
    fix:{...pose,positionErrorMm:30,headingDeg:1,headingErrorDeg:2,sameFrame:true,reliable:true}}))
  const check=(changes:Partial<Observation>)=>confirmPosition(pose,[obs[0],{...obs[1],...changes},obs[2]],1500)
  assert.equal(check({}),true)
  assert.equal(confirmPosition(pose,obs.slice(1),1500),false)
  assert.equal(confirmPosition(pose,obs,1800),false)
  assert.equal(confirmPosition(pose,obs,1499),false)
  for(const changes of [{stopped:false},{trusted:false},{timeMs:500},{timeMs:800}])assert.equal(check(changes),false)
  const fix=obs[1].fix
  for(const f of [{...fix,reliable:false},{...fix,sameFrame:false},{...fix,headingDeg:7},{...fix,positionErrorMm:90},
    {...fix,point:[100,0] as [number,number]}])assert.equal(check({fix:f}),false)
})

test('depth sweep rejects overlong retreats before starting and preserves all safety holds',()=>{
  for(let d=100;d<=1000;d+=20){
    const r=run('clear','Home',d)
    assert.equal(r.completed,d<=520,String(d))
    if(!r.completed)assert.equal(r.attempts,0)
  }
  for(const scenario of Object.keys(scenarios) as Scenario[]){
    for(const d of [100,400,520,540,1000]){
      const r=run(scenario,'Home',d)
      assert.ok(r.attempts<=1&&r.elapsedMs<=60000&&r.marginMm>0,scenario)
      if(!['clear','known','brief','slip'].includes(scenario))assert.ok(!r.completed,scenario)
      if(r.completed)assert.ok(r.charging&&r.positionVerified&&(r.fixes===3||scenario==='known'))
    }
  }
  assert.throws(()=>run('clear','Home',NaN))
})
