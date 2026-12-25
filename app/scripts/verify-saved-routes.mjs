// Exercise the real saved yard in the PC simulator. Keep all map data local.
import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'

const browser=await chromium.launch({channel:'chrome',headless:true})
const page=await browser.newPage({viewport:{width:1440,height:980}}),errors=[]
page.setDefaultTimeout(185000)
page.on('pageerror',e=>errors.push(e.message))
await page.route('**/*',route=>{
  const url=new URL(route.request().url())
  if(url.origin==='http://127.0.0.1:8321'&&(!url.pathname.startsWith('/api/')||
      ['/api/simulation/yard','/api/simulation/run'].includes(url.pathname)))return route.continue()
  errors.push('Unexpected request')
  return route.abort()
})
try{
  const ready=page.waitForResponse(r=>r.url().endsWith('/simulation/yard'))
  await page.goto('http://127.0.0.1:8321/#/simulation')
  const yard=await (await ready).json()
  const areas=page.locator('form select').first()
  await areas.waitFor({timeout:12000})
  console.log('Saved installation loaded.')
  const total=await areas.locator('option').count()
  assert.ok(total>0&&total===yard.features.filter(f=>f.kind==='work_area').length)
  const compare=process.argv.includes('--compare')
  const traction=process.argv.includes('--traction')
  const detours=process.argv.includes('--detours')
  assert.ok([traction,compare,detours].filter(Boolean).length<=1)
  let moved=0,deferred=0
  let stalls=0,risks=0
  const patterns=compare||traction?['stripes','stripes','contours','contours','recorded']:['stripes','contours','recorded']
  for(let i=0;i<total;i++){
    await areas.selectOption({index:i})
    if(detours){
      for(const pattern of ['stripes','contours']){
        await page.locator('form select').nth(1).selectOption(pattern)
        await page.getByRole('combobox',{name:'Route',exact:true}).selectOption('fresh')
        const run=async(ground,enabled)=>{
          await page.getByLabel('Ground grip').selectOption(ground)
          await page.getByLabel('Automatic detours').setChecked(enabled)
          if(ground==='slick')await page.getByLabel(/Finish remaining grass/).check()
          const pending=page.waitForResponse(r=>r.url().endsWith('/simulation/run'))
          await page.locator('form button[type=submit]').click()
          const response=await pending
          assert.equal(response.status(),200)
          const result=await response.json()
          await page.getByRole('button',{name:'Run simulation'}).waitFor()
          assert.equal(await page.locator('[role=alert]').count(),0)
          if(enabled)await page.locator('[data-sim-detours]').waitFor({state:'attached'})
          return result
        }
        const original=await run('damp',false)
        const damp=await run('damp',true)
        const slick=await run('slick',true)
        for(const r of [original,damp,slick,slick.followup].filter(Boolean)){
          assert.ok(r.returned&&r.runs===1&&!r.traction.halt&&r.traction.peak_loss<.75)
          assert.equal(r.reachable_m2,original.reachable_m2)
          let [x,y]=yard.dock,now=0
          for(const [start,end,a,b,u,v,,speed,,flags] of r.trace){
            assert.ok(x===a&&y===b&&now<=start&&start<end)
            assert.equal(speed<0,!!(flags&1024))
            if(flags&1024)assert.ok((flags&16)&&!(flags&32)&&speed>=-150)
            x=u;y=v;now=end
          }
          assert.deepEqual([x,y,now],[...yard.dock,r.duration_ms])
        }
        assert.equal(original.missed_m2,0)
        assert.equal(damp.missed_m2,0)
        assert.equal(damp.cut_mm,original.cut_mm)
        assert.ok(damp.steep_turns<=original.steep_turns&&damp.unknown_turns<=original.unknown_turns)
        assert.ok(damp.turns<=original.turns&&damp.travel_mm<=original.travel_mm*1.01)
        moved+=original.steep_turns-damp.steep_turns
        if(slick.missed_m2){
          deferred++
          assert.ok(slick.detours.diversions>0&&slick.missed_m2<.02*original.reachable_m2)
          await page.locator('[data-deferred]').waitFor({state:'attached'})
          const next=slick.followup
          assert.equal(next.traction.ground,'damp')
          assert.equal(next.missed_m2,0)
          assert.ok(Math.abs(next.saved_m2+slick.missed_m2-original.reachable_m2)<1e-6)
          assert.ok(next.cut_mm<.03*original.cut_mm)
          await page.locator('tbody button').nth(1).click()
          await page.locator('.sim-play strong').filter({hasText:'second trip'}).waitFor()
        }else assert.equal(slick.followup,undefined)
        await page.getByRole('button',{name:'Finish',exact:true}).click()
        await page.getByText(/Finished · At charger · blade off/).waitFor()
        console.log({area:i,pattern,steep:[original.steep_turns,damp.steep_turns],diversions:slick.detours.diversions,
          leftAfterSlick:slick.missed_m2,finalMissed:slick.followup?.missed_m2??slick.missed_m2})
      }
      continue
    }
    let baseline
    const tests=traction&&i===0?[...patterns.slice(0,4),'stripes','recorded']:patterns
    for(const [j,pattern] of tests.entries()){
      const off=traction&&j<4&&j%2===0,slick=traction&&j===4
      let halt
      const original=compare&&j%2===0
      await page.locator('form select').nth(1).selectOption(pattern)
      if(pattern!=='recorded')await page.getByRole('combobox',{name:'Route',exact:true}).selectOption(original?'baseline':'fresh')
      if(pattern!=='recorded'){
        await page.getByLabel('Ground grip').selectOption(traction?(slick?'slick':'damp'):'ideal')
        if(traction)await page.getByLabel('Traction control').setChecked(!off)
        if(traction&&!off)await page.getByLabel('Automatic detours').uncheck()
      }
      const response=pattern==='recorded'?null:page.waitForResponse(r=>r.url().endsWith('/simulation/run'))
      await page.locator('form button[type=submit]').click()
      await page.waitForFunction(n=>document.querySelectorAll('tbody tr').length===n||document.querySelector('[role=alert]'),j+1)
      if(await page.locator('[role=alert]').count())throw Error(await page.locator('[role=alert]').innerText())
      if(response){
        const result=await (await response).json()
        const {trace,returned,runs,missed_m2,reachable_m2,repeated_m2,travel_mm,cut_mm,distance_mm,duration_ms,turns}=result
        assert.ok(runs===1&&reachable_m2>0&&travel_mm+cut_mm===distance_mm)
        if(traction){
          const g=result.traction
          halt=g.halt
          assert.equal(g.control,!off)
          assert.equal(g.ground,slick?'slick':'damp')
          assert.equal(returned,!halt)
          if(!off)assert.ok(g.peak_loss<.75,'Near-stall in protected motion')
          if(slick){
            assert.equal(halt?.reason,'hold')
            assert.ok(halt.lead_mm>=600&&halt.command===0)
          }else if(off){
            baseline=result
            if(halt){
              stalls++
              assert.equal(halt.reason,'spin')
              assert.equal(halt.phase,'pivot')
              assert.equal(halt.source,'measured')
              assert.ok(halt.slope>=10&&halt.load>=.999)
            }
          }else{
            assert.ok(returned&&missed_m2===0)
            assert.equal(baseline.reachable_m2,reachable_m2)
            assert.equal(g.spin_risk_pivots,baseline.traction.spin_risk_pivots)
            assert.equal(g.spin_risk_drives,0)
            assert.ok(g.limited_pivots>=g.spin_risk_pivots)
            risks+=g.steep_spin_risks
            // The controlled run follows the same course up to the baseline stop.
            const prefix=baseline.trace.length-(baseline.traction.halt?1:0)
            for(let k=0;k<prefix;k++)assert.deepEqual(trace[k].slice(2,7),baseline.trace[k].slice(2,7))
          }
          if(halt){
            assert.ok(missed_m2>0&&trace.at(-1)[9]&16)
            assert.deepEqual(trace.at(-1).slice(2,6),[halt.x,halt.y,halt.x,halt.y])
          }
          if(halt||g.hotspots.length){
            assert.ok(await page.locator('[data-grip]').count()>0)
            await page.getByRole('button',{name:halt?/Show stop/:/Show highest demand/}).click()
            assert.equal(+await page.locator('input[type=range]').inputValue(),(halt??g.hotspots[0]).time+1)
            await page.getByRole('button',{name:'Reset'}).click()
          }
          console.log({ground:g.ground,control:g.control,stop:halt?.reason??'none',steepRisks:g.steep_spin_risks,
            limited:g.limited_pivots,slipPivots:g.slip_pivots,slipDrives:g.slip_drives,slip_ms:g.slip_ms})
        }
        if(!halt)assert.ok(returned&&repeated_m2>0&&missed_m2===0&&travel_mm>0&&cut_mm>0&&turns>0)
        let [x,y]=yard.dock,now=0
        for(const [start,end,a,b,u,v,,,,flags] of trace){
          assert.ok(x===a&&y===b&&now<=start&&start<end)
          assert.ok(!(flags&(32|128))||flags&16)
          x=u;y=v;now=end
        }
        assert.equal(now,duration_ms)
        if(!halt)assert.ok(x===yard.dock[0]&&y===yard.dock[1])
        if(original)baseline=result
        else if(compare){
          assert.equal(baseline.reachable_m2,reachable_m2)
          for(const key of ['turns','turn_tenths','repeated_m2','distance_mm','travel_mm','duration_ms']){
            assert.ok(result[key]<baseline[key],key+' did not improve')
          }
          assert.ok(result.steep_turns<baseline.steep_turns||(result.steep_turns===0&&baseline.steep_turns===0))
          assert.ok(result.unknown_turns<=baseline.unknown_turns)
        }
        console.log({area:i,pattern,original,legs:trace.length,missed_m2,turns,distance_mm,duration_ms,
          steep:result.steep_turns,unknown:result.unknown_turns,travel_mm,repeated_m2,
          traceDigest:createHash('sha256').update(JSON.stringify(trace)).digest('hex').slice(0,16)})
      }
      await page.getByLabel('Playback speed').selectOption('3600')
      await page.getByRole('button',{name:'Play',exact:true}).click()
      await page.waitForFunction(()=>+document.querySelector('input[type=range]').value>0)
      await page.getByRole('button',{name:'Finish'}).click()
      if(halt){
        await page.getByText(halt.reason==='spin'?/Wheel spin · blade off/:/Held before hazard · blade off/).waitFor()
      }else if(response){
        await page.getByText(/Finished · At charger · blade off/).waitFor()
        for(const mode of ['cut','travel','home']){
          assert.ok(await page.locator('[data-sim-progress="'+mode+'"] path').evaluateAll(
            elements=>elements.some(p=>p.getAttribute('d').includes('L'))))
        }
      }
      await page.getByLabel('Simulation layer').selectOption('visits')
      await page.locator('[data-sim-age]').first().waitFor({state:'attached'})
      await page.getByRole('button',{name:'Reset'}).click()
      assert.equal(await page.locator('input[type=range]').inputValue(),'0')
    }
  }
  if(traction){
    console.log({stalls,risks,protectedTrips:total*2})
    assert.ok(stalls>0&&risks>=stalls,'Reference yard must challenge the controller')
  }
  if(detours)assert.ok(moved>0&&deferred>0,'Reference yard must exercise alternatives and deferrals')
  assert.deepEqual(errors,[])
  console.log('Saved yard browser checks passed across',total,'areas.')
}finally{await browser.close()}
