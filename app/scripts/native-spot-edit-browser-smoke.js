/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  let tick=Date.now(),phone=false,gets=0,nativeGets=0,oldWorkspace,oldReport,pendingWrite
  let heldWorkspace,heldReport,heldWrite
  const requestsHeld=Promise.all([new Promise(resolve=>{heldWorkspace=resolve}),new Promise(resolve=>{heldReport=resolve}),
    new Promise(resolve=>{heldWrite=resolve})])
  const stamp=()=>new Date(tick+=1000).toISOString()
  const setting=(id,label,value,display)=>({id,label,value,display,kind:typeof value==='boolean'?'boolean':'enum',
    availability:'reported',choices:typeof value==='number'?['Very low','Low','Medium','High','Very high'].map((label,value)=>({label,value})):[]})
  const reportFor=value=>{
    const at=stamp()
    return {status:'ready',mower_id:'fixture',main_version:'40.16_Main-App-P21NA_112.3',freshness:'recent',fresh_for_ms:90000,
      capture:{started_at:at,finished_at:at,sha256:String(value).repeat(64)},groups:[{
        id:'spot_cutting',label:'Automatic spot cutting',available:true,availability_source:'flag',read_at:at,
        settings:[setting('spot_cutting_enabled','Automatic spot cutting',false,'Disabled'),
          setting('spot_cutting_sensitivity','Sensitivity',value,['Very low','Low','Medium','High','Very high'][value])]}]}
  }
  let report=reportFor(0)
  let workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:stamp(),source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_settings:{configured:true,busy:false}}
  const result=(body,status,observed,requiresRead=false)=>({id:body.request_id,mower_id:'fixture',kind:'SetNativeSpotSensitivity',
    params:{expected_value:body.expected_value,expected_enabled:body.expected_enabled,value:body.value},status,
    message:status==='uncertain'?'The write acknowledgement is unavailable. The request was not retried.':
      status==='not_sent'?'No change sent. The configuration changed. Read its current values and review the edit.':
      'The mower acknowledged the sensitivity request. Readback matches the requested stored value.',
    created_at:stamp(),native_verification:{matches:observed===null?null:observed===body.value,before_value:body.expected_value,
      after_value:observed,after_display:observed===null?'Unavailable':['Very low','Low','Medium','High','Very high'][observed],
      observed_at:observed===null?null:report.capture.finished_at,requires_read:requiresRead,completed_at:stamp(),report_sha256:null}})
  const answer=async(route,command,next)=>{
    workspace={...workspace,commands:[command,...workspace.commands],native_settings_update:{command_id:command.id,report:next}}
    await route.fulfill({json:workspace})
  }
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the native sensitivity fixture.'}})
    })
    await check.route('**/api/workspace',route=>{
      gets++
      if(gets===2){oldWorkspace=route;heldWorkspace();return}
      return route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}})
    })
    await check.route('**/api/native-settings?*',route=>{
      nativeGets++
      if(nativeGets===2){oldReport=route;heldReport();return}
      return route.fulfill({json:report})
    })
    await check.route('**/api/native-settings/spot-sensitivity',async route=>{
      const body=route.request().postDataJSON()
      if(route.request().method()!=='POST'||body.expected_mower_id!=='fixture'||body.expected_enabled!==false||
        !/^[0-9a-f-]{36}$/.test(body.request_id)||typeof body.expected_value!=='number'||typeof body.value!=='number')
        unexpected.push('invalid native setting request')
      writes.push(body)
      if(writes.length===1){pendingWrite=route;heldWrite();return}
      if(writes.length===2)return answer(route,result(body,'uncertain',null,true),null)
      if(writes.length===3){report=reportFor(1);return answer(route,result(body,'not_sent',1),report)}
      unexpected.push('extra native write');return route.fulfill({status:400,json:{detail:'Unexpected submission'}})
    })
    await check.route('**/api/native-settings/spot-sensitivity/*/verify',async route=>{
      if(JSON.stringify(route.request().postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid verification')
      const command=workspace.commands[0]
      report=reportFor(4)
      const updated={...command,native_verification:{...command.native_verification,matches:true,after_value:4,
        after_display:'Very high',observed_at:report.capture.finished_at,requires_read:false,completed_at:stamp()}}
      workspace={...workspace,commands:[updated,...workspace.commands.slice(1)],native_settings_update:{command_id:command.id,report}}
      return route.fulfill({json:workspace})
    })
    await check.clock.install()
    await check.goto(`${baseUrl}/#/mower`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Nearby mowing and accessory settings',exact:true})
    await panel.getByText('Very low',{exact:true}).first().waitFor()
    const select=panel.getByRole('combobox',{name:'Spot sensitivity',exact:true}),apply=panel.getByRole('button',{name:'Apply sensitivity',exact:true})
    await select.waitFor().catch(()=>{throw new Error('Native settings have no spot sensitivity editor')})
    if(await select.inputValue()!=='0'||!await apply.isDisabled()||writes.length)throw new Error('Zero or passive opening changed the setting')
    await select.selectOption('3')
    await select.evaluate(element=>{element.form.requestSubmit();element.form.requestSubmit()})
    await check.waitForFunction(()=>document.querySelector('.native-spot-editor select')?.disabled===true)
    await check.clock.fastForward(10050)
    let timeout
    try{await Promise.race([requestsHeld,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(new Error(`Missing held request: workspace ${gets}, native ${nativeGets}, writes ${writes.length}`)),5000)})])}
    finally{clearTimeout(timeout)}
    if(!oldWorkspace||!oldReport||!pendingWrite)throw new Error('The stale-response fixture did not hold its requests')
    const staleReport=report,staleWorkspace=workspace
    report=reportFor(3)
    await answer(pendingWrite,result(writes[0],'accepted',3),report)
    await panel.getByText('Value verified',{exact:true}).waitFor()
    await oldWorkspace.fulfill({json:staleWorkspace});await oldReport.fulfill({json:staleReport})
    await check.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
    if(await select.inputValue()!=='3'||writes.length!==1)throw new Error('A stale response or duplicate gesture replaced the verified edit')
    await select.selectOption('4');await apply.click()
    await panel.getByText(/write acknowledgement is unavailable/).waitFor()
    if(!await select.isDisabled())throw new Error('An unknown outcome allowed another edit before reading')
    await panel.getByRole('button',{name:'Check reported setting',exact:true}).click()
    await panel.getByText('Value verified',{exact:true}).waitFor()
    if(await select.inputValue()!=='4'||await select.isDisabled()||writes.length!==2)throw new Error('Read-only verification resubmitted or failed to unlock the editor')
    await select.selectOption('2');await apply.click()
    await panel.getByText(/No change sent. The configuration changed/).waitFor()
    if(await select.inputValue()!=='1'||writes[0].expected_value!==0||writes[1].expected_value!==3||writes[2].expected_value!==4)
      throw new Error('A changed preflight did not replace the reviewed value')
    await panel.evaluate(element=>element.scrollIntoView({block:'start'}))
    await check.screenshot({path:'private/test-workspaces/native-spot-edit-20261110-desktop.png',animations:'disabled'})
    phone=true
    await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await select.count()||await panel.getByRole('button',{name:'Check reported setting',exact:true}).count())throw new Error('Phone exposed the PC Bluetooth editor')
    await panel.evaluate(element=>element.scrollIntoView({block:'start'}))
    await check.screenshot({path:'private/test-workspaces/native-spot-edit-20261110-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)||errors.length||unexpected.length)throw new Error(JSON.stringify({errors,unexpected,overflow:true}))
    return {scope:'Simulated browser settings; all network intercepted',zeroRetained:true,singleSubmit:true,
      staleWorkspaceAndCacheIgnored:true,unknownBlocksEditing:true,verificationReadOnly:true,changedPreflightReplacesDraft:true,
      phoneCachedOnly:true,explicitWriteRequests:writes.length,mobileOverflow:false}
  }finally{await check.close()}
}
