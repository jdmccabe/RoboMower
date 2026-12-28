import assert from 'node:assert/strict'
import {test} from 'node:test'
import type {MapFeature} from '../src/SiteMapView'
import {replayDeadReckoning,SYNTHETIC_REPLAY_MODEL} from '../src/deadReckoningReplay.ts'
import type {ReplayInput,ReplayStep} from '../src/deadReckoningReplay'

const area:MapFeature={id:'area',label:'Fixture',kind:'work_area',shape:'polygon',points:[[0,0],[12000,0],[12000,10000],[0,10000]]}
const steps=(seconds:number,left=400,right=400):ReplayStep[]=>Array.from({length:seconds*10},(_,index)=>({
  endMs:(index+1)*100,leftMmS:left,rightMmS:right,driverMmS:(left+right)/2,
}))
const base:ReplayInput={area,features:[area],anchor:{point:[6000,5000],headingDeg:90,positionErrorMm:30,headingErrorDeg:2},
  clearRadiusMm:8000,steps:steps(6),model:SYNTHETIC_REPLAY_MODEL}

test('the same motion stops sooner near the work boundary',()=>{
  const open=replayDeadReckoning(base)
  const edge=replayDeadReckoning({...base,anchor:{...base.anchor,point:[10000,5000]}})
  assert.equal(open.reason,'trace_complete')
  assert.equal(open.last.elapsedMs,6000)
  assert.ok(Math.abs(open.last.point[0]-8400)<.001)
  assert.equal(edge.reason,'work_area_clearance')
  assert.ok(edge.last.elapsedMs>0 && edge.last.elapsedMs<open.last.elapsedMs)
  assert.ok(edge.last.positionErrorMm>base.anchor.positionErrorMm)
  for (const p of edge.points) assert.ok(p.point[0]+p.stopRadiusMm<12000)
})

test('the swept stopping envelope stays clear of a mapped exclusion',()=>{
  const stay:MapFeature={...area,id:'island',kind:'stay_out',points:[[7650,4700],[7950,4700],[7950,5300],[7650,5300]]}
  const replay=replayDeadReckoning({...base,features:[area,stay]})
  assert.equal(replay.reason,'work_area_clearance')
  assert.ok(replay.last.elapsedMs>0 && replay.last.elapsedMs<4000)
  for (const p of replay.points) assert.ok(p.point[0]+p.stopRadiusMm<7650)
})

test('signed wheel speeds produce an arc and grow the heading uncertainty',()=>{
  const replay=replayDeadReckoning({...base,steps:steps(1,300,500)})
  assert.equal(replay.reason,'trace_complete')
  assert.ok(Math.abs(replay.last.point[0]-(6000+800*Math.sin(.5)))<.001)
  assert.ok(Math.abs(replay.last.point[1]-(5000+800*(1-Math.cos(.5))))<.001)
  assert.ok(Math.abs(replay.last.headingDeg-(90-.5*180/Math.PI))<.001)
  assert.ok(replay.last.headingErrorDeg>base.anchor.headingErrorDeg)
  assert.ok(replay.last.positionErrorMm>base.anchor.positionErrorMm)
})

test('reverse motion and an in-place turn use the signed wheel readings',()=>{
  const reverse=replayDeadReckoning({...base,steps:steps(1,-400,-400)})
  assert.deepEqual(reverse.last.point,[5600,5000])
  assert.equal(reverse.last.travelMm,400)
  const pivot=replayDeadReckoning({...base,steps:steps(1,-400,400)})
  assert.deepEqual(pivot.last.point,base.anchor.point)
  assert.equal(pivot.last.travelMm,0)
  assert.ok(Math.abs(pivot.last.headingDeg-(450-2*180/Math.PI))<.001)
  assert.ok(pivot.last.headingErrorDeg>reverse.last.headingErrorDeg)
})

