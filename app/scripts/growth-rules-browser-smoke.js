/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],profileChanges=[],unexpectedWrites=[]
  const weekdays=['monday','tuesday','wednesday','thursday','friday','saturday','sunday']
  const window=(start,duration,workAreaId,days)=>({start,duration,workAreaId,...Object.fromEntries(weekdays.map(day=>[day,days.includes(day)]))})
  const peak=window(1380,90,7,['monday','sunday']),other=window(480,30,8,['monday'])
  const mower={id:'fixture',name:'Fixture mower',model:'Automower 440 iQ'}
  const now=new Date(),firstDay=Date.UTC(now.getUTCFullYear(),now.getUTCMonth(),now.getUTCDate()),stamp=now.toISOString()
  const areas=[{workAreaId:7,name:'Fixture lawn'},{workAreaId:8,name:'Other lawn'}]
  const snapshot={source:'cloud',mower,observed_at:stamp,source_timestamp:now.getTime(),connected:true,battery_percent:80,
    status:{state:'PAUSED',activity:'NOT_APPLICABLE',error_code:0},capabilities:{workAreas:true},work_areas:areas,
    calendar:{tasks:[peak,other]},positions:[],settings:{},statistics:{},planner:{}}
  const workspace={mode:'live',read_only:false,recording:{active:false,count:0},commands:[],mowers:[mower],snapshot}
  const calendars={7:[peak],8:[other]},profiles={}
  const fingerprints={7:'a'.repeat(64),8:'b'.repeat(64)}
  let forecasts=0
  const readProfile=areaId=>profiles[areaId]??{mower_id:mower.id,area_id:areaId,revision:0,profile:null,
    forecast_point:{latitude:39.78,longitude:-89.65}}

  await check.route('**/api/**',route=>{
    if(route.request().method()!=='GET')unexpectedWrites.push(route.request().url())
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  await check.route('**/api/details/calendar?area_id=*',route=>{
    const areaId=Number(new URL(route.request().url()).searchParams.get('area_id'))
    return route.fulfill({json:{status:'ready',mower_id:mower.id,observed_at:stamp,fingerprint:fingerprints[areaId],
      data:{tasks:calendars[areaId],area_id:areaId,clock:'mower_local'}}})
  })
  await check.route('**/api/growth-profile*',route=>{
    if(route.request().method()==='GET'){
      const query=new URL(route.request().url()).searchParams
      if(query.get('expected_mower_id')!==mower.id)throw new Error('Wrong profile target')
      return route.fulfill({json:readProfile(Number(query.get('area_id')))})
    }
    const body=route.request().postDataJSON(),old=readProfile(body.area_id)
    profileChanges.push(body)
    const {expected_mower_id,area_id,expected_revision,tasks,...values}=body
    if(expected_mower_id!==mower.id||expected_revision!==old.revision)throw new Error('Wrong profile revision')
    const document={mower_id:mower.id,area_id,revision:old.revision+1,
      profile:{...values,tasks:tasks??old.profile.tasks,saved_at:stamp}}
    profiles[area_id]=document
    return route.fulfill({json:document})
  })
  await check.route('**/api/growth-preview',route=>{
    const request=route.request().postDataJSON(),document=readProfile(request.area_id)
    if(request.expected_mower_id!==mower.id||request.expected_revision!==document.revision||!document.profile){
      throw new Error('The preview targeted an unreviewed profile')
    }
    forecasts++
    return route.fulfill({json:{mower_id:mower.id,area_id:request.area_id,revision:document.revision,
      checked_at:stamp,growth_percent:11,applied_percent:60,reference_minutes:180,proposed_minutes:108,
      tasks:document.profile.tasks.map(task=>({...task,duration:54})),
      days:Array.from({length:7},(_,index)=>({date:new Date(firstDay+index*86_400_000).toISOString().slice(0,10),temperature_c:8,growth_percent:11}))}})
  })
  await check.route('**/api/commands',route=>{
    const request=route.request().postDataJSON()
    writes.push(request)
    calendars[request.params.area_id]=request.params.tasks
    fingerprints[request.params.area_id]='c'.repeat(64)
    return route.fulfill({json:workspace})
  })

  const editor=check.getByRole('form',{name:'Schedule editor',exact:true})
  const summary=check.locator('summary').filter({hasText:/^Growth adjustment$/})
  const panel=check.getByRole('region',{name:'Growth adjustment',exact:true})
  const saveProfile=panel.getByRole('button',{name:'Save growth profile',exact:true})
  const preview=panel.getByRole('button',{name:'Preview growth adjustment',exact:true})
  const stage=panel.getByRole('button',{name:'Use adjustment in schedule draft',exact:true})
  const restore=panel.getByRole('button',{name:'Restore peak schedule in draft',exact:true})
  const saveCalendar=editor.getByRole('button',{name:'Save schedule to mower',exact:true})
  const duration=editor.getByLabel('Window 1 duration',{exact:true})
  async function openGrowth(){
    await editor.waitFor()
    if(await summary.count()!==1)throw new Error('The schedule editor has no growth adjustment')
    await summary.click()
    await panel.getByRole('form',{name:'Growth profile',exact:true}).waitFor()
  }
  const navigate=()=>check.goto(`${baseUrl}/#/schedule`,{waitUntil:'domcontentloaded'})
  try {
    await navigate()
    await openGrowth()
    if(await saveProfile.isEnabled()||forecasts||writes.length)throw new Error('An unreviewed profile was actionable')
    if(await panel.getByLabel('Forecast latitude',{exact:true}).inputValue()!=='39.78')throw new Error('The saved forecast point was not offered')
    await panel.getByRole('combobox',{name:'Grass type',exact:true}).selectOption('cool')
    await panel.getByLabel('Minimum window duration (%)',{exact:true}).fill('60')
    await saveProfile.click()
    await panel.getByText('Growth profile saved on this PC.',{exact:true}).waitFor()
    if(profileChanges.length!==1||profileChanges[0].tasks[0].duration!==90||writes.length||forecasts){
      throw new Error('Saving the peak reference changed the calendar or ran a forecast')
    }
    await preview.click()
    await panel.getByText(/180 min at peak growth.*108 min proposed/).waitFor()
    await panel.getByRole('list',{name:'Proposed growth-adjusted windows',exact:true}).getByText(/23:00.*54 min/).waitFor()
    if(await saveCalendar.isEnabled()||writes.length)throw new Error('Forecast changed the schedule')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Growth preview overflows at 390px')
    await duration.fill('91')
    if(await stage.isEnabled())throw new Error('An older preview could replace a changed draft')
    await preview.click()
    await stage.click()
    if(await duration.inputValue()!=='54'||writes.length||!await saveCalendar.isEnabled())throw new Error('The staged adjustment did not match the reviewed windows')
    await Promise.all([check.waitForResponse('**/api/commands'),saveCalendar.click()])
    const sent=writes[0]
    if(writes.length!==1||sent.kind!=='SetCalendar'||sent.expected_mower_id!==mower.id||sent.params.area_id!==7||
       sent.params.expected_fingerprint!=='a'.repeat(64)||sent.params.tasks.length!==1||sent.params.tasks[0].duration!==54||
       !sent.params.tasks[0].sunday||calendars[8][0].duration!==30)throw new Error('Save did not keep the reviewed area, schedule and fingerprint')

    await check.goto('about:blank')
    await navigate()
    await openGrowth()
    if(await duration.inputValue()!=='54'||!await restore.isEnabled())throw new Error('The peak reference did not survive reloading the adjusted schedule')
    await restore.click()
    if(await duration.inputValue()!=='90'||writes.length!==1)throw new Error('Restoring the peak altered more than the draft')
    await check.getByLabel('Schedule work area',{exact:true}).selectOption('8')
    await openGrowth()
    if(await duration.inputValue()!=='30'||await restore.count()||await preview.count()||forecasts!==2||unexpectedWrites.length){
      throw new Error('The new area inherited the prior profile or sent a write')
    }
    return {scope:'isolated browser fixtures',forecastPointPrefilled:true,profileSaveLocal:true,previewReadOnly:true,
      rejectsChangedDraft:true,stagesBeforeExplicitSave:true,scopeAndFingerprintVerified:true,peakRestoredLocally:true,
      otherAreaIsolated:true,mobileOverflow:false,simulatedCalendarWrites:1}
  }finally{await check.close()}
}
