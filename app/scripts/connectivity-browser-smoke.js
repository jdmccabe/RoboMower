/* eslint-disable no-unused-expressions -- Function expression consumed by isolated runner. */
async (page,baseUrl,fixtures)=>{
  const check=await page.context().newPage(),errors=[],posts=[]
  check.on('pageerror',error=>errors.push(error.message))
  const mid=fixtures.connected.mower_id,now=new Date().toISOString()
  let sample=fixtures.connected,phone=false,fail=false,busy=false
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:mid,name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},mowers:[],commands:[],recording:{active:false,count:0}}
  try{
    await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Outside connection fixture.'}}))
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{}),
      nearby_connectivity:{configured:true,busy}}}))
    await check.route('**/api/native-connectivity?*',route=>route.fulfill({json:sample}))
    await check.route('**/api/native-connectivity/read',async route=>{
      const body=route.request().postDataJSON();posts.push(body)
      if(JSON.stringify(body)!==JSON.stringify({expected_mower_id:mid}))throw new Error('Read scope changed')
      await new Promise(resolve=>setTimeout(resolve,100))
      return fail?route.fulfill({status:400,json:{detail:'The connection read failed; previous report retained.'}}):route.fulfill({json:sample})
    })
    await check.goto(`${baseUrl}/#/connections`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Nearby mower connections',exact:true})
    await panel.getByText('-73 dBm',{exact:true}).waitFor()
    await panel.getByText('Operator',{exact:true}).waitFor();await panel.getByText('3600 s',{exact:true}).waitFor()
    await panel.getByText(/IP-address getter requires advanced access/).waitFor()
    if(posts.length)throw new Error('Page opened a physical read')
    const read=panel.getByRole('button',{name:'Read nearby connection status',exact:true})
    await read.dblclick();await read.waitFor({state:'visible'})
    if(posts.length!==1)throw new Error('Double click repeated the read')
    fail=true;await read.click();await panel.getByRole('alert').getByText(/previous report retained/).waitFor()
    await panel.getByText('-73 dBm',{exact:true}).waitFor()
    sample=fixtures.disconnected;await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Not connected',{exact:true}).waitFor();await panel.getByText('Unknown code 77',{exact:true}).waitFor()
    await panel.getByText('Out of range (255 %)',{exact:true}).waitFor()
    if(await panel.getByText('-73 dBm',{exact:true}).count())throw new Error('Disconnected RSSI looked usable')
    sample=fixtures.stale;await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    sample=fixtures.clock;await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('PC capture clock mismatch',{exact:true}).waitFor()
    sample=fixtures.wrong_mower;await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByRole('alert').getByText(/selected mower changed/).waitFor()
    if(await panel.getByText('-73 dBm',{exact:true}).count())throw new Error('Wrong mower readings shown')
    sample=fixtures.connected;busy=true;await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('-73 dBm',{exact:true}).waitFor();if(await read.isEnabled())throw new Error('Active nearby job did not disable read')
    await panel.screenshot({path:'private/test-workspaces/connectivity-20261112-desktop.png',animations:'disabled'})
    phone=true;busy=false;const count=posts.length
    await check.setViewportSize({width:390,height:844});await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('-73 dBm',{exact:true}).waitFor()
    if(await panel.locator('button,input,select,textarea').count()||posts.length!==count||errors.length)throw new Error('Phone read controls, implicit write or browser error')
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone connection report overflow')
    await panel.screenshot({path:'private/test-workspaces/connectivity-20261112-phone.png',animations:'disabled'})
    return {scope:'Backend-validated synthetic reports; all network intercepted',passiveOpen:true,explicitTenGetterRead:true,
      duplicateReadBlocked:true,failedReadRetainsSample:true,disconnectedSignalSuppressed:true,unknownCodeVisible:true,
      outOfRangeVisible:true,staleAndFutureClockVisible:true,wrongMowerCleared:true,nativeBusyBlocked:true,phoneCachedOnly:true,mobileOverflow:false}
  }finally{await check.close()}
}
