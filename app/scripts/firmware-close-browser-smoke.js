/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl,fixtures)=>{
  const check=await page.context().newPage(),errors=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),mid=fixtures.eligible.mower_id
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:mid,name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},mowers:[],commands:[],recording:{active:false,count:0}}
  let report=fixtures.eligible,phone=false,busyWorker=true
  try{
    await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Outside local job-closure fixture.'}}))
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-jobs?*',route=>route.fulfill({json:report}))
    await check.route('**/api/firmware-jobs/close-before-activation',async route=>{
      const body=route.request().postDataJSON();writes.push(body)
      if(body.expected_mower_id!==mid||body.job_id!==report.jobs[0].id||body.expected_revision!==report.jobs[0].revision)
        throw new Error('Closure target changed')
      if(busyWorker)return route.fulfill({status:502,json:{detail:'Another process owns the nearby connection.'}})
      await new Promise(resolve=>setTimeout(resolve,100));report=fixtures.closed
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Firmware installation jobs',exact:true})
    const close=panel.getByRole('button',{name:'Close job before activation',exact:true})
    await close.waitFor();if(writes.length)throw new Error('Page load closed a job')
    await close.click()
    await panel.getByRole('alert').getByText('Another process owns the nearby connection.',{exact:true}).waitFor()
    await panel.getByText('Needs review',{exact:true}).waitFor()
    busyWorker=false
    await close.dblclick()
    await panel.getByText('Not activated',{exact:true}).waitFor()
    await panel.getByRole('status').getByText(/Job closed before activation/).waitFor()
    if(writes.length!==2)throw new Error('Double click repeated a successful closure')
    if(await close.count())throw new Error('Closed job still offered closure')
    await panel.getByText('Not established',{exact:true}).waitFor()
    await panel.getByText('The job was closed separately before activation. This inspection report is retained.',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/firmware-close-20261112-desktop.png',animations:'disabled'})
    report=fixtures.staged
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Needs review',{exact:true}).waitFor()
    if(await close.count())throw new Error('A stage claim was closable')
    report=fixtures.eligible;phone=true
    await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Needs review',{exact:true}).waitFor()
    if(await panel.locator('button,input,select,textarea').count())throw new Error('Phone exposed a closure or firmware action')
    await panel.screenshot({path:'private/test-workspaces/firmware-close-20261112-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Closure history overflowed on phone')
    if(errors.length)throw new Error(errors.join('\n'))
    return {scope:'Backend-generated local closure fixtures; all requests intercepted',passiveOpen:true,activeWorkerBlocked:true,
      oneSuccessfulRequestPerDoubleClick:true,notActivatedSeparateFromImageVerification:true,stageClaimNotClosable:true,
      inspectionHistoryRetained:true,phoneCachedOnly:true,mowerRequests:0,mobileOverflow:false,browserErrors:0}
  }finally{await check.close()}
}
