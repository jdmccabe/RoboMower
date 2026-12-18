import test from 'node:test'
import assert from 'node:assert/strict'
import {phase,transit,docking,returning,cleanup,patternRuns,recordedTrial,sampleAt,trackPath,virtualVisits} from '../src/yardSimulation.ts'
import type {Leg,Yard} from '../src/yardSimulation.ts'
import type {MapFeature} from '../src/SiteMapView'

const area:MapFeature={id:'a',label:'A',kind:'work_area',shape:'polygon',points:[[-5000,-5000],[5000,-5000],[5000,5000],[-5000,5000]]}
const hole:MapFeature={id:'b',label:'B',kind:'stay_out',shape:'polygon',points:[[-1000,-1000],[1000,-1000],[1000,1000],[-1000,1000]]}
const yard:Yard={features:[area,hole],samples:6,tiles:[],cell_mm:1000,speed:250,revision:1,
  tracks:[[[-2000,0,0],[-1800,0,2000],[1200,0,4500],[1500,0,7000]],[[2100,0,0],[2500,0,2000]]]}

test('recording gaps and exclusion crossings never receive travel credit',()=>{
  const trial=recordedTrial(area,yard)
  assert.equal(trial.runs,3)
  assert.equal(trial.duration_ms,6500)
  assert.equal(trial.distance_mm,900)
  assert.equal(trackPath(trial.trace).split('M').length,4)
})

test('simulated time covers pivots, negative cells and run breaks',()=>{
  const trace:Leg[]=[[0,5000,-2000,200,-500,200,900,300,10,1],[6500,9000,-500,200,-500,1200,0,400,null,6],
    [9000,10000,6500,500,6600,500,900,100,null,7]]
  assert.equal(sampleAt(trace,5750).heading,45)
  assert.equal(sampleAt(trace,5750).speed,0)
  assert.equal(sampleAt(trace,7750).y,700)
  assert.equal(sampleAt(trace,9800).x,6580)
  assert.deepEqual(virtualVisits(trace,1000).map(t=>[t.x,t.y]),[[-2000,0],[-1000,0],[-1000,1000],[6000,0]])
})

test('one continuous trip has no false links between cutting strokes',()=>{
  const trace:Leg[]=[
    [0,1000,0,0,250,0,900,250,null,1|transit|docking],
    [1000,2000,250,0,500,0,900,250,null,0],
    [2000,3000,500,0,750,0,900,250,null,transit],
    [3000,4000,750,0,1000,0,900,250,null,cleanup],
    [7000,11000,1000,0,0,0,-900,250,null,transit|returning|docking]]
  assert.equal(trackPath(trace,5,'cut'),'M250 0L500 0M750 0L1000 0')
  assert.equal(trackPath(trace,5,'home'),'M1000 0L0 0')
  assert.equal(phase(sampleAt(trace,5500).flags),'Docking')
  assert.equal(sampleAt(trace,5500).speed,0)
  assert.equal(sampleAt(trace,11000).x,0)
  assert.equal(phase(trace[4][9],true),'At charger')
  assert.equal(virtualVisits(trace,250).find(c=>c.x===0)?.times.at(-1),11000)
})

test('both pattern planners respect an offset origin and keep paths outside the hole',()=>{
  for(const mode of ['stripes','contours'] as const){
    const {runs}=patternRuns(area,yard.features,mode,220,35)
    assert.ok(runs.length>1)
    for(const path of runs){
      if(mode==='contours')assert.deepEqual(path[0],path.at(-1))
      for(let i=1;i<path.length;i++){
        const [x,y]=path[i-1],[u,v]=path[i]
        for(let j=0;j<=20;j++){
          const radius=Math.max(Math.abs(x+(u-x)*j/20),Math.abs(y+(v-y)*j/20))
          assert.ok(radius>=1000&&radius<5000)
        }
      }
    }
  }
})