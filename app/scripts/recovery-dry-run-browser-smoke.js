/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],errors=[],draftWrites=[]
  check.on('pageerror',error=>errors.push(error.message))
  check.on('request',request=>{
    const path=new URL(request.url()).pathname
    if (path.startsWith('/api/') && request.method()!=='GET') writes.push(path)
  })
  const now=Date.now()
  const snapshot={source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Fixture'},connected:true,battery_percent:60,
    observed_at:new Date(now-1000).toISOString(),source_timestamp:now-2000,
    status:{state:'ERROR',activity:'NOT_APPLICABLE',error_code:9,error_confirmable:true},capabilities:{canConfirmError:true},
    work_areas:[],positions:[],calendar:[],statistics:{},settings:{},planner:{}}
  const stopped={...snapshot,observed_at:new Date(now-60_000).toISOString(),source_timestamp:now-61_000,
    status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0,error_confirmable:false}}
  const stoppedObservation={id:'observation:stopped',kind:'observation',across_gap:false,snapshot:stopped}
  const parkTransition={id:'transition:park-stop',kind:'transition',across_gap:true,snapshot:{...stopped,
    observed_at:new Date(now-90_000).toISOString(),source_timestamp:now-91_000,connected:null,battery_percent:null,capabilities:{},
    status:{state:'STOPPED',activity:'NOT_APPLICABLE',error_code:0,error_confirmable:null}}}
  const workspace={mode:'live',mowers:[snapshot.mower],snapshot,commands:[],recording:{active:false,count:1}}
  let archiveReads=0,includeFaultHistory=false,revision=0
  let drafts={source:'cloud',mower_id:'fixture',revision:'0'.repeat(64),drafts:[
    {error_code:0,action:'notify',minimum_battery_percent:null,lifetime_hours:1,
      saved_at:new Date(now).toISOString(),expires_at:new Date(now+3_600_000).toISOString()},
    {error_code:17,action:'notify',minimum_battery_percent:null,lifetime_hours:1,
      saved_at:new Date(now-3_601_000).toISOString(),expires_at:new Date(now-1000).toISOString()},
  ]}
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}))
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  await check.route('**/api/automation-control',route=>route.fulfill({json:{paused:false,revision:0,changed_at:null}}))
  await check.route('**/api/schedule-events',route=>route.fulfill({json:{status:'ready',mower_id:'fixture',events:[],conflicts:[]}}))
  await check.route('**/api/fault-catalogue',route=>route.fulfill({json:{scope:'Fixture',messages:[],counts:{},dashboard_manual_states:[]}}))
  await check.route('**/api/recovery-reference?*',route=>route.fulfill({json:{status:'needs_import',mower_id:'fixture'}}))
  await check.route('**/api/recovery-reports?*',route=>{
    archiveReads++
    if (new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture') {
      return route.fulfill({status:400,json:{detail:'Wrong selected mower'}})
    }
    const reports=[stoppedObservation,parkTransition,
      {...stoppedObservation,id:'observation:other',snapshot:{...stopped,mower:{id:'other'}}},
      {...stoppedObservation,id:'observation:demo',snapshot:{...stopped,source:'demo'}}]
    if (includeFaultHistory) reports.push({id:'observation:fault',kind:'observation',across_gap:false,snapshot})
    return route.fulfill({json:{source:'cloud',mower_id:'fixture',reports}})
  })
  await check.route('**/api/recovery-rule-drafts?*',route=>{
    const query=new URL(route.request().url()).searchParams
    if (query.get('expected_source')!=='cloud'||query.get('expected_mower_id')!=='fixture') {
      return route.fulfill({status:400,json:{detail:'Wrong draft workspace'}})
    }
    return route.fulfill({json:drafts})
  })
  await check.route(/\/api\/recovery-rule-drafts(?:\/remove)?$/,route=>{
    const body=route.request().postDataJSON(),remove=route.request().url().endsWith('/remove')
    draftWrites.push({remove,body})
    const {expected_source,expected_mower_id,expected_revision,...values}=body
    if (expected_source!==drafts.source||expected_mower_id!==drafts.mower_id||expected_revision!==drafts.revision) {
      return route.fulfill({status:400,json:{detail:'Wrong draft workspace or revision'}})
    }
    const next=drafts.drafts.filter(draft=>draft.error_code!==values.error_code)
    if (!remove) next.push({...values,saved_at:new Date().toISOString(),expires_at:new Date(Date.now()+values.lifetime_hours*3600_000).toISOString()})
    drafts={...drafts,revision:String(++revision).repeat(64),drafts:next}
    return route.fulfill({json:drafts})
  })
  try {
    await check.goto(`${baseUrl}/#/recovery`)
    await check.getByRole('link',{name:'Open recovery dry run'}).click()
    const panel=check.getByRole('region',{name:'Recovery policy dry run',exact:true})
    const run=panel.getByRole('button',{name:'Run recovery dry run',exact:true})
    const cause=panel.getByRole('combobox',{name:'Assumed cause',exact:true})
    const interlocks=panel.getByRole('combobox',{name:'Assumed STOP and interlocks',exact:true})
    const result=panel.getByRole('status',{name:'Recovery dry-run result'})
    await cause.selectOption('active');await interlocks.selectOption('clear');await run.click()
    await result.getByText('Recovery checks still needed',{exact:true}).waitFor()
    await result.getByRole('row',{name:/Cloud acknowledgement/}).getByRole('cell',{name:'Pass',exact:true}).waitFor()
    await cause.selectOption('clear');await result.waitFor({state:'detached'});await run.click()
    await result.getByText('Passes the acknowledgement dry run',{exact:true}).waitFor()
    const load=panel.getByRole('button',{name:'Load saved reports',exact:true})
    await load.click()
    const selector=panel.getByRole('combobox',{name:'Recovery report',exact:true})
    await selector.locator('option[value="observation:stopped"]').waitFor({state:'attached'})
    if (await selector.locator('option').count()!==3) throw new Error('Saved report source or mower filter failed')
    await selector.selectOption('observation:stopped');await result.waitFor({state:'detached'})
    if (await cause.inputValue()!=='unknown' || await interlocks.inputValue()!=='unknown') throw new Error('Saved report reused current assumptions')
    await run.click()
    await result.getByText('Saved observation dry run',{exact:true}).waitFor()
    await result.getByText(/STOP and start requirements/).waitFor()
    await result.getByText(/Prior-attempt evidence is unknown/).waitFor()
    await selector.selectOption('transition:park-stop');await result.waitFor({state:'detached'})
    await panel.getByText('Saved state transition',{exact:true}).waitFor()
    await panel.getByText(/follows an observation gap/).waitFor()
    for (const label of ['Reported connection','Reported battery']) {
      const value=panel.getByText(label,{exact:true}).locator('xpath=following-sibling::dd[1]')
      if (await value.textContent()!=='Unknown') throw new Error('Saved transition borrowed live fields')
    }
    await run.click()
    await result.getByText('Saved state transition dry run',{exact:true}).waitFor()
    await result.getByText(/saved report has no connection reading/i).waitFor()
    await selector.selectOption('current')
    await cause.selectOption('clear');await interlocks.selectOption('clear');await run.click()
    await result.getByText('Passes the acknowledgement dry run',{exact:true}).waitFor()
    workspace.commands=[{id:'prior',kind:'ConfirmError',params:{error_code:9},status:'accepted',message:'Queued',
      created_at:new Date(now-5000).toISOString(),verification:null}]
    await result.waitFor({state:'detached',timeout:15000})
    if (await cause.inputValue()!=='unknown') throw new Error('New command evidence kept earlier assumptions')
    await check.setViewportSize({width:390,height:844})
    await cause.selectOption('clear');await interlocks.selectOption('clear');await run.click()
    await result.getByText(/Review the earlier acknowledgement/).waitFor()
    if (writes.length||archiveReads!==1) throw new Error('The general dry run sent a write or changed its read path')

    const editor=panel.getByRole('region',{name:'Recovery rule drafts',exact:true})
    const choice=editor.getByRole('combobox',{name:'Rule draft',exact:true})
    const action=editor.getByRole('combobox',{name:'Proposed action',exact:true})
    const battery=editor.getByRole('spinbutton',{name:'Minimum battery (%)',exact:true})
    const lifetime=editor.getByRole('spinbutton',{name:'Lifetime after save (hours)',exact:true})
    const preview=panel.getByRole('button',{name:'Preview rule draft',exact:true})
    await choice.selectOption('new');await action.selectOption('notify');await battery.fill('61');await preview.click()
    await result.getByText('Draft conditions did not match',{exact:true}).waitFor()
    await battery.fill('60');await lifetime.fill('2');await preview.click()
    await result.getByText('Draft would show a recovery notice',{exact:true}).waitFor()
    if (writes.length) throw new Error('Previewing an unsaved draft sent a write')
    await editor.getByRole('button',{name:'Save rule draft',exact:true}).click()
    await editor.getByText('Rule draft saved on this PC.',{exact:true}).waitFor()
    await check.reload()
    await choice.selectOption('9')
    if (await action.inputValue()!=='notify'||await battery.inputValue()!=='60'||await lifetime.inputValue()!=='2') {
      throw new Error('Saved rule choices did not reload')
    }
    await editor.getByText(/Saved expiry/).waitFor()
    await action.selectOption('offer_acknowledgement')
    await cause.selectOption('clear');await interlocks.selectOption('clear');await preview.click()
    await result.getByText(/Review the earlier acknowledgement/).waitFor()
    includeFaultHistory=true
    await load.click()
    await selector.locator('option[value="observation:fault"]').waitFor({state:'attached'})
    await selector.selectOption('observation:fault');await cause.selectOption('clear');await interlocks.selectOption('clear');await preview.click()
    await result.getByText('Draft needs more evidence',{exact:true}).waitFor()
    await result.getByText(/Prior-attempt evidence is unknown/).waitFor()
    await choice.selectOption('17');await preview.click()
    await result.getByText('Draft expired',{exact:true}).waitFor()
    await selector.selectOption('observation:stopped');await choice.selectOption('0');await preview.click()
    await result.getByText('Draft would show a recovery notice',{exact:true}).waitFor()
    await result.getByText(/reports Stopped with error code zero/).waitFor()
    await selector.selectOption('transition:park-stop');await result.waitFor({state:'detached'});await preview.click()
    await result.getByText('Draft needs more evidence',{exact:true}).waitFor()
    await result.getByRole('row',{name:/Fault trigger/}).getByRole('cell',{name:'Pass',exact:true}).waitFor()
    await choice.selectOption('9');await editor.getByRole('button',{name:'Delete saved draft',exact:true}).click()
    await editor.getByText('Rule draft removed.',{exact:true}).waitFor()
    if (draftWrites.length!==2||writes.join(',')!=='/api/recovery-rule-drafts,/api/recovery-rule-drafts/remove'||archiveReads!==2) {
      throw new Error('Unexpected network writes or archive reads during the draft smoke')
    }
    const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)
    if (overflow||errors.length) throw new Error('Rule draft preview overflowed or raised a browser error')
    return {currentScenario:true,activeCauseBlocked:true,savedMowerFilter:true,savedStopReview:true,historicalAttemptsUnknown:true,
      commandEvidenceResetsScenario:true,acceptedOutcomeBlocked:true,savedReads:archiveReads,mowerCommandWrites:0,mobileOverflow:overflow,
      thresholdChecked:true,unsavedPreviewReadOnly:true,savedDraftReloaded:true,savedDraftExpired:true,ruleUsesEarlierAttemptCheck:true,
      ruleSavedAttemptsUnknown:true,stoppedNoticeOnSavedReport:true,legacyTransitionSelectable:true,missingContextPreserved:true,
      partialStoppedNoticePending:true,localDraftWrites:writes.length,draftRemoved:true}
  } finally {await check.close()}
}
