import assert from 'node:assert/strict'
import {test} from 'node:test'
import {chartRuns} from '../src/telemetryChart.ts'
import type {ChartPoint} from '../src/telemetryChart.ts'

function point(x:number,value:number|null,quality:ChartPoint['quality']='recorded',break_before=false):ChartPoint {
  return {x,value,quality,break_before,detail:''}
}

test('chart runs split at missing, limited, duplicate and explicitly disconnected readings',()=>{
  const samples=[point(0,0),point(1,1),point(2,null,'missing'),point(3,3),point(4,4),
    point(5,5,'limited'),point(6,6),point(6,7),point(7,8),point(8,9,'recorded',true),point(9,10)]
  assert.deepEqual(chartRuns(samples),[[0,1],[3,4],[7,8],[9,10]])
})

test('a single real reading has no connecting path',()=>{
  assert.deepEqual(chartRuns([point(0,0)]),[])
})
