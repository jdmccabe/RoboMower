/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),old=new Date(Date.now()-3600000).toISOString()
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_settings:{configured:true,busy:false}}
  const setting=(id,label,value,display)=>({id,label,value,display,kind:typeof value==='boolean'?'boolean':'enum',
    availability:'reported',choices:[]})
  const groups=[
    {id:'headlights',label:'Headlights',available:true,availability_source:'flag',read_at:old,settings:[setting('lighting_scheme','Lighting schedule',0,'Always ON'),setting('error_flashing','Flash on error',true,'Enabled')]},
    {id:'automatic_timer',label:'Automatic timer',available:false,availability_source:'flag',read_at:old,settings:[setting('automatic_timer_enabled','Automatic timer',true,'Enabled'),setting('automatic_timer_sensitivity','Sensitivity',2,'Medium')]},
    {id:'spot_cutting',label:'Automatic spot cutting',available:true,availability_source:'flag',read_at:old,settings:[setting('spot_cutting_enabled','Automatic spot cutting',false,'Disabled'),setting('spot_cutting_sensitivity','Sensitivity',2,'Medium')]},
    {id:'eco',label:'Charging-station ECO',available:true,availability_source:'getter',read_at:old,settings:[setting('eco_mode','ECO mode',true,'Enabled')]},
    {id:'mower_house',label:'Mower-house configuration',available:true,availability_source:'getter',read_at:old,settings:[setting('mower_house','Mower-house configured',false,'No')]},
  ]
  const initial={status:'ready',mower_id:'fixture',main_version:'40.16_Main-App-P21NA_112.3',groups,
    freshness:'stale',fresh_for_ms:0,capture:{started_at:old,finished_at:old,sha256:'a'.repeat(64)}}
  let report=initial,reads=0,phone=false,firstCache
  let signalCache
  const cacheRequested=new Promise(resolve=>{signalCache=resolve})
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the native settings fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    let gets=0
    await check.route('**/api/native-settings?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')unexpected.push('wrong selected mower')
      gets++
      if(gets===1){firstCache=route;signalCache();return}
      return route.fulfill({json:report})
    })
    await check.route('**/api/native-settings/read',route=>{
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid read')
      reads++
      if(reads===2)return route.fulfill({status:502,json:{detail:'The nearby read failed. The previous report was retained.'}})
      report={...initial,freshness:'recent',fresh_for_ms:90000,capture:{...initial.capture,started_at:now,finished_at:now},
        groups:initial.groups.map(group=>group.id==='headlights'&&reads===3?{...group,settings:group.settings.map(field=>field.id==='lighting_scheme'?{...field,value:77,display:'Unknown code 77',availability:'unknown_code'}:field)}:group)}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/mower`,{waitUntil:'domcontentloaded'})
    await check.getByRole('heading',{name:'Mower & maintenance',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'Nearby mowing and accessory settings',exact:true})
    await panel.waitFor().catch(()=>{throw new Error(errors[0]??'Mower has no native settings panel')})
    await cacheRequested
    if(reads)throw new Error('Opening Mower started a physical read')
    const button=panel.getByRole('button',{name:'Read nearby settings',exact:true})
    await button.click()
    await panel.getByText('Recent read',{exact:true}).waitFor()
    const lateCache=check.waitForResponse(response=>new URL(response.url()).pathname==='/api/native-settings')
    await firstCache.fulfill({json:initial})
    await (await lateCache).finished()
    await check.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await panel.getByText('Always ON',{exact:true}).waitFor()
    const timer=panel.getByRole('region',{name:'Automatic timer',exact:true})
    await timer.getByText('Reports unavailable',{exact:true}).waitFor()
    await timer.getByText('Enabled',{exact:true}).waitFor()
    await button.click()
    await panel.getByRole('alert').getByText(/previous report was retained/).waitFor()
    await panel.getByText('Always ON',{exact:true}).waitFor()
    await button.click()
    await panel.getByText('Unknown code 77',{exact:true}).waitFor()
    phone=true;report={...report,fresh_for_ms:2000}
    await check.setViewportSize({width:390,height:844})
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await button.count())throw new Error('The phone offered the PC reader')
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/native-settings-20261110-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone settings view overflowed')
    if(reads!==3||unexpected.length||errors.length)throw new Error('Unexpected physical reads, commands or page errors')
    return {scope:'Isolated browser with simulated settings reports',cachedOpen:true,lateCachedResponseIgnored:true,
      zeroEnumVisible:true,unavailableStoredValuesLabelled:true,unknownEnumVisible:true,failedReadRetainedSample:true,
      phoneCachedOnly:true,freshnessExpires:true,explicitReads:reads,mobileOverflow:false,noSettingCommands:true}
  }finally{await check.close()}
}
