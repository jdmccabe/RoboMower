import assert from 'node:assert/strict'
import {test} from 'node:test'
import {simulateStationRecovery as run,stationCases,stationHold,type StationCase} from '../src/stationRecovery.ts'

test('only independently isolated or resolved signal loss permits one transit',()=>{
  for(const scenario of Object.keys(stationCases) as StationCase[]){
    const trial=run(scenario),wait=run(scenario,'wait')
    assert.equal(trial.completed,['isolated','restored','detour'].includes(scenario),scenario)
    assert.ok(trial.attempts<=1&&trial.ms<=60000&&trial.x<=trial.goal&&trial.goal<=10000)
    assert.equal(wait.attempts,0)
    assert.equal(wait.x,0)
    assert.equal(wait.completed,false)
    assert.equal(wait.ms,60000)
    if(trial.completed){
      assert.equal(trial.objective,'Maintenance')
      assert.equal(trial.attempts,1)
      assert.equal(trial.x,trial.goal)
      if(scenario!=='detour')assert.equal(trial.ms,scenario==='isolated'?49500:53000)
      assert.ok(trial.spentWh>0&&trial.spentWh<.42)
    }
  }
})

test('a short bend avoids the exclusion while budgeting both turns',()=>{
  assert.match(run('direct').reason,/exclusion/)
  const r=run('detour')
  assert.ok(r.completed&&r.x>9309&&r.ms>3000+r.x*5&&r.ms<=53000)
  const layout={area:{id:'lane',label:'lane',kind:'work_area',shape:'polygon',
    points:[[-1000,-1000],[12000,-1000],[12000,1000],[-1000,1000]]},
    features:[],dock:[0,30000],path:[[0,0],[9900,0]],headingDeg:180} satisfies import('../src/stationRecovery.ts').StationLayout
  assert.match(run('isolated','conditional',layout).reason,/time budget/)
  assert.throws(()=>run('isolated','conditional',{...layout,path:[[0,0],[0,0]]}))
})

test('both observed failures stay held for separate reasons',()=>{
  assert.match(run('observed').reason,/Charger interface interrupted.*not isolated/)
  assert.match(run('unreliable').reason,/fixes/)
  for(const scenario of ['observed','unreliable','near','wire','home','mowing','low','blade',
    'stop','blocked','stale','reflected'] as const){
    assert.equal(run(scenario).attempts,0,scenario)
    assert.equal(run(scenario).x,0)
  }
  assert.match(run('near').reason,/dock/)
  assert.match(run('blocked').reason,/exclusion/)
})

test('the simulated route stops on new hazards and requires actual arrival confirmation',()=>{
  for(const scenario of ['lateStop','obstacle','drift','stalled','repeated'] as const){
    const r=run(scenario)
    assert.equal(r.attempts,1)
    assert.equal(r.x,3000,scenario)
    assert.equal(r.completed,false)
  }
  assert.equal(run('slow').x,5000)
  assert.match(run('slow').reason,/timeout/)
  assert.equal(run('arrival').x,9300)
  assert.equal(run('arrival').completed,false)
})

test('unknown, inconsistent, or reused evidence cannot start the simulation',()=>{
  const ok:Parameters<typeof stationHold>[0]={objective:'Maintenance',boundary:'virtual',fault:161,
    station:'dockOnly',priorAttempts:0,interlocksClear:true,bladeRpm:0,clearPath:true,remainingWh:8}
  assert.equal(stationHold(ok),null)
  for(const key of Object.keys(ok))assert.ok(stationHold({...ok,[key]:undefined}),key)
  for(const change of [{station:'unknown'},{station:'restored'},{station:'chargerInterruption'},
    {station:'chargerInterruption',fault:0},{fault:0},{fault:2},{fault:15},
    {boundary:'unknown'},{priorAttempts:1},{remainingWh:NaN},{remainingWh:Infinity}] as const){
    assert.ok(stationHold({...ok,...change}))
  }
})
