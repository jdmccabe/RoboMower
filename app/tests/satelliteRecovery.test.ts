import assert from 'node:assert/strict'
import {test} from 'node:test'
import {confirmPosition,defaultTrial,groundEstimate,recoveryHold,scenarios,simulateRecovery} from '../src/satelliteRecovery.ts'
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
    for(let d=100;d<=1000;d+=20){
      const r=run(scenario,'Home',d)
      assert.ok(r.attempts<=1&&r.elapsedMs<=60000&&r.marginMm>0,scenario)
      const expected=scenario==='known'||scenario==='brief'||(scenario==='clear'||scenario==='slip')&&d<=520
      assert.equal(r.completed,expected,scenario+' '+d)
      assert.equal(r.charging,expected,scenario+' '+d)
      if(r.completed)assert.ok(r.remainingPercent>8&&r.positionVerified&&(r.fixes===3||scenario==='known'))
    }
  }
  assert.throws(()=>run('clear','Home',NaN))
})

test('a coherent 17 cm bias fits wheel uncertainty but conflicts with independent travel',()=>{
  const r=run('bias')
  const obs=[6500,7000,7500].map(timeMs=>({timeMs,stopped:true,trusted:true,fix:{
    point:[70,0] as [number,number],headingDeg:90,positionErrorMm:30,headingErrorDeg:2,reliable:true,sameFrame:true}}))
  assert.ok(confirmPosition(r.track.last,obs,7500))
  const anchor={...obs[0].fix,point:[0,0] as [number,number]}
  const steps=Array.from({length:75},(_,i)=>{
    const v=i<20?200:i>=35&&i<60?-200:0
    return {endMs:100*(i+1),leftMmS:v,rightMmS:v,driverMmS:v,imuTurnDeg:0}
  })
  const bound=groundEstimate(anchor,steps)
  assert.ok(bound&&bound.minX<=-100&&bound.maxX>=-100)
  assert.equal(confirmPosition(r.track.last,obs,7500,bound),false)
  assert.equal(r.reason,'Fix conflicts with measured ground travel')
  for(const bad of [{imuTurnDeg:1},{driverMmS:null},{driverMmS:Infinity},{endMs:600}]){
    assert.equal(groundEstimate(anchor,[{...steps[0],...bad}]),null)
  }
})

test('recheck STOP and lift while retreating and before any objective handoff',()=>{
  for(const task of ['Home','Maintenance','Mow'] as const){
    const stop=run('lateStop',task),lift=run('lateLift',task)
    assert.equal(stop.reverseMm,60)
    assert.equal(lift.reverseMm,500)
    assert.match(stop.reason,/STOP active/)
    assert.match(lift.reason,/Lift active/)
    for(const r of [stop,lift,run('bias',task)])assert.ok(!r.positionVerified&&!r.charging&&!r.completed)
  }
})

test('a second outage or contradiction consumes the travelled leg and authorizes no further travel',()=>{
  assert.match(run('homePoor').reason,/insufficient fix accuracy/)
  for(const scenario of ['homeLost','homeBias','homePoor'] as const){
    const r=run(scenario)
    assert.equal(r.actualX,-500)
    assert.equal(r.elapsedMs,8500)
    assert.equal(r.attempts,1)
    assert.ok(!r.positionVerified&&!r.completed&&!r.charging)
  }
  for(const scenario of ['homeStop','homeObstacle','homeReserve'] as const){
    const r=run(scenario)
    assert.equal(r.actualX,-380)
    assert.equal(r.elapsedMs,8200)
    assert.ok(!r.completed&&!r.charging&&r.remainingPercent>5)
  }
  assert.match(run('homeReserve').reason,/reserve/)
  const ready={continuousHistory:true,ageMs:100,interlocked:false,bladeRpm:0,groundReference:true,rearClear:true,remainingWh:6}
  assert.equal(recoveryHold(ready,3000),null)
  assert.ok(recoveryHold(ready,30000))
  assert.ok(recoveryHold(ready,NaN))
})
