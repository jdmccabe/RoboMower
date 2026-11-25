/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl,fixtures)=>{
  const check=await page.context().newPage(),errors=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),mid=fixtures.empty.mower_id
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:mid,name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},mowers:[],commands:[],recording:{active:false,count:0}}
  let report=fixtures.empty,mode='target',phone=false
  try{
    await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Outside the inspection fixture.'}}))
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-jobs?*',route=>route.fulfill({json:report}))
    await check.route('**/api/firmware-jobs/inspect',async route=>{
      const body=route.request().postDataJSON();writes.push(body)
      if(body.expected_mower_id!==mid||body.job_id!==report.jobs[0].id||body.expected_revision!==report.jobs[0].revision||!body.request_id)
        throw new Error('Wrong inspection target')
      report=fixtures[mode]
      await new Promise(resolve=>setTimeout(resolve,100))
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Firmware installation jobs',exact:true})
    const read=panel.getByRole('button',{name:'Read current firmware state',exact:true})
    await read.waitFor();if(writes.length)throw new Error('Opening the page started a read')
    await read.dblclick()
    const saved=panel.getByRole('region',{name:'Saved read-only firmware inspection',exact:true})
    await saved.getByText('Matches the reviewed target image',{exact:true}).waitFor()
    await panel.getByText('Needs review',{exact:true}).waitFor()
    await saved.getByText('Unverified',{exact:true}).waitFor()
    if(writes.length!==1)throw new Error('Double click started two inspections')
    await saved.getByText('Inspected conditions',{exact:true}).click()
    if(await saved.getByRole('table',{name:'Inspected firmware conditions'}).locator('tbody tr').count()!==13)
      throw new Error('Incomplete inspected condition list')
    if(await panel.getByRole('button',{name:/Install diagnostic|Restore exact|Cancel unstarted/}).count())throw new Error('Unresolved job exposed a firmware action')
    await panel.screenshot({path:'private/test-workspaces/firmware-inspection-20261112-desktop.png',animations:'disabled'})
    mode='failed';await read.click()
    await saved.getByText(/previous saved report is shown/).waitFor()
    await saved.getByText('Matches the reviewed target image',{exact:true}).waitFor()
    mode='unknown';await read.click()
    await saved.getByText('Full fingerprints do not match either reviewed image',{exact:true}).waitFor()
    await saved.getByText('Not established',{exact:true}).waitFor()
    mode='blocked';await read.click()
    await saved.getByText(/Image was not checked/).waitFor()
    await saved.getByText('0 / 128',{exact:true}).waitFor()
    mode='changed';await read.click()
    await saved.getByText('Matches the reviewed before image',{exact:true}).waitFor()
    await saved.getByText('Not all conditions passed or were rechecked',{exact:true}).waitFor()
    if(writes.length!==5||new Set(writes.map(row=>row.request_id)).size!==5)throw new Error('Inspection IDs or attempt count differ')
    phone=true;await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await saved.getByText('Matches the reviewed before image',{exact:true}).waitFor()
    if(await panel.locator('button,input,select,textarea').count())throw new Error('Phone exposed inspection or update controls')
    await panel.screenshot({path:'private/test-workspaces/firmware-inspection-20261112-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Inspection report overflowed on phone')
    if(errors.length)throw new Error(errors.join('\n'))
    return {scope:'Backend-validated simulated inspections; all page requests intercepted',passiveOpen:true,oneReadPerDoubleClick:true,
      targetMatchUnresolved:true,installerStateUnverified:true,conditions:13,priorCaptureRetained:true,unknownImage:true,blockedImageSkipped:true,
      changedStateVisible:true,distinctRequests:5,noFirmwareAction:true,phoneCachedOnly:true,mobileOverflow:false,browserErrors:0}
  }finally{await check.close()}
}
