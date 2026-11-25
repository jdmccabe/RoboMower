/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),old=new Date(Date.now()-3600000).toISOString()
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_security:{configured:true,busy:false}}
  const values=[
    ['pin_after_stop','Theft protection','Require PIN after STOP',false,'Disabled'],
    ['motion_alarm','Theft protection','Motion alarm',true,'Enabled'],
    ['stop_alarm','Theft protection','STOP alarm',false,'Disabled'],
    ['alarm_duration','Theft protection','Alarm duration',60,'60 s'],
    ['blocked_time','Theft protection','Remaining login block',0,'0 s'],
    ['motion_alarm_state','Alarm status','Motion alarm state',0,'Idle'],
    ['geofence_alarm_state','Alarm status','GeoFence alarm state',3,'Disabled'],
    ['stop_alarm_state','Alarm status','STOP alarm state',0,'Idle'],
    ['security_error','Alarm status','Security error',0,'No message'],
    ['alarm_status','Alarm status','Alarm status',null,'Unavailable'],
    ['geofence_available','GeoFence','Available',true,'Yes'],
    ['geofence_enabled','GeoFence','Enabled',false,'Disabled'],
    ['center_settable','GeoFence','Center can be set',true,'Yes'],
    ['radius_raw','GeoFence','Radius (settings field; units unspecified)',500,'500'],
    ['longitude','GeoFence','Reported center longitude',-89.5012345,'-89.5012345°'],
    ['latitude','GeoFence','Reported center latitude',43.0123456,'43.0123456°'],
    ['radius','GeoFence','Radius',500,'500 m'],
    ['geofence_state','GeoFence','State',0,'Inside'],
    ['geofence_status','GeoFence','Status',0,'Outside'],
    ['clock','Mower identity and clock','Reported mower clock',0,'1970-01-01 00:00:00'],
    ['mower_name','Mower identity and clock','Mower name','Mäher 草🌱','Mäher 草🌱'],
  ]
  const rows=values.map(([id,group,label,value,display])=>({id,group,label,value,display,units:'',raw_value:value,raw_units:'',
    read_at:value===null?null:old,availability:value===null?'unavailable':'reported'}))
  const initial={status:'ready',mower_id:'fixture',main_version:'40.16_Main-App-P21NA_112.3',freshness:'stale',fresh_for_ms:0,
    capture:{started_at:old,finished_at:old,sha256:'a'.repeat(64)},clock_timezone:'unverified',rows}
  let report=initial,reads=0,phone=false
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the security fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/native-security?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')unexpected.push('wrong selected mower')
      return route.fulfill({json:report})
    })
    await check.route('**/api/native-security/read',route=>{
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid read')
      reads++
      if(reads===2)return route.fulfill({status:502,json:{detail:'The nearby read failed. The previous report was retained.'}})
      report={...initial,freshness:'recent',fresh_for_ms:90000,capture:{...initial.capture,started_at:now,finished_at:now},
        rows:initial.rows.map(row=>reads===3&&row.id==='mower_name'?{...row,value:'',display:'Empty name'}:
          reads===3&&row.id==='geofence_state'?{...row,value:127,display:'Unknown code 127',availability:'unknown_code'}:
          reads===3&&row.id==='radius'?{...row,value:0,display:'Out of range (0 m)',availability:'out_of_range'}:row)}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/settings`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Mower security and clock',exact:true})
    await panel.waitFor().catch(()=>{throw new Error(errors[0]??'Settings has no security panel')})
    for(const value of ['Mäher 草🌱','-89.5012345°','43.0123456°','Inside','Outside','1970-01-01 00:00:00','Unavailable','Last saved read'])
      await panel.getByText(value,{exact:true}).waitFor()
    await panel.getByText(/Other PIN prompts can have separate causes/).waitFor()
    await panel.getByText(/timezone is unverified/).waitFor()
    if(await panel.locator('.definition-pair').count()!==21)throw new Error('The full report was not displayed')
    if(reads)throw new Error('Opening Settings started a physical read')
    if(await panel.locator('input,select').count())throw new Error('Security edits were offered')
    await panel.screenshot({path:'private/test-workspaces/security-20261111-desktop.png',animations:'disabled'})
    const button=panel.getByRole('button',{name:'Read nearby security',exact:true})
    await button.click();await panel.getByText('Recent read',{exact:true}).waitFor()
    await button.click();await panel.getByRole('alert').getByText(/previous report was retained/).waitFor()
    await panel.getByText('Mäher 草🌱',{exact:true}).waitFor()
    await button.click()
    for(const value of ['Empty name','Unknown code 127','Out of range (0 m)'])await panel.getByText(value,{exact:true}).waitFor()
    phone=true;report={...report,fresh_for_ms:2000}
    await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await button.count())throw new Error('The phone offered the PC physical reader')
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/security-20261111-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone security view overflowed')
    if(reads!==3||unexpected.length||errors.length)throw new Error('Unexpected physical reads, commands or browser errors')
    return {scope:'Isolated browser with simulated security reports',reportedFields:21,unicodeVisible:true,coordinateScaleVisible:true,
      zeroClockPreserved:true,clockTimezoneUnverified:true,geofenceEnumsDistinct:true,emptyAndUnavailableDistinct:true,
      unknownCodeVisible:true,outOfRangeVisible:true,failedReadRetainedSample:true,cachedOpen:true,explicitReads:reads,
      phoneCachedOnly:true,freshnessExpires:true,mobileOverflow:false,noMowerCommands:true}
  }finally{await check.close()}
}
