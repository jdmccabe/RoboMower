/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),base='0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
  const diag='5cc60abdd609f8dc076a9eb84d97fa20a8cc007a72c069f148492f4f264ce81c'
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},mowers:[],commands:[],recording:{active:false,count:0}}
  const make=(id,status,extra={})=>({id,mode:'diagnostic',status,revision:3,created_at:now,phase:null,
    expected_before_sha256:base,expected_after_sha256:diag,worker_attempts:0,last_error:null,steps:{},...extra})
  let report={status:'ready',mower_id:'fixture',jobs:[],native_busy:false,execution_available:false},phone=false,gets=0
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')writes.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the saved firmware-job fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-jobs?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')throw new Error('Wrong selected mower')
      gets++;return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Firmware installation jobs',exact:true})
    await panel.getByText('No installation jobs are saved for this mower.',{exact:true}).waitFor()
    report={...report,native_busy:true,jobs:[
      make('11111111-1111-4111-8111-111111111111','uncertain',{phase:'stage',worker_attempts:1,last_error:'connection_lost',
        steps:{preflight:{status:'completed',attempts:1},sources:{status:'completed',attempts:1},stage:{status:'claimed',attempts:1}}}),
      make('22222222-2222-4222-8222-222222222222','verified',{mode:'restore',phase:'logout',worker_attempts:1,verified_image_sha256:base,
        expected_before_sha256:diag,expected_after_sha256:base,
        steps:Object.fromEntries(['preflight','sources','stage','restart','startup','image','retire','logout'].map(phase=>[phase,{status:'completed',attempts:1}]))}),
      make('33333333-3333-4333-8333-333333333333','not_activated',{last_error:'preflight_failed',worker_attempts:1,phase:'preflight',steps:{preflight:{status:'claimed',attempts:1}}}),
      make('44444444-4444-4444-8444-444444444444','review'),
    ]}
    await check.reload({waitUntil:'domcontentloaded'})
    for(const value of ['Needs review','Image verified','Not activated','Review only','The connection was lost.','The preflight did not pass.'])
      await panel.getByText(value,{exact:true}).waitFor()
    await panel.getByText(/Activation may have started/).waitFor()
    await panel.getByText(/Interactive Pause remains available/).waitFor()
    const activeJob=panel.locator('article').first()
    await activeJob.getByText('Needs review',{exact:true}).waitFor()
    await activeJob.getByText('Review and step history',{exact:true}).click()
    await activeJob.getByText('Claimed before work · 1 attempt',{exact:true}).waitFor()
    if(await panel.locator('button,input,select,textarea').count())throw new Error('History exposed an execution or retry control')
    await panel.screenshot({path:'private/test-workspaces/firmware-jobs-20261112-desktop.png',animations:'disabled'})
    const saved=report;report={...report,mower_id:'other'}
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByRole('alert').getByText(/selected mower changed/i).waitFor()
    if(await panel.getByText('Image verified',{exact:true}).count())throw new Error('Wrong-mower history stayed visible')
    report=saved;phone=true
    await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Needs review',{exact:true}).waitFor()
    if(await panel.locator('button,input,select,textarea').count())throw new Error('Phone exposed firmware execution')
    await panel.screenshot({path:'private/test-workspaces/firmware-jobs-20261112-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone job history overflowed')
    if(writes.length||errors.length)throw new Error('Unexpected command or browser error')
    return {scope:'Simulated saved jobs; all page requests intercepted',emptyHistory:true,distinctOutcomes:true,
      uncertaintyVisible:true,phaseClaimNotExecution:true,pauseAvailabilityExplained:true,wrongMowerRejected:true,
      noExecutionControls:true,phoneCachedOnly:true,mobileOverflow:false,writeRequests:0,cachedGets:gets,browserErrors:0}
  }finally{await check.close()}
}
