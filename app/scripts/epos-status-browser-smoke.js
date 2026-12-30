/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page, baseUrl) => {
  const check=await page.context().newPage()
  const errors=[]
  check.on('pageerror',error=>errors.push(error.message))
  const stamp=new Date().toISOString()
  const previous=new Date(Date.now()-7200000).toISOString()
  const sample={read_at:stamp,oldest_read_at:stamp,epos_available:true,epos_enabled:true,local_ready:true,
    local_reliable:false,local_accuracy_mm:null,gnss_ready:true,gnss_fix:'3d_fix',gps_satellites:18,
    gps_fix_at:stamp,gps_accuracy_mm:1070,rtk_solution:'float',rtk_satellites:10,
    cloud:{enabled:true,state:'wants_correction_data',connection:'connected',service_status:'no_connection_to_data_provider',signal_percent:null},
    reference:{installed_position_reported:true,available:true,channel:'rtcm_over_radio868',signal_percent:75}}
  const workspace={mode:'live',mowers:[{id:'fixture',name:'Fixture'}],recording:{active:false,count:0},
    nearby_locations:{configured:true,busy:false},snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
      connected:true,status:{inactive_reason:'SEARCHING_FOR_SATELLITES'},observed_at:previous,source_timestamp:Date.parse(previous),
      capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}}
  let phone=false,reads=0,cacheReads=0
  const unexpected=[]
  let cached={status:'ready',mower_id:'fixture',freshness:'stale',fresh_for_ms:0,observation:{...sample,read_at:previous,oldest_read_at:previous}}
  try {
    await check.route('**/api/**',route=>{
      const request=route.request(),path=new URL(request.url()).pathname
      if(request.method()!=='GET'&&path!=='/api/epos-status/read')unexpected.push(path)
      return route.fulfill({status:404,json:{detail:'This route is outside the EPOS fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:phone?{...workspace,access_role:'phone'}:workspace}))
    await check.route('**/api/epos-status',route=>{cacheReads++;return route.fulfill({json:cached})})
    await check.route('**/api/epos-status/read',route=>{
      reads++
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}'){
        unexpected.push('invalid EPOS read request')
      }
      if(reads===2)return route.fulfill({status:409,json:{detail:'The nearby read failed. The saved status was retained.'}})
      cached={status:'ready',mower_id:'fixture',freshness:'recent',fresh_for_ms:90000,observation:sample}
      return route.fulfill({json:cached})
    })
    await check.goto(`${baseUrl}/#/connections`,{waitUntil:'domcontentloaded'})
    await check.getByRole('region',{name:'Current connection',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'EPOS connection and corrections'})
    await panel.waitFor().catch(()=>{throw new Error(errors[0]??'Connections has no EPOS status panel')})
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.getByText('Historical evidence only',{exact:true}).waitFor()
    await panel.getByText(/Mower reported a GPS fix/).waitFor()
    await panel.getByText(/station link does not report/).waitFor()
    await panel.getByText(/Cloud provider connection failed/).waitFor()
    await panel.getByText('RTK float',{exact:true}).waitFor()
    await panel.getByText('No connection to data provider',{exact:true}).waitFor()
    await panel.getByText('75%',{exact:true}).waitFor()
    await panel.getByText(/Husqvarna reported a satellite search/).waitFor()
    await panel.getByText('Active correction source',{exact:true}).waitFor()
    if(await panel.getByText('Recent read',{exact:true}).count()||reads)throw new Error('Stale data was current or triggered a nearby read')
    const button=panel.getByRole('button',{name:'Read nearby EPOS status',exact:true})
    await button.click()
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await button.click()
    await panel.getByRole('alert').getByText(/saved status was retained/).waitFor()
    await panel.getByText('RTK float',{exact:true}).waitFor()
    await panel.getByText('Recent read',{exact:true}).waitFor()

    phone=true
    await check.setViewportSize({width:390,height:844})
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('RTK float',{exact:true}).waitFor()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await button.count()||await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)){
      throw new Error('Phone view offered a nearby read or overflowed')
    }
    await panel.screenshot({path:'test-results/epos-status-phone.png',animations:'disabled'})
    for(const [code,detail] of [[94,/Reference station communication disturbed/],
      [145,/No correction data available/],[161,/Charging station signal missing/]]){
      workspace.snapshot.status.error_code=code
      cached={...cached,observation:{...sample,gnss_fix:'no_fix',gps_satellites:0}}
      await check.reload({waitUntil:'domcontentloaded'})
      await panel.getByText(detail).waitFor()
      await panel.getByText(/No GPS fix and zero satellites used/).waitFor()
    }
    cached={...cached,fresh_for_ms:2000}
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent read',{exact:true}).waitFor()
    const readsBeforeExpiry=cacheReads
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    if(cacheReads!==readsBeforeExpiry)throw new Error('The freshness label did not age independently of cache polling')
    if(reads!==2||cacheReads<2||unexpected.length)throw new Error('Unexpected status or write traffic')
    return {scope:'Isolated browser with simulated status reads',staleLabel:true,cloudServiceFaultVisible:true,
      referenceSignalVisible:true,activeSourceNotInferred:true,explicitReads:reads,failedReadRetainedStatus:true,
      cachedReadExpiresWithoutPolling:true,phoneCachedOnly:true,mobileOverflow:false}
  } finally {await check.close()}
}
