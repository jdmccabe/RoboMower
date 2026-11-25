/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),sent=[],checks=[]
  const mower={id:'fixture',name:'Fixture mower',model:'Fixture'}
  const observed_at=new Date().toISOString()
  const w={mode:'live',read_only:false,mowers:[mower],recording:{active:false,count:0},commands:[],schedule_exception:null,
    snapshot:{source:'cloud',mower,observed_at,source_timestamp:Date.now(),connected:true,battery_percent:80,
      status:{state:'IN_OPERATION',activity:'MOWING',mode:'MAIN_AREA'},capabilities:{},work_areas:[],
      positions:[],calendar:{tasks:[]},statistics:{},settings:{},planner:{override:{action:'NOT_ACTIVE'},restrictedReason:'NONE'}}}
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}}))
  await check.route('**/api/workspace',route=>route.fulfill({json:w}))
  await check.route('**/api/details/calendar',route=>route.fulfill({json:{status:'ready',mower_id:mower.id,observed_at,
    fingerprint:'a'.repeat(64),data:{tasks:[],area_id:null,clock:'mower_local'}}}))
  await check.route('**/api/refresh',route=>route.fulfill({json:w}))
  await check.route('**/api/commands',route=>{
    const body=route.request().postDataJSON()
    sent.push(body)
    const request={id:body.request_id,kind:body.kind,params:body.params,status:'accepted',created_at:observed_at,message:'Fixture acceptance'}
    w.commands=[request]
    w.schedule_exception={request,report:'awaiting',reported_at:null,
      estimated_end_at:body.params.resume_policy==='timed'?body.params.end_at:null,end_passed:false}
    return route.fulfill({json:w})
  })
  await check.route('**/api/commands/*/verify',route=>{
    checks.push(route.request().url())
    w.schedule_exception={...w.schedule_exception,report:w.schedule_exception.request.params.resume_policy==='timed'?'timed_hold':'manual_hold',
      reported_at:observed_at}
    w.snapshot.status.activity='PARKED_IN_CS'
    return route.fulfill({json:w})
  })
  try {
    await check.goto(`${baseUrl}/#/schedule`)
    await check.getByRole('form',{name:'Schedule editor',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'Temporary schedule exception',exact:true})
    if(await panel.count()!==1)throw new Error('The schedule screen has no temporary exception control')
    const review=panel.getByRole('button',{name:'Review exception',exact:true})
    const apply=panel.getByRole('button',{name:'Apply exception',exact:true})
    const saved=panel.getByRole('status',{name:'Saved exception',exact:true})
    const refresh=()=>check.getByRole('button',{name:'Refresh observation',exact:true}).click()
    const until=await panel.getByLabel('Park until',{exact:true}).inputValue()
    await panel.getByLabel('Resume policy',{exact:true}).selectOption('timed')
    await panel.getByLabel('Park until',{exact:true}).fill('2000-01-01T10:00')
    await review.click()
    await panel.getByRole('alert').getByText(/unambiguous local time/).waitFor()
    if(await apply.count()||sent.length)throw new Error('Expired deadline was accepted')
    await panel.getByLabel('Park until',{exact:true}).fill(until)
    await review.click()
    await panel.getByText(/then follow the saved schedule/).waitFor()
    if(sent.length)throw new Error('Preview submitted a command')
    await apply.click()
    await saved.getByText('API accepted',{exact:true}).waitFor()
    await saved.getByText(/Waiting for a fresh mower report/).waitFor()
    if(sent.length!==1||sent[0].kind!=='ScheduleException'||sent[0].expected_mower_id!==mower.id||
      sent[0].params.resume_policy!=='timed'||sent[0].params.expected_exception_id!==null||
      !sent[0].params.end_at.endsWith(':00.000Z'))throw new Error('Timed exception lost its scope or deadline')
    await saved.getByRole('button',{name:'Check exception status',exact:true}).click()
    await saved.getByText('The mower reports a parking override.',{exact:false}).waitFor()
    if(checks.length!==1||!checks[0].endsWith('/'+sent[0].request_id+'/verify')||sent.length!==1)throw new Error('Status read was not separate from submission')

    w.commands=[]
    w.schedule_exception={...w.schedule_exception,report:'awaiting',reported_at:null,end_passed:true}
    await check.reload()
    await saved.getByText(/The planned time has passed/).waitFor()
    await saved.getByText(/Waiting for a fresh mower report/).waitFor()
    if(sent.length!==1)throw new Error('Elapsed timer replayed a request')
    w.schedule_exception={...w.schedule_exception,report:'schedule',reported_at:observed_at}
    await refresh()
    await saved.getByText(/reports its normal schedule planner/).waitFor()

    await panel.getByLabel('Exception reason',{exact:true}).selectOption('maintenance')
    await panel.getByLabel('Resume policy',{exact:true}).selectOption('manual')
    await review.click()
    await panel.getByText(/Request parking until you resume/).waitFor()
    const newer='f2403dd9-6109-49d9-8406-5bf0b7228f02'
    w.schedule_exception={...w.schedule_exception,request:{...w.schedule_exception.request,id:newer}}
    await refresh()
    await panel.getByRole('alert').getByText(/latest exception changed/).waitFor()
    if(await apply.isEnabled())throw new Error('Old review remained applicable')
    await review.click()
    await apply.click()
    await saved.getByText(/Manual hold · Review after/).waitFor()
    if(sent.length!==2||sent[1].params.reason!=='maintenance'||sent[1].params.resume_policy!=='manual'||
      sent[1].params.expected_exception_id!==newer)throw new Error('Manual hold lost the reviewed policy or revision')
    w.schedule_exception={...w.schedule_exception,report:'manual_hold',reported_at:observed_at,end_passed:true}
    await refresh()
    await saved.getByText(/The review time has passed/).waitFor()
    await saved.getByText(/reports the manual park mode/).waitFor()
    if(await saved.getByText(/Estimated timer end/).count()||sent.length!==2)throw new Error('Manual review time was treated as a timer')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Mobile exception panel overflow')
    return {scope:'isolated browser fixtures',previewNoWrite:true,timedPolicy:true,manualPolicy:true,invalidDeadlineBlocked:true,
      acceptanceDistinctFromReport:true,verifyDidNotResubmit:true,oldReviewBlocked:true,savedOnReload:true,
      elapsedTimerDidNotResume:true,manualHoldPastReview:true,mobileOverflow:false,submissions:sent.length}
  }finally{await check.close()}
}
