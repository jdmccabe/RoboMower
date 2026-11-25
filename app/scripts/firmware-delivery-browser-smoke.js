/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage(),errors=[],writes=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),digest='0ec500488b7d636d635343cae0c2ccfb9d771582010e3ca7a86fb71c8a28ba45'
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},mowers:[],commands:[],recording:{active:false,count:0}}
  let report={status:'ready',mower_id:'fixture',jobs:[],native_busy:false,execution_available:true,wifi_delivery_available:true,
    saved_pin:{saved:false,error:null}},phone=false,failReview=false
  try{
    await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Outside Wi-Fi delivery fixture.'}}))
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-jobs?*',route=>route.fulfill({json:report}))
    await check.route('**/api/firmware-jobs/review-wifi',route=>{
      const body=route.request().postDataJSON();writes.push({kind:'review',body})
      if(body.expected_mower_id!=='fixture'||body.network.bind!=='192.168.1.10'||body.network.client_ip!=='192.168.1.20'||body.network.port!==18443)
        throw new Error('Reviewed LAN scope changed')
      if(failReview)return route.fulfill({status:400,json:{detail:'Read a fresh matching firmware preflight before reviewing delivery.'}})
      const job={id:body.request_id,mode:body.mode,operation:'wifi_delivery',network:body.network,status:'review',revision:0,created_at:now,phase:null,
        expected_before_sha256:digest,expected_after_sha256:digest,worker_attempts:0,worker_pid:null,last_error:null,steps:{}}
      report={...report,jobs:[job,...report.jobs]};return route.fulfill({json:report})
    })
    await check.route('**/api/firmware-jobs/start-wifi',async route=>{
      const body=route.request().postDataJSON();writes.push({kind:'start',hasPin:body.pin==='7319',remember:body.remember_pin})
      if(body.expected_mower_id!=='fixture'||body.pin!=='7319'||!body.safe_space||!body.pico_detached||!body.keep_stopped||!body.remember_pin)
        throw new Error('Private delivery start differs')
      report={...report,native_busy:true,jobs:report.jobs.map(job=>job.id===body.job_id?{...job,status:'reserved',revision:1,worker_attempts:1}:job)}
      await new Promise(resolve=>setTimeout(resolve,100));return route.fulfill({status:202,json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    const panel=check.getByRole('region',{name:'Firmware installation jobs',exact:true})
    await panel.getByText('Deliver signed packages over Wi-Fi',{exact:true}).click()
    const review=panel.getByRole('button',{name:'Review restore file delivery',exact:true})
    if(await review.isEnabled()||writes.length)throw new Error('Unconfigured delivery enabled or page wrote on load')
    await panel.getByLabel('PC LAN IPv4 address',{exact:true}).fill('192.168.1.10')
    await panel.getByLabel('Mower LAN IPv4 address',{exact:true}).fill('192.168.1.20')
    failReview=true;await review.click()
    await panel.getByRole('alert').getByText(/fresh matching firmware preflight/).waitFor()
    if(await panel.getByRole('button',{name:'Deliver and verify signed files',exact:true}).count())throw new Error('Failed review exposed delivery')
    failReview=false;await review.click()
    const submit=panel.getByRole('button',{name:'Deliver and verify signed files',exact:true})
    if(await submit.isEnabled())throw new Error('Delivery enabled before setup confirmation')
    const fieldset=panel.locator('fieldset')
    for(const name of ['The mower is in a safe space; wheel and blade motion is permitted.','The Pico and its signal leads are completely disconnected.',
      'I will keep the mower stopped and preserve power during the test.'])await fieldset.getByRole('checkbox',{name,exact:true}).check()
    const pin=fieldset.getByLabel('Mower PIN for the Wi-Fi connection',{exact:true})
    if(await pin.getAttribute('type')!=='password')throw new Error('PIN is not masked')
    await pin.fill('731');if(await submit.isEnabled())throw new Error('Partial PIN enabled delivery')
    await pin.fill('7319');await fieldset.getByRole('checkbox',{name:/Save this PIN with Windows encryption/}).check()
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Delivery review overflowed at phone width')
    await panel.screenshot({path:'private/test-workspaces/firmware-delivery-20261112-small-pc.png',animations:'disabled'})
    await submit.dblclick()
    await panel.getByRole('status').getByText(/no installation was requested/).waitFor()
    if(writes.filter(row=>row.kind==='start').length!==1)throw new Error('Double click repeated the upload')
    if(await panel.locator('input[type=password]').count())throw new Error('Submitted PIN input remained visible')
    report={...report,native_busy:false,jobs:report.jobs.map((job,i)=>i===0?{...job,status:'verified',delivery:'already_cached',verified_image_sha256:digest}:job)}
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('The exact files were already cached; verified over Bluetooth without a Wi-Fi transfer.',{exact:true}).waitFor()
    await panel.getByText('Signed files verified',{exact:true}).waitFor()
    report={...report,jobs:report.jobs.map((job,i)=>i===0?{...job,delivery:'wifi_uploaded'}:job)}
    phone=true;const count=writes.length;await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Signed files uploaded over Wi-Fi and independently verified.',{exact:true}).waitFor()
    const details={storage:{total:14000000,used:10000000,blocks:448,free_blocks:5,allocated_pages:20000,deleted_pages:7000,retval:0},
      write_limit:{native_bytes:2018,used_bytes:1800},last_write:{offset:160200,requested_bytes:1800,response_received:true,
        native_result:0,reply_bytes:4,returned_length:1799,acknowledged:false}}
    report={...report,jobs:report.jobs.map((job,i)=>i===0?{...job,status:'uncertain',last_error:'connection_lost',
      delivery:undefined,verified_image_sha256:undefined,phase:'transfer',steps:{preflight:{status:'completed',attempts:1},
        listener:{status:'completed',attempts:1},redirect:{status:'completed',attempts:1},transfer:{status:'claimed',attempts:1}},
      transfer_diagnostics:details}:job)}
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Transfer details',{exact:true}).click()
    await panel.getByText('The last write was refused or returned a different length.',{exact:true}).waitFor()
    await panel.getByText('1,799 bytes',{exact:true}).waitFor()
    await panel.getByText('5 / 448',{exact:true}).waitFor()
    await panel.getByRole('heading',{name:'Restore file delivery',exact:true}).waitFor()
    await panel.getByText('Needs review',{exact:true}).waitFor()
    if(await panel.getByText('Signed files uploaded over Wi-Fi and independently verified.',{exact:true}).count())throw new Error('Failed delivery claimed verified files')
    await panel.screenshot({path:'private/test-workspaces/firmware-transfer-failure-20261114.png',animations:'disabled'})
    details.last_write={...details.last_write,response_received:false,native_result:null,reply_bytes:null,returned_length:null}
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Transfer details',{exact:true}).click()
    await panel.getByText('No write reply was received. The amount written is unknown.',{exact:true}).waitFor()
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Transfer diagnostics overflowed at phone width')
    if(await panel.locator('button,input,select,textarea').count()||writes.length!==count||errors.length)throw new Error('Phone controls, implicit request or browser error')
    return {scope:'Static app and simulated API only; no mower',explicitReview:true,privateLanScope:true,maskedPin:true,
      partialPinBlocked:true,threeConfirmations:true,duplicateStartBlocked:true,requestNotInstallation:true,cachedVsUploaded:true,phoneCachedOnly:true,
      failedWriteDetails:true,lostReplyUnknown:true,failedJobStillUnresolved:true,mobileOverflow:false}
  }finally{await check.close()}
}
