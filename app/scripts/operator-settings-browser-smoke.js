/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  let tick=Date.now(),sequence=0,phone=false,verifyReads=0,forgot=0,held
  let signalHeld
  const firstHeld=new Promise(resolve=>{signalHeld=resolve})
  const stamp=()=>new Date(tick+=1000).toISOString()
  const labels={lighting_scheme:'Lighting schedule',error_flashing:'Flash on error',automatic_timer_enabled:'Automatic timer',
    automatic_timer_sensitivity:'Sensitivity',eco_mode:'ECO mode',mower_house:'Mower-house configured',
    spot_cutting_enabled:'Automatic spot cutting',spot_cutting_sensitivity:'Sensitivity'}
  const current={lighting_scheme:1,error_flashing:true,automatic_timer_enabled:true,automatic_timer_sensitivity:2,
    eco_mode:true,mower_house:false,spot_cutting_enabled:false,spot_cutting_sensitivity:2}
  const choices=id=>id==='lighting_scheme'?['Always ON','Always OFF','Evening only','Evening & night']:
    ['Very low','Low','Medium','High','Very high']
  const display=(id,value)=>typeof value==='boolean'?(id==='mower_house'?['No','Yes']:['Disabled','Enabled'])[Number(value)]:choices(id)[value]
  const field=id=>({id,label:labels[id],value:current[id],display:display(id,current[id]),kind:typeof current[id]==='boolean'?'boolean':'enum',
    availability:'reported',choices:typeof current[id]==='boolean'?[]:choices(id).map((label,value)=>({label,value}))})
  const reportFor=()=>{
    const at=stamp()
    return {status:'ready',mower_id:'fixture',main_version:'40.16_Main-App-P21NA_112.3',freshness:'recent',fresh_for_ms:90000,
      capture:{started_at:at,finished_at:at,sha256:String(++sequence%10).repeat(64)},groups:[
        ['headlights','Headlights',['lighting_scheme','error_flashing']],['automatic_timer','Automatic timer',['automatic_timer_enabled','automatic_timer_sensitivity']],
        ['spot_cutting','Automatic spot cutting',['spot_cutting_enabled','spot_cutting_sensitivity']],['eco','Charging-station ECO',['eco_mode']],
        ['mower_house','Mower-house configuration',['mower_house']],
      ].map(([id,label,fields])=>({id,label,available:true,availability_source:['eco','mower_house'].includes(id)?'getter':'flag',read_at:at,settings:fields.map(field)}))}
  }
  let report=reportFor()
  let workspace={mode:'live',mowers:[],commands:[],native_owner_pin:{saved:false,error:null},nearby_settings:{configured:true,busy:false},recording:{active:false,count:0},
    snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},observed_at:stamp(),source_timestamp:Date.now(),connected:true,
      status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}}}
  const answer=async(route,body,mode='accepted')=>{
    const unknown=mode==='uncertain',rejected=mode==='not_sent'
    if(!rejected)current[body.setting]=body.value
    if(!unknown)report=reportFor()
    if(body.remember_pin&&!rejected)workspace.native_owner_pin={saved:true,error:null}
    const command={id:body.request_id,kind:'SetNativeOperatorSetting',params:{setting:body.setting,expected_value:body.expected_value,value:body.value},
      status:mode,message:unknown?'The setting acknowledgement is unavailable. The request was not retried.':rejected?
        'No setting change was sent. The owner PIN was rejected and was not retried.':'The mower acknowledged the setting request. Readback matches the requested stored value.',
      created_at:stamp(),owner_auth:{status:rejected?'rejected':'verified',logout_verified:true,saved_pin:!!body.remember_pin&&!rejected},
      native_verification:{setting:body.setting,matches:unknown?null:!rejected,before_value:body.expected_value,after_value:unknown?null:current[body.setting],
        after_display:unknown?'Unavailable':display(body.setting,current[body.setting]),observed_at:unknown?null:report.capture.finished_at,
        requires_read:unknown,completed_at:stamp(),report_sha256:null}}
    workspace={...workspace,commands:[command,...workspace.commands],native_settings_update:{command_id:command.id,report:unknown?null:report}}
    await route.fulfill({json:workspace})
  }
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the operator settings fixture'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/native-health?*',route=>route.fulfill({json:{status:'needs_read',mower_id:'fixture'}}))
    await check.route('**/api/native-settings?*',route=>route.fulfill({json:report}))
    await check.route('**/api/native-settings/operator-setting',async route=>{
      const body=route.request().postDataJSON();writes.push(body)
      if(body.expected_mower_id!=='fixture'||!body.request_id||typeof body.value!==typeof body.expected_value)unexpected.push('invalid native operator body')
      if(writes.length===1){held=route;signalHeld();return}
      return answer(route,body,writes.length===7?'uncertain':writes.length===8?'not_sent':'accepted')
    })
    await check.route('**/api/native-settings/operator-setting/*/verify',route=>{
      verifyReads++
      if(JSON.stringify(route.request().postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid read-only verification')
      report=reportFor();const previous=workspace.commands[0]
      const command={...previous,native_verification:{...previous.native_verification,matches:true,after_value:current[previous.params.setting],
        after_display:display(previous.params.setting,current[previous.params.setting]),observed_at:report.capture.finished_at,requires_read:false,completed_at:stamp()}}
      workspace={...workspace,commands:[command,...workspace.commands.slice(1)],native_settings_update:{command_id:command.id,report}}
      return route.fulfill({json:workspace})
    })
    await check.route('**/api/native-settings/operator-pin/forget',route=>{
      forgot++;workspace={...workspace,native_owner_pin:{saved:false,error:null}}
      return route.fulfill({json:workspace})
    })
    await check.goto(baseUrl+'/#/mower',{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Nearby mowing and accessory settings',exact:true})
    await panel.getByText('Always OFF',{exact:true}).first().waitFor()
    const pin=panel.getByLabel('Mower PIN',{exact:true})
    await pin.waitFor().catch(()=>{throw new Error('No owner PIN and operator setting editors are implemented')})
    if(await pin.getAttribute('type')!=='password'||await pin.getAttribute('autocomplete')!=='off'||writes.length)throw new Error('PIN is unmasked or opening wrote a setting')
    const select=id=>panel.getByRole('combobox',{name:`New ${labels[id].toLowerCase()}`,exact:true})
    const apply=id=>panel.getByRole('button',{name:`Apply ${labels[id].toLowerCase()}`,exact:true})
    const group=id=>panel.getByRole('region',{name:id,exact:true})
    const lighting=group('Headlights')
    await select('lighting_scheme').selectOption('0')
    if(!await apply('lighting_scheme').isDisabled())throw new Error('An operator change did not require PIN access')
    await pin.fill('8642');await panel.getByRole('checkbox',{name:'Save PIN on this PC after verified login',exact:true}).check()
    await select('lighting_scheme').evaluate(element=>{element.form.requestSubmit();element.form.requestSubmit()})
    await check.waitForFunction(()=>document.querySelector('.native-owner-pin input[type=password]')?.value==='')
    let timeout
    try{await Promise.race([firstHeld,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(new Error('No native operator request was held')),5000)})])}
    finally{clearTimeout(timeout)}
    if(!held||writes.length!==1)throw new Error('Duplicate submission or missing held request')
    await answer(held,writes[0])
    await panel.getByText('PIN saved on this PC.',{exact:true}).waitFor()
    await lighting.getByText('Always ON',{exact:true}).first().waitFor()
    if(writes[0].expected_value!==1||writes[0].value!==0||writes[0].pin!=='8642'||writes[0].remember_pin!==true||await pin.inputValue())throw new Error('Zero value, opt-in PIN save or PIN clearing failed')
    const changes=[['error_flashing',false],['automatic_timer_enabled',false],['automatic_timer_sensitivity',0],['eco_mode',false],['mower_house',true]]
    for(const [id,value] of changes){
      const card=group(id==='error_flashing'?'Headlights':id.startsWith('automatic_timer')?'Automatic timer':id==='eco_mode'?'Charging-station ECO':'Mower-house configuration')
      const picker=card.getByRole('combobox',{name:`New ${labels[id].toLowerCase()}`,exact:true})
      await picker.selectOption(String(value))
      const response=check.waitForResponse(response=>new URL(response.url()).pathname==='/api/native-settings/operator-setting')
      await card.getByRole('button',{name:`Apply ${labels[id].toLowerCase()}`,exact:true}).click()
      await (await response).finished()
      await card.locator('dt').filter({hasText:labels[id]}).locator('..').locator('dd').getByText(display(id,value),{exact:true}).waitFor()
    }
    if(writes.length!==6||writes.slice(1).some(body=>body.pin!==null||body.remember_pin!==false))throw new Error('Saved PIN was not reused without sending a fresh PIN')
    await select('eco_mode').selectOption('true');await apply('eco_mode').click()
    await panel.getByText(/setting acknowledgement is unavailable/).waitFor()
    if(!await select('eco_mode').isDisabled())throw new Error('Unknown outcome did not block further editing')
    await panel.getByRole('button',{name:'Check reported setting',exact:true}).click()
    await panel.getByText('Value verified',{exact:true}).waitFor()
    if(verifyReads!==1||writes.length!==7||await select('eco_mode').isDisabled())throw new Error('Verification retried the setter or did not unlock editing')
    await panel.getByRole('button',{name:'Forget saved PIN',exact:true}).click()
    await panel.getByRole('button',{name:'Forget saved PIN',exact:true}).waitFor({state:'detached'})
    await select('mower_house').selectOption('false')
    if(!await apply('mower_house').isDisabled()||forgot!==1)throw new Error('Forgetting the saved PIN still allowed an unauthenticated change')
    await pin.fill('8642');await apply('mower_house').click()
    await panel.getByText(/owner PIN was rejected/).waitFor()
    if(await pin.inputValue()||writes.length!==8)throw new Error('Rejected PIN was retained or retried')
    await panel.screenshot({path:'private/test-workspaces/operator-settings-20261110-desktop.png',animations:'disabled'})
    await panel.getByRole('group',{name:'Owner settings access',exact:true}).screenshot({path:'private/test-workspaces/operator-settings-pin-20261110-desktop.png',animations:'disabled'})
    await lighting.screenshot({path:'private/test-workspaces/operator-settings-headlights-20261110-desktop.png',animations:'disabled'})
    phone=true;await check.setViewportSize({width:390,height:844});await check.reload()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await pin.count()||await panel.getByRole('combobox').count()||await panel.getByRole('button',{name:'Check reported setting'}).count())throw new Error('Phone exposed PC credential or editing controls')
    await panel.screenshot({path:'private/test-workspaces/operator-settings-20261110-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)||errors.length||unexpected.length)throw new Error(JSON.stringify({errors,unexpected}))
    return {scope:'All requests intercepted; fixture PIN only',sixFieldsEdited:true,zeroAndFalsePreserved:true,
      maskedPin:true,optInSavedPin:true,pinClearedAfterSubmission:true,duplicateGestureOneRequest:true,savedPinReuse:true,
      unknownBlocksEditing:true,verificationReadOnly:true,forgetPin:true,rejectionVisibleNoRetry:true,phoneCachedOnly:true,
      writeRequests:writes.length,verificationReads:verifyReads,mobileOverflow:false}
  }finally{await check.close()}
}
