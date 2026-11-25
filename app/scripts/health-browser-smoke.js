/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),old=new Date(Date.now()-3600000).toISOString()
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_health:{configured:true,busy:false}}
  const rows=[
    {id:'charge',group:'Battery',label:'Charge level',value:45,display:'45 %',units:'%',read_at:old,availability:'reported'},
    {id:'health',group:'Battery',label:'Reported health',value:97,display:'97 %',units:'%',read_at:old,availability:'reported'},
    {id:'current',group:'Battery',label:'Current',value:-900,display:'-900 mA',units:'mA',read_at:old,availability:'reported'},
    {id:'battery_temperature',group:'Battery',label:'Battery temperature',value:-5,display:'-5 °C',units:'°C',read_at:old,availability:'reported'},
    {id:'orientation_sensor',group:'Sensors',label:'Orientation sensor',value:null,display:'Unavailable',units:'',read_at:null,availability:'unavailable'},
  ]
  const initial={status:'ready',mower_id:'fixture',main_version:'40.16_Main-App-P21NA_112.3',freshness:'stale',fresh_for_ms:0,
    capture:{started_at:old,finished_at:old,sha256:'a'.repeat(64)},rows}
  let report=initial,reads=0,phone=false
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the health fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/native-health?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')unexpected.push('wrong selected mower')
      return route.fulfill({json:report})
    })
    await check.route('**/api/native-health/read',route=>{
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid read')
      reads++
      if(reads===2)return route.fulfill({status:502,json:{detail:'The nearby read failed. The previous report was retained.'}})
      report={...initial,freshness:'recent',fresh_for_ms:90000,capture:{...initial.capture,started_at:now,finished_at:now},
        rows:initial.rows.map(row=>row.id==='health'&&reads===3?{...row,value:255,display:'Out of range (255 %)',availability:'out_of_range'}:row)}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/mower`,{waitUntil:'domcontentloaded'})
    await check.getByRole('heading',{name:'Mower & maintenance',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'Battery and subsystem health',exact:true})
    await panel.waitFor().catch(()=>{throw new Error(errors[0]??'Mower has no health panel')})
    for(const value of ['45 %','97 %','-900 mA','-5 °C','Unavailable','Last saved read'])
      await panel.getByText(value,{exact:true}).waitFor()
    if(reads)throw new Error('Opening Mower started a physical read')
    const button=panel.getByRole('button',{name:'Read nearby health',exact:true})
    await button.click()
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await button.click()
    await panel.getByRole('alert').getByText(/previous report was retained/).waitFor()
    await panel.getByText('-900 mA',{exact:true}).waitFor()
    await button.click()
    await panel.getByText('Out of range (255 %)',{exact:true}).waitFor()
    if(await panel.getByRole('link',{name:'View reported board versions',exact:true}).getAttribute('href')!=='#/firmware')
      throw new Error('Board versions are not linked')
    phone=true;report={...report,fresh_for_ms:2000}
    await check.setViewportSize({width:390,height:844})
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await button.count())throw new Error('The phone offered the PC physical reader')
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/health-20261110-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone health view overflowed')
    if(reads!==3||unexpected.length||errors.length)throw new Error('Unexpected physical reads, commands or browser errors')
    return {scope:'Isolated browser with simulated health reports',chargeAndHealthDistinct:true,signedReadingsVisible:true,
      unavailableVisible:true,rangeFailureVisible:true,failedReadRetainedSample:true,cachedOpen:true,explicitReads:reads,
      boardVersionsLinked:true,phoneCachedOnly:true,freshnessExpires:true,mobileOverflow:false,noMowerCommands:true}
  }finally{await check.close()}
}