test('unknown clearance, stale telemetry and inconsistent speeds stop before advancing',()=>{
  assert.equal(replayDeadReckoning({...base,clearRadiusMm:0}).reason,'clearance_unknown')
  assert.equal(replayDeadReckoning({...base,steps:[{...base.steps[0],endMs:1500}]}).reason,'telemetry_gap')
  assert.equal(replayDeadReckoning({...base,steps:[{...base.steps[0],rightMmS:null}]}).reason,'motion_unavailable')
  const slip=replayDeadReckoning({...base,steps:[{...base.steps[0],driverMmS:0}]})
  assert.equal(slip.reason,'inconsistent_motion')
  assert.equal(slip.last.elapsedMs,0)
  const short=replayDeadReckoning({...base,clearRadiusMm:1300})
  assert.equal(short.reason,'clearance_unknown')
  assert.ok(short.last.elapsedMs>0 && short.last.elapsedMs<6000)
})

test('time, distance and uncertainty limits keep the last accepted estimate',()=>{
  const duration=replayDeadReckoning({...base,model:{...base.model,maxElapsedMs:800}})
  assert.equal(duration.reason,'time_limit')
  assert.ok(duration.last.elapsedMs<=800)
  const distance=replayDeadReckoning({...base,model:{...base.model,maxDistanceMm:200}})
  assert.equal(distance.reason,'distance_limit')
  assert.ok(distance.last.travelMm<=200)
  const uncertainty=replayDeadReckoning({...base,model:{...base.model,maxPositionErrorMm:45}})
  assert.equal(uncertainty.reason,'uncertainty_limit')
  assert.ok(uncertainty.last.positionErrorMm<=45)
})

test('a restored fix is checked without replacing the estimated position',()=>{
  const fix={point:[6050,5000] as [number,number],headingDeg:90,positionErrorMm:15,headingErrorDeg:2,reliable:true,sameFrame:true}
  const matched=replayDeadReckoning({...base,steps:[{...base.steps[0],fix},base.steps[1]]})
  assert.equal(matched.reason,'fix_consistent')
  assert.deepEqual(matched.last.point,[6040,5000])
  assert.deepEqual(matched.fix?.point,fix.point)
  const contradicted=replayDeadReckoning({...base,steps:[{...base.steps[0],fix:{...fix,point:[6300,5000]}}]})
  assert.equal(contradicted.reason,'fix_inconsistent')
  assert.deepEqual(contradicted.last.point,[6040,5000])
})

test('clockwise inertial increments fuse with either wheel turn across north',()=>{
  const model={...base.model,imu:{maxResidualDegS:10,driftDegS:1}}
  for(const sign of [1,-1]){
    const motion=steps(1,300+sign*100,300-sign*100).map(s=>({...s,imuTurnDeg:sign*3}))
    const run=replayDeadReckoning({...base,model,anchor:{...base.anchor,headingDeg:0},steps:motion})
    assert.equal(run.reason,'trace_complete')
    const fused=(30+.5*180/Math.PI)/2
    assert.ok(Math.abs(run.last.headingDeg-(sign===1?fused:360-fused))<1e-6)
    assert.ok((run.last.point[0]-6000)*sign>0)
    assert.ok(run.last.point[1]>5000)
  }
  const check=(imuTurnDeg?:number)=>replayDeadReckoning({...base,model,steps:[{...base.steps[0],imuTurnDeg}]})
  assert.equal(check().reason,'motion_unavailable')
  assert.equal(check(NaN).reason,'motion_unavailable')
  assert.equal(check(3).reason,'heading_conflict')
  assert.equal(check(3).last.travelMm,0)
  assert.ok(check(.5).last.headingErrorDeg>check(0).last.headingErrorDeg)
})

test('accepted speed disagreement beyond expected slip grows both location and braking margins',()=>{
  const nominal=replayDeadReckoning({...base,steps:steps(1)})
  const slipping=replayDeadReckoning({...base,steps:steps(1).map(s=>({...s,driverMmS:300}))})
  assert.equal(slipping.reason,'trace_complete')
  assert.ok(slipping.last.positionErrorMm-nominal.last.positionErrorMm>=83.99)
  assert.ok(slipping.last.stopRadiusMm-nominal.last.stopRadiusMm>84)
})
