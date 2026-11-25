import assert from 'node:assert/strict'
import {test} from 'node:test'
import {fitBounds, zoomCamera} from '../src/mapGeometry.ts'

test('fit includes the complete installation, including negative-coordinate paths', () => {
  const bounds: [number,number,number,number] = [-100,-25,200,150]
  const c = fitBounds(bounds)
  assert.ok(c.x < bounds[0] && c.y < bounds[1])
  assert.ok(c.x + c.width > bounds[2] && c.y + c.height > bounds[3])
})
test('zoom keeps the camera center fixed', () => {
  const c = fitBounds([-10,-20,30,50])
  const z = zoomCamera(c,.7)
  assert.equal(z.x + z.width/2, c.x + c.width/2)
  assert.equal(z.y + z.height/2, c.y + c.height/2)
  assert.ok(z.width < c.width)
})

test('mouse-wheel zoom keeps the map point under the pointer fixed, including negative and zero coordinates',()=>{
  const camera={x:-200,y:-100,width:600,height:400}
  for(const anchor of [[-50,0],[0,0],[300,200]] as [number,number][]) {
    const z=zoomCamera(camera,.72,anchor)
    assert.ok(Math.abs((anchor[0]-z.x)/z.width-(anchor[0]-camera.x)/camera.width)<1e-12)
    assert.ok(Math.abs((anchor[1]-z.y)/z.height-(anchor[1]-camera.y)/camera.height)<1e-12)
  }
})
test('a single-axis extent still produces a usable view box', () => {
  const c = fitBounds([0,0,0,10])
  assert.ok(c.width > 0 && c.height > 10)
})
import {projectPoint, includePoints} from '../src/mapGeometry.ts'

test('location markers retain zero coordinates and SVG letterboxing after resize',()=>{
  const camera={x:0,y:0,width:100,height:100}
  assert.deepEqual(projectPoint([0,0],camera,300,200),{x:50,y:200})
  assert.deepEqual(projectPoint([50,50],camera,300,200),{x:150,y:100})
  assert.deepEqual(projectPoint([50,50],camera,200,400),{x:100,y:200})
  assert.deepEqual(projectPoint([10,20],{x:10,y:20,width:100,height:100},200,200),{x:0,y:200})
  assert.deepEqual(includePoints([10,10,100,100],[[0,0],[110,120]]),[0,0,110,120])
})

test('north projects up and east projects right in landscape and portrait maps',()=>{
  const camera={x:-100,y:-200,width:400,height:600}
  for(const [width,height] of [[900,660],[390,660]]) {
    const origin=projectPoint([0,0],camera,width,height)
    const north=projectPoint([0,100],camera,width,height)
    const east=projectPoint([100,0],camera,width,height)
    assert.equal(north.x,origin.x)
    assert.ok(north.y<origin.y)
    assert.ok(east.x>origin.x)
    assert.equal(east.y,origin.y)
    const southwest=projectPoint([camera.x,camera.y],camera,width,height)
    const northeast=projectPoint([camera.x+camera.width,camera.y+camera.height],camera,width,height)
    assert.ok(Math.abs(southwest.y+northeast.y-height)<1e-10)
    assert.ok(Math.abs(southwest.x+northeast.x-width)<1e-10)
  }
})
