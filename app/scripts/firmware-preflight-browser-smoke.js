/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl,sample)=>{
  if(sample?.status!=='ready'||sample.gates?.length!==13||sample.image?.blocks_checked!==128)
    throw new Error('Provide the backend-generated simulated preflight report.')
  const check=await page.context().newPage(),errors=[],unexpected=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),old=new Date(Date.now()-3600000).toISOString()
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_firmware_preflight:{configured:true,busy:false}}
  const initial={...sample,mower_id:'fixture',freshness:'stale',fresh_for_ms:0,capture:{...sample.capture,started_at:old,finished_at:old}}
  let report=initial,reads=0,phone=false
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the firmware preflight fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-preflight?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')unexpected.push('wrong selected mower')
      return route.fulfill({json:report})
    })
    await check.route('**/api/firmware-preflight/read',route=>{
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid read')
      reads++
      if(reads===2)return route.fulfill({status:502,json:{detail:'The nearby check failed. The previous report was retained.'}})
      report={...initial,freshness:'recent',fresh_for_ms:90000,capture:{...initial.capture,started_at:now,finished_at:now}}
      if(reads===3)report={...report,compatibility:'blocked',image:{...report.image,status:'not_checked',matched:null,sha256:null,blocks_checked:0},
        gates:report.gates.map(row=>({...row,rechecked:false,...(row.id==='battery'?{value:24,before_value:24,display:'24 %',before_display:'24 %',passed:false}:{})}))}
      if(reads===4)report={...report,compatibility:'image_unrecognized',image:{...report.image,status:'unrecognized',matched:null,sha256:null}}
      if(reads===5)report={...report,compatibility:'state_changed',gates:report.gates.map(row=>row.id==='state'?{...row,value:5,display:'Paused',passed:false}:row)}
      if(reads===6)report={...report,image:{...report.image,matched:'diagnostic',sha256:report.packages[0].after_sha256}}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Firmware compatibility and power checks',exact:true})
    await panel.getByText('Last saved check',{exact:true}).waitFor()
    await panel.getByText('Owner-enabled baseline',{exact:true}).waitFor()
    await panel.getByText('25% (inclusive)',{exact:true}).waitFor()
    if(await panel.locator('tbody tr').count()!==13)throw new Error('Not all state checks were displayed')
    if(reads)throw new Error('Opening Firmware started a physical check')
    if(await panel.getByRole('button').count()!==1)throw new Error('An installation control was exposed')
    await panel.getByText(/does not authorize an installation/).waitFor()
    await panel.getByText('Verified local diagnostic and restore packages',{exact:true}).click()
    for(const pkg of report.packages)for(const [name,file] of Object.entries(pkg.files)){
      await panel.getByText(name,{exact:false}).waitFor();await panel.getByText(file.sha256,{exact:true}).waitFor()
    }
    await panel.screenshot({path:'private/test-workspaces/firmware-preflight-20261111-desktop.png',animations:'disabled'})
    const button=panel.getByRole('button',{name:'Check nearby firmware',exact:true})
    await button.click();await panel.getByText('Recent check',{exact:true}).waitFor()
    await button.click();await panel.getByRole('alert').getByText(/previous report was retained/).waitFor()
    await panel.getByText('Owner-enabled baseline',{exact:true}).waitFor()
    await button.click();await panel.getByText('Not checked',{exact:true}).waitFor()
    await panel.getByText(/initial checks failed/).waitFor()
    await panel.getByRole('cell',{name:'24 %',exact:true}).waitFor()
    await button.click();await panel.getByText('Unrecognized',{exact:true}).waitFor()
    await panel.getByText(/matches neither fixed project image/).waitFor()
    await button.click();await panel.getByRole('cell',{name:'Paused',exact:true}).waitFor()
    await panel.getByText(/state changed during image checking/).waitFor()
    await button.click();await panel.getByText('Diagnostic text patch',{exact:true}).first().waitFor()
    phone=true;report={...report,fresh_for_ms:2000}
    await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent check',{exact:true}).waitFor()
    await panel.getByText('Run a new check from the PC.',{exact:true}).waitFor()
    if(await panel.getByRole('button').count())throw new Error('Phone offered physical preflight or installation')
    await panel.getByText('Last saved check',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/firmware-preflight-20261111-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone preflight view overflowed')
    if(reads!==6||unexpected.length||errors.length)throw new Error('Unexpected reads, commands or browser errors')
    return {scope:'Backend-generated simulated report; all page requests intercepted',stateChecks:13,baselineMatch:true,
      diagnosticMatch:true,unknownImageVisible:true,changedStateVisible:true,battery25Inclusive:true,battery24Blocked:true,
      localPackageHashesVisible:true,cachedOpen:true,failedReadRetainedSample:true,explicitChecks:reads,
      installationControls:0,phoneCachedOnly:true,freshnessExpires:true,mobileOverflow:false,browserErrors:0}
  }finally{await check.close()}
}
