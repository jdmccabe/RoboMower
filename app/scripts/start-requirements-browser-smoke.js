/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage()
  const errors=[],unexpected=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),old=new Date(Date.now()-3600000).toISOString()
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_start_requirements:{configured:true,busy:false}}
  const rows=[
    {id:'physical_stop',group:'STOP',label:'Physical STOP input',value:null,display:null,read_at:null,availability:'restricted'},
    {id:'software_stop',group:'STOP',label:'Software STOP',value:true,display:'Active',read_at:old,availability:'reported'},
    {id:'wheel_latch',group:'Start gates',label:'Wheel two-action latch',value:true,display:'Active',read_at:old,availability:'reported'},
    {id:'lift',group:'Safety inputs',label:'Lift input',value:true,display:'Active',read_at:old,availability:'reported'},
  ]
  const fields=[{id:'lifted',label:'Lift reported',value:true},{id:'stopButtonActive',label:'STOP active',value:false}]
  const initial={status:'ready',mower_id:'fixture',main_version:'40.16_Main-App-P21NA_112.3',
    freshness:'stale',fresh_for_ms:0,capture:{started_at:old,finished_at:old,sha256:'a'.repeat(64)},rows,
    reason_groups:[{id:'blade',label:'Blade start gate',allowed:false,known:true,read_at:old,gate_read_at:old,
      active:[fields[0]],fields}]}
  let report=initial,reads=0,phone=false
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the start-requirements fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/fault-catalogue',route=>route.fulfill({json:{scope:'Fixture',messages:[],counts:{},dashboard_manual_states:[]}}))
    await check.route('**/api/start-requirements?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')unexpected.push('wrong selected mower')
      return route.fulfill({json:report})
    })
    await check.route('**/api/start-requirements/read',route=>{
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid capture request')
      reads++
      if(reads===2)return route.fulfill({status:502,json:{detail:'The nearby read failed. The previous report was retained.'}})
      report={...initial,freshness:'recent',fresh_for_ms:90000,capture:{...initial.capture,started_at:now,finished_at:now}}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/recovery`,{waitUntil:'domcontentloaded'})
    await check.getByRole('heading',{name:'Recovery',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'Native start requirements',exact:true})
    await panel.waitFor().catch(()=>{throw new Error(errors[0]??'Recovery has no native start-requirements panel')})
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.getByText('Service access required',{exact:true}).filter({visible:true}).waitFor()
    const gate=panel.getByRole('region',{name:'Blade start gate',exact:true})
    await gate.getByText('Closed',{exact:true}).waitFor()
    await gate.getByText('Lift reported',{exact:true}).filter({visible:true}).waitFor()
    if(reads)throw new Error('Opening Recovery started a nearby capture')
    const button=panel.getByRole('button',{name:'Read nearby start requirements',exact:true})
    await button.click()
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await button.click()
    await panel.getByRole('alert').getByText(/previous report was retained/).waitFor()
    await gate.getByText('Lift reported',{exact:true}).filter({visible:true}).waitFor()
    await gate.getByText('All reported reasons',{exact:true}).click()
    await gate.getByText('STOP active',{exact:true}).waitFor()
    await gate.getByText('Inactive',{exact:true}).waitFor()

    phone=true
    report={...report,fresh_for_ms:2000}
    await check.setViewportSize({width:390,height:844})
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await button.count())throw new Error('The phone offered the PC nearby reader')
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/start-requirements-20261110-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('The phone recovery view overflowed')
    if(reads!==2||unexpected.length||errors.length)throw new Error('Unexpected native reads, commands or browser errors')
    return {scope:'Isolated browser with simulated native reports',cachedOpen:true,rawStopUnavailable:true,
      gateReasonsVisible:true,failedReadRetainedSample:true,explicitReads:reads,noMowerCommands:true,
      phoneCachedOnly:true,freshnessExpires:true,mobileOverflow:false}
  }finally{await check.close()}
}
