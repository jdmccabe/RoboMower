/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],statusReads=[]
  const mower={id:'fixture',name:'Fixture mower',model:'Fixture'}
  const observed_at=new Date().toISOString()
  const w={mode:'live',read_only:false,mowers:[mower],recording:{active:false,count:0},commands:[],
    snapshot:{source:'cloud',mower,observed_at,connected:false,battery_percent:80,
      status:{state:'STOPPED',activity:'PARKED_IN_CS'},capabilities:{},work_areas:[],positions:[],
      calendar:{tasks:[]},statistics:{},settings:{},planner:{}}}
  const listing={status:'ready',mower_id:mower.id,events:[],history_truncated:false}
  await check.route('**/api/**',route=>{
    if(route.request().method()!=='GET')writes.push({unexpected:route.request().url()})
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  await check.route('**/api/workspace',route=>route.fulfill({json:w}))
  await check.route('**/api/details/calendar',route=>route.fulfill({json:{status:'ready',mower_id:mower.id,observed_at,
    fingerprint:'a'.repeat(64),data:{tasks:[],area_id:null,clock:'mower_local'}}}))
  await check.route('**/api/schedule-events',route=>{
    if(route.request().method()==='POST'){
      const input=route.request().postDataJSON()
      writes.push(input)
      listing.events.unshift({...input,id:input.request_id,state:'scheduled',command:null})
    }
    return route.fulfill({json:listing})
  })
  await check.route('**/api/schedule-events/*/cancel',route=>{
    const event=listing.events.find(item=>route.request().url().endsWith('/'+item.id+'/cancel'))
    writes.push({cancel:event.id,...route.request().postDataJSON()})
    event.state='cancelled'
    return route.fulfill({json:listing})
  })
  await check.route('**/api/commands/*/verify',route=>{
    statusReads.push(route.request().url())
    listing.events[0].command.verification={status:{activity:'PARKED_IN_CS'},observed_at}
    return route.fulfill({json:w})
  })
  try {
    await check.goto(`${baseUrl}/#/schedule`,{waitUntil:'domcontentloaded'})
    await check.getByRole('form',{name:'Schedule editor',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'Scheduled parking',exact:true})
    if(await panel.count()!==1)throw new Error('The schedule screen has no future event control')
    const open=()=>panel.getByText('Schedule parking for a future event',{exact:true}).click()
    const review=panel.getByRole('button',{name:'Review scheduled event',exact:true})
    const save=panel.getByRole('button',{name:'Schedule event',exact:true})
    const reason=panel.getByLabel('Scheduled event reason',{exact:true})
    const policy=panel.getByLabel('Event resume policy',{exact:true})
    const missed=panel.getByLabel('Missed start policy',{exact:true})
    await open()
    await panel.getByText('There are no saved events for this mower.',{exact:true}).waitFor()
    await reason.selectOption('weather')
    await policy.selectOption('timed')
    await missed.selectOption('skip')
    const start=panel.getByLabel('Event start',{exact:true}),end=panel.getByLabel('Event end',{exact:true})
    const validEnd=await end.inputValue()
    await end.fill(await start.inputValue())
    await review.click()
    await panel.getByRole('alert').getByText(/Choose unambiguous times/).waitFor()
    if(await save.count()||writes.length)throw new Error('Invalid time was saved')
    await end.fill(validEnd)
    await review.click()
    await panel.getByText(/Weather for Fixture mower/).waitFor()
    await panel.getByText(/Skip if the start is missed by more than one minute/).waitFor()
    if(writes.length)throw new Error('Event review caused a submission')
    await save.click()
    await panel.getByText('Event scheduled.',{exact:true}).waitFor()
    if(writes.length!==1||writes[0].expected_mower_id!==mower.id||writes[0].reason!=='weather'||
      writes[0].missed_start!=='skip'||writes[0].resume_policy!=='timed'||
      !writes[0].start_at.endsWith(':00.000Z')||!writes[0].end_at.endsWith(':00.000Z'))throw new Error('Event save lost scope or policy')
    await panel.getByRole('button',{name:'Cancel event',exact:true}).click()
    await panel.getByText('Cancelled',{exact:true}).waitFor()
    if(writes.length!==2||writes[1].cancel!==writes[0].request_id||writes[1].expected_mower_id!==mower.id)throw new Error('Cancel lost the reviewed event ID')
    await check.reload()
    await open()
    await panel.getByText('Cancelled',{exact:true}).waitFor()

    await reason.selectOption('maintenance')
    await policy.selectOption('manual')
    await missed.selectOption('while_open')
    await panel.getByLabel('Event review time',{exact:true}).waitFor()
    await review.click()
    await panel.getByText(/Stay parked until you resume/).waitFor()
    await save.click()
    await panel.getByText('Event scheduled.',{exact:true}).waitFor()
    if(writes.length!==3||writes[2].missed_start!=='while_open'||writes[2].resume_policy!=='manual')throw new Error('Manual policy was lost')
    const requestId='f894cadb-7440-4c9f-97b1-24933cbbdd09'
    listing.events[0].state='claimed'
    listing.events[0].command={id:requestId,status:'uncertain',message:'The submission outcome is unknown.'}
    await check.reload()
    await open()
    await panel.getByText('Outcome unknown',{exact:true}).waitFor()
    await panel.getByRole('button',{name:'Check event status',exact:true}).click()
    await panel.getByText(/Reported activity parked in cs/).waitFor()
    if(writes.length!==3||statusReads.length!==1||!statusReads[0].endsWith('/'+requestId+'/verify'))throw new Error('Status check sent or replayed a parking command')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Future event controls overflow the phone screen')
    return {scope:'isolated browser fixtures',invalidWindowBlocked:true,reviewReadOnly:true,scheduledWhileMowerOffline:true,
      timedAndManualPolicies:true,latePolicyReviewed:true,cancelSurvivedReload:true,uncertainOutcomeVisible:true,
      statusCheckDidNotSend:true,mobileOverflow:false,localChanges:writes.length}
  }finally{await check.close()}
}
