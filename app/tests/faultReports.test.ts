import {strict as assert} from 'node:assert'
import {test} from 'node:test'
import {detourFaultCells,faultCells,mowerClockDay,selectFaultReports} from '../src/faultReports.ts'
import type {FaultReport} from '../src/faultReports.ts'
const report=(id:string,point:[number,number]|null,time=Date.UTC(2026,10,3,1)/1000):FaultReport=>({id,point,time,code:93,category:'position',severity:'ERROR',location:point?'reported_gps':'not_reported',off_map:false,duration_seconds:null})
test('density counts unique located reports and retains zero/negative coordinates',()=>{
 const a=report('a',[0,0]),b=report('b',[1000,1000]),c=report('c',[-1,-1]),unknown=report('d',null)
 const cells=faultCells([a,a,b,c,unknown],5000)
 assert.equal(cells.length,2);assert.equal(cells.find(c=>c.x===0)?.count,2);assert.equal(cells.find(c=>c.x<0)?.x,-5000)
 assert.equal(cells.reduce((n,c)=>n+c.count,0),3)
})
test('fault-date filters preserve the mower-clock calendar and unknown durations',()=>{
 const first=report('a',[0,0]),second=report('b',[0,0],Date.UTC(2026,10,4,1)/1000)
 assert.equal(mowerClockDay(first.time),'2026-11-03')
 assert.equal(mowerClockDay(first.time*1000),'2026-11-03')
 assert.equal(mowerClockDay(1234),'')
 assert.deepEqual(selectFaultReports([first,second],['position'],'2026-11-03','2026-11-03'),[first])
 assert.equal(first.duration_seconds,null)
})

test('detours use filtered on-map trapped and chassis collision reports once each',()=>{
 const trapped={...report('trapped',[100,100]),code:9,category:'trapped'}
 const collision={...report('collision',[200,300]),code:148,category:'collision'}
 const rows=[trapped,trapped,collision,{...trapped,id:'off-map',point:[7000,5000] as [number,number],off_map:true},
  {...trapped,id:'conflict',point:[6000,6000] as [number,number],location:'conflicting_reports'},
  {...collision,id:'unlocated',point:null,location:'not_reported'},
  {...trapped,id:'outside-date',point:[6000,6000] as [number,number],time:Date.UTC(2026,10,4)/1000},
  {...trapped,id:'dock',point:[8000,5000] as [number,number],category:'dock',code:16},report('search',[8000,8000])]
 const selected=selectFaultReports(rows,['trapped','collision','position','dock'],'2026-11-03','2026-11-03')
 assert.deepEqual(detourFaultCells(selected,5000),[{key:'0:0',x:0,y:0,count:2}])
 assert.deepEqual(detourFaultCells(selectFaultReports(rows,['collision'],'',''),5000),[{key:'0:0',x:0,y:0,count:1}])
})
