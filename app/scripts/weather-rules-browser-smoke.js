/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),requests=[],unexpectedWrites=[]
  const now=Math.floor(Date.now()/3600_000)*3600_000
  const at=minutes=>new Date(now+minutes*60_000).toISOString()
  const mower={id:'fixture',name:'Fixture mower',model:'Fixture'}
  const snapshot={source:'cloud',mower,observed_at:at(0),source_timestamp:now,connected:true,battery_percent:80,
    status:{state:'IN_OPERATION',activity:'MOWING',error_code:0},capabilities:{},work_areas:[],
    positions:[],calendar:{tasks:[]},statistics:{},settings:{},planner:{}}
  const workspace={mode:'live',read_only:false,mowers:[mower],recording:{active:false,count:0},commands:[],snapshot}
  const automation={paused:false,revision:0,changed_at:null}
  const assessment={checked_at:at(15),forecast:{start_at:at(0),end_at:at(60),rain_mm:0.8,low_c:4},
    triggers:['rain','frost'],message:'Rain and frost thresholds met.',hold_until:at(75)}
  const event={id:'weather',state:'skipped',reason:'weather',resume_policy:'timed',missed_start:'skip',command:null,
    start_at:at(-44),end_at:at(15),resolved_at:at(-44),message:'Automation settings changed after the forecast check.',
    weather:{message:'Forecast rain triggered timed parking.',forecast_end:at(0)}}
  let saved={status:'ready',mower_id:mower.id,revision:0,rule:null,last_check:null}

  await check.route('**/api/**',route=>{
    if(route.request().method()!=='GET')unexpectedWrites.push(route.request().url())
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  await check.route('**/api/recovery-rule-drafts?*',route=>route.fulfill({json:{source:'cloud',mower_id:mower.id,revision:'0'.repeat(64),drafts:[]}}))
  await check.route('**/api/automation-control',route=>route.fulfill({json:automation}))
  await check.route('**/api/schedule-events',route=>route.fulfill({json:{status:'ready',mower_id:mower.id,automation,
    conflicts:[],events:[event],history_truncated:false}}))
  await check.route('**/api/weather-rule/preview',route=>{
    requests.push({type:'preview',body:route.request().postDataJSON()})
    return route.fulfill({json:{...assessment,mower_id:mower.id}})
  })
  await check.route('**/api/weather-rule*',route=>{
    const url=new URL(route.request().url())
    if(url.pathname!=='/api/weather-rule')return route.fallback()
    if(route.request().method()==='POST'){
      const body=route.request().postDataJSON()
      requests.push({type:'save',body})
      const {expected_mower_id,expected_revision,...rule}=body
      if(expected_mower_id!==mower.id||expected_revision!==saved.revision){
        return route.fulfill({status:400,json:{detail:'The weather rule changed. Reload it before saving.'}})
      }
      saved={...saved,revision:saved.revision+1,rule,last_check:rule.enabled?{...assessment,status:'blocked',
        message:'This window overlaps a scheduled event for the mower.',trigger_message:assessment.message}:null}
    }else if(url.searchParams.get('expected_mower_id')!==mower.id){
      return route.fulfill({status:400,json:{detail:'Wrong mower'}})
    }
    return route.fulfill({json:saved})
  })

  const panel=check.getByRole('region',{name:'Rain and frost',exact:true})
  const enable=panel.getByLabel('Enable automatic parking',{exact:true})
  const save=panel.getByRole('button',{name:'Save weather rule',exact:true})
  const preview=panel.getByRole('button',{name:'Check forecast',exact:true})
  async function openRules(){
    await check.goto(`${baseUrl}/#/automations`,{waitUntil:'domcontentloaded'})
    await check.getByRole('region',{name:'Recovery policy dry run',exact:true}).waitFor()
    if(await panel.count()!==1)throw new Error('The automations screen has no rain and frost rule editor')
    await panel.getByText('Rain and frost rules',{exact:true}).click()
    await panel.getByRole('form',{name:'Rain and frost rule',exact:true}).waitFor()
  }
  try {
    await openRules()
    if(await enable.isChecked()||await save.isEnabled()||await preview.isEnabled())throw new Error('An empty rule was actionable')
    const lat=panel.getByLabel('Forecast latitude',{exact:true}),lon=panel.getByLabel('Forecast longitude',{exact:true})
    await lat.fill('39.781')
    await lon.fill('-89.65')
    if(await save.isEnabled()||await preview.isEnabled())throw new Error('An overly precise forecast point was accepted')
    await lat.fill('39.78')
    await preview.click()
    await panel.getByText('Forecast preview',{exact:true}).waitFor()
    await panel.getByText(/Rain and showers 0.8 mm/).waitFor()
    await panel.getByText(/Proposed hold until/).waitFor()
    if(requests.length!==1||requests[0].type!=='preview'||requests[0].body.enabled||
       requests[0].body.latitude!==39.78||requests[0].body.longitude!==-89.65||saved.revision!==0){
      throw new Error('Preview did more than check the draft forecast')
    }

    await enable.check()
    await save.click()
    await panel.getByText('Weather rule saved and enabled.',{exact:true}).waitFor()
    await panel.getByText('Hold skipped',{exact:true}).waitFor()
    await panel.getByText('This window overlaps a scheduled event for the mower.',{exact:true}).waitFor()
    await check.getByRole('region',{name:'Automation activity',exact:true}).getByText(event.weather.message,{exact:true}).waitFor()
    await check.goto('about:blank')
    await check.setViewportSize({width:390,height:844})
    await openRules()
    if(!await enable.isChecked()||await lat.inputValue()!=='39.78')throw new Error('The saved rule was not restored after reload')
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('The rule editor overflows the phone screen')
    await enable.uncheck()
    await save.click()
    await panel.getByText('Weather rule saved and disabled.',{exact:true}).waitFor()
    if(requests.length!==3||requests[1].type!=='save'||requests[2].type!=='save'||!requests[1].body.enabled||
       requests[2].body.enabled||requests[2].body.expected_revision!==1||unexpectedWrites.length){
      throw new Error('Enable and disable sent unexpected requests')
    }
    return {scope:'isolated browser fixtures',disabledByDefault:true,approximatePointValidated:true,previewDoesNotSave:true,
      optInAndDisable:true,savedRuleReloaded:true,forecastReasonInActivity:true,blockedReasonVisible:true,
      mobileOverflow:false,mowerWrites:0}
  }finally{await check.close()}
}
