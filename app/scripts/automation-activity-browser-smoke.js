/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),changes=[],unexpectedWrites=[]
  const now=Math.floor(Date.now()/60_000)*60_000
  const at=minutes=>new Date(now+minutes*60_000).toISOString()
  const mower={id:'fixture',name:'Fixture mower',model:'Fixture'}
  const snapshot={source:'cloud',mower,observed_at:at(0),source_timestamp:now,connected:true,battery_percent:80,
    status:{state:'IN_OPERATION',activity:'MOWING',error_code:0},capabilities:{},work_areas:[],
    positions:[],calendar:{tasks:[]},statistics:{},settings:{},planner:{}}
  let workspace={mode:'live',read_only:false,mowers:[mower],recording:{active:false,count:0},commands:[],snapshot}
  let control={paused:false,revision:0,changed_at:null}
  const base={resume_policy:'timed',missed_start:'skip',command:null}
  const events=[
    {...base,id:'maintenance',state:'scheduled',reason:'maintenance',start_at:at(60),end_at:at(120),resume_policy:'manual'},
    {...base,id:'weather',state:'scheduled',reason:'weather',start_at:at(180),end_at:at(210)},
    {...base,id:'accepted',state:'claimed',reason:'event',start_at:at(-60),end_at:at(-30),resolved_at:at(-58),
      missed_start:'while_open',command:{id:'accepted-command',status:'accepted',submitted_at:at(-58),
        message:'Accepted by Husqvarna. Waiting for the reported result.',verification:{status:{activity:'PARKED_IN_CS'},observed_at:at(-55)}}},
    {...base,id:'skipped',state:'skipped',reason:'weather',start_at:at(-240),end_at:at(-180),resolved_at:at(-220),
      message:'The scheduled start was missed by more than one minute.'},
    {...base,id:'uncertain',state:'claimed',reason:'other',start_at:at(-360),end_at:at(-300),resolved_at:at(-360),
      command:{id:'uncertain-command',status:'uncertain',message:'The submission outcome is unknown.',
        verification:{status:{activity:'MOWING'},observed_at:at(-358),newer_source_status:false}}},
  ]
  const conflicts=[{kind:'manual_hold',event_id:'weather',with_event_id:'maintenance'}]
  let eventReads=0
  await check.route('**/api/**',route=>{
    if(route.request().method()!=='GET')unexpectedWrites.push(route.request().url())
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  await check.route('**/api/recovery-rule-drafts?*',route=>route.fulfill({json:{
    source:workspace.snapshot.source,mower_id:workspace.snapshot.mower.id,revision:'0'.repeat(64),drafts:[],
  }}))
  await check.route('**/api/details/calendar',route=>route.fulfill({json:{status:'ready',mower_id:mower.id,observed_at:at(0),
    fingerprint:'a'.repeat(64),data:{tasks:[],area_id:null,clock:'mower_local'}}}))
  await check.route('**/api/schedule-events',route=>{
    if(route.request().method()!=='GET')unexpectedWrites.push(route.request().url())
    eventReads++
    return route.fulfill({json:{status:'ready',mower_id:mower.id,automation:control,conflicts,events,history_truncated:false}})
  })
  await check.route('**/api/automation-control',route=>{
    if(route.request().method()==='POST'){
      const request=route.request().postDataJSON()
      changes.push(request)
      if(!request.paused && request.expected_revision!==control.revision){
        return route.fulfill({status:400,json:{detail:'Automation settings changed. Reload them before resuming.'}})
      }
      control={paused:request.paused,revision:control.revision+1,changed_at:at(0)}
    }
    return route.fulfill({json:control})
  })
  const navigate=route=>check.goto(`${baseUrl}/#/${route}`,{waitUntil:'domcontentloaded'})
  const panel=check.getByRole('region',{name:'Automation activity',exact:true})
  try {
    await navigate('automations')
    await check.getByRole('region',{name:'Recovery policy dry run',exact:true}).waitFor()
    if(await panel.count()!==1)throw new Error('The automations screen has no activity and pause controls')
    await panel.getByText(/Automations enabled on this PC/).waitFor()
    await panel.getByText(/has 2 queued events/).waitFor()
    await panel.getByText(/requires manual resume and may block Weather/).waitFor()
    await panel.getByText('API accepted',{exact:true}).waitFor()
    await panel.getByText(/Reported activity parked in cs/).waitFor()
    if(await panel.getByText(/Waiting for the reported result/).count())throw new Error('A reported result still displayed as pending')
    await panel.getByText(/after its start while the window was open/).waitFor()
    await panel.getByText(/scheduled start was missed/).waitFor()
    await panel.getByText('Outcome unknown',{exact:true}).waitFor()
    await panel.getByText(/lacks a fresh mower report/).waitFor()
    if(await panel.getByText(/Reported activity mowing/).count())throw new Error('A stale report displayed as current activity')
    await panel.getByRole('button',{name:'Pause automations',exact:true}).click()
    await panel.getByText(/Automations paused on this PC/).waitFor()
    if(changes.length!==1||changes[0].paused!==true||unexpectedWrites.length)throw new Error('Pause sent an unexpected command')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Automation history overflows the phone screen')
    await check.setViewportSize({width:1440,height:900})

    await navigate('schedule')
    const scheduling=check.getByRole('region',{name:'Scheduled parking',exact:true})
    await scheduling.getByText('Schedule parking for a future event',{exact:true}).click()
    await scheduling.getByText(/Automations are paused on this PC/).waitFor()
    await scheduling.getByText('Paused',{exact:true}).first().waitFor()
    const local=await check.evaluate(({start,end})=>[start,end].map(value=>{
      const date=new Date(value)
      return new Date(date.getTime()-date.getTimezoneOffset()*60_000).toISOString().slice(0,16)
    }),{start:events[0].start_at,end:events[0].end_at})
    await scheduling.getByLabel('Event resume policy',{exact:true}).selectOption('timed')
    await scheduling.getByLabel('Missed start policy',{exact:true}).selectOption('skip')
    await scheduling.getByLabel('Event start',{exact:true}).fill(local[0])
    await scheduling.getByLabel('Event end',{exact:true}).fill(local[1])
    await scheduling.getByRole('button',{name:'Review scheduled event',exact:true}).click()
    await scheduling.getByRole('alert').getByText(/overlaps Maintenance/).waitFor()
    if(await scheduling.getByRole('button',{name:'Schedule event',exact:true}).isEnabled())throw new Error('Overlapping event could be saved')

    const readsBeforeDemo=eventReads
    workspace={...workspace,mode:'demo',mowers:[],snapshot:{...snapshot,source:'demo',mower:{...mower,id:'demo'}}}
    await check.goto('about:blank')
    await navigate('automations')
    await panel.getByText(/Automations paused on this PC/).waitFor()
    await panel.getByText(/Connect a mower account/).waitFor()
    if(await panel.getByText('Outcome unknown',{exact:true}).count()||eventReads!==readsBeforeDemo)throw new Error('Demo loaded another mower’s activity')
    control={...control,revision:control.revision+2}
    const refreshed=check.waitForResponse(async response=>response.url().endsWith('/api/automation-control')&&
      response.request().method()==='GET'&&(await response.json()).revision===3)
    await panel.getByRole('button',{name:'Resume automations',exact:true}).click()
    await panel.getByRole('alert').getByText(/Automation settings changed/).waitFor()
    await refreshed
    await panel.getByRole('button',{name:'Resume automations',exact:true}).click()
    await panel.getByText(/Automations enabled on this PC/).waitFor()
    if(changes.length!==3||changes[1].expected_revision!==1||changes[2].expected_revision!==3||unexpectedWrites.length){
      throw new Error('Resume failed to bind to the current setting')
    }
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Automation controls overflow the phone screen')
    return {scope:'isolated browser fixtures',pauseAndResume:true,pausedQueueVisible:true,conflictsVisible:true,overlapBlockedAtReview:true,
      acceptedAndSkippedAndUncertainExplained:true,staleReportDistinguished:true,disconnectedControl:true,
      staleResumeRejected:true,mobileOverflow:false,mowerWrites:0}
  }finally{await check.close()}
}
