/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),base='0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
  const diag='5cc60abdd609f8dc076a9eb84d97fa20a8cc007a72c069f148492f4f264ce81c'
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},mowers:[],commands:[],recording:{active:false,count:0}}
  let report={status:'ready',mower_id:'fixture',jobs:[],native_busy:false,execution_available:true},phone=false,failReview=false
  try{
    await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Outside the firmware executor fixture.'}}))
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-jobs?*',route=>route.fulfill({json:report}))
    await check.route('**/api/firmware-jobs/review',route=>{
      const body=route.request().postDataJSON();writes.push({kind:'review',body})
      if(body.expected_mower_id!=='fixture')throw new Error('Review target changed')
      if(failReview)return route.fulfill({status:400,json:{detail:'Read a fresh matching firmware preflight before reviewing an installation.'}})
      const job={id:body.request_id,mode:body.mode,status:'review',revision:0,created_at:now,phase:null,
        expected_before_sha256:body.mode==='diagnostic'?base:diag,expected_after_sha256:body.mode==='diagnostic'?diag:base,
        worker_attempts:0,worker_pid:null,last_error:null,steps:{}}
      report={...report,jobs:[job,...report.jobs]};return route.fulfill({json:report})
    })
    await check.route('**/api/firmware-jobs/start',async route=>{
      const body=route.request().postDataJSON();writes.push({kind:'start',body})
      if(body.expected_mower_id!=='fixture'||!body.safe_space||!body.pico_detached||!body.keep_stopped)throw new Error('Missing start conditions')
      report={...report,native_busy:true,jobs:report.jobs.map(job=>job.id===body.job_id?{...job,status:'reserved',revision:1,worker_attempts:1}:job)}
      await new Promise(resolve=>setTimeout(resolve,100))
      return route.fulfill({status:202,json:report})
    })
    await check.route('**/api/firmware-jobs/cancel-unstarted',route=>{
      const body=route.request().postDataJSON();writes.push({kind:'cancel',body})
      report={...report,native_busy:false,jobs:report.jobs.map(job=>job.id===body.job_id?{...job,status:'not_activated',revision:2,last_error:'launch_cancelled'}:job)}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Firmware installation jobs',exact:true})
    await panel.getByRole('button',{name:'Review diagnostic install',exact:true}).waitFor()
    if(writes.length)throw new Error('Opening the page sent a firmware request')
    await panel.getByRole('button',{name:'Review diagnostic install',exact:true}).click()
    const install=panel.getByRole('button',{name:'Install diagnostic text patch',exact:true})
    if(await install.isEnabled())throw new Error('Install enabled before setup was confirmed')
    const boxes=panel.getByRole('checkbox')
    for(let i=0;i<3;i++){await boxes.nth(i).check();if(i<2&&await install.isEnabled())throw new Error('Missing setup confirmation did not block install')}
    await panel.screenshot({path:'private/test-workspaces/firmware-executor-20261112-desktop.png',animations:'disabled'})
    await install.dblclick()
    await panel.getByRole('status').getByText(/does not mean installation finished/).waitFor()
    await panel.getByText('Worker reserved',{exact:true}).waitFor()
    if(writes.filter(row=>row.kind==='start').length!==1)throw new Error('A double click launched multiple requests')
    await panel.getByRole('button',{name:'Cancel unstarted job',exact:true}).click()
    await panel.getByText('Not activated',{exact:true}).waitFor()
    failReview=true
    await panel.getByRole('button',{name:'Review baseline restore',exact:true}).click()
    await panel.getByRole('alert').getByText(/fresh matching firmware preflight/).waitFor()
    if(await panel.getByRole('button',{name:'Restore exact baseline',exact:true}).count())throw new Error('Rejected review exposed install')
    failReview=false
    await panel.getByRole('button',{name:'Review baseline restore',exact:true}).click()
    await panel.getByRole('button',{name:'Restore exact baseline',exact:true}).waitFor()
    if(await panel.getByRole('checkbox',{checked:true}).count())throw new Error('New review retained prior confirmations')
    await check.setViewportSize({width:390,height:844})
    await panel.screenshot({path:'private/test-workspaces/firmware-executor-20261112-small-pc.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('PC review overflowed at phone width')
    const count=writes.length;phone=true
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Not activated',{exact:true}).waitFor()
    if(await panel.locator('button,input,select,textarea').count())throw new Error('Phone exposed installation controls')
    if(writes.length!==count||errors.length)throw new Error('Phone write or browser error')
    return {scope:'Simulated job API and static production bundle; no mower',passiveOpen:true,explicitReview:true,
      threeSetupConfirmations:true,doubleClickStarts:1,requestNotCompletion:true,unstartedCancel:true,
      staleReviewRejected:true,restoreReview:true,confirmationsReset:true,phoneCachedOnly:true,mobileOverflow:false,browserErrors:0}
  }finally{await check.close()}
}
