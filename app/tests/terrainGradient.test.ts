import test from 'node:test'
import assert from 'node:assert/strict'
import {terrainGradient} from '../src/terrainGradient.ts'

test('white at level, black at 45-degree low side, proportional contrast',()=>{
  assert.equal(terrainGradient(0,0,1000)?.low,255)
  assert.equal(terrainGradient(45,0,1000)?.low,0)
  assert.equal(terrainGradient(22.5,0,1000)?.low,128)
  assert.equal(terrainGradient(46,0,1000),null)
})
test('gradient runs uphill to downhill in native east/north coordinates',()=>{
  const north=terrainGradient(10,0,1000)!.direction!
  assert.deepEqual(north,{x1:500,y1:0,x2:500,y2:1000})
  const east=terrainGradient(10,90,1000)!.direction!
  assert.ok(Math.abs(east.x1)<1e-9&&Math.abs(east.x2-1000)<1e-9)
  const southwest=terrainGradient(10,225,1000)!.direction!
  assert.ok(Math.abs(southwest.x1-1000)<1e-9&&Math.abs(southwest.y1-1000)<1e-9)
  assert.ok(Math.abs(southwest.x2)<1e-9&&Math.abs(southwest.y2)<1e-9)
})
test('missing direction is never replaced with an invented bearing',()=>{
  assert.equal(terrainGradient(10,null,1000)?.direction,null)
  assert.equal(terrainGradient(null,0,1000),null)
})
