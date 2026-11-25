/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl)=>{
  const check=await page.context().newPage()
  const errors=[],unexpected=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=new Date().toISOString(),old=new Date(Date.now()-3600000).toISOString()
  const version='40.16_Main-App-P21NA_112.3'
  const workspace={mode:'live',snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'440 iQ'},
    observed_at:now,source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0},nearby_firmware_inventory:{configured:true,busy:false}}
  const inventory={source:'current_capture',read_at:old,main_version:version,node_count:2,refreshed:false,nodes:[
    {index:0,stable:true,name:'Main',node_type:40,board_type:'18.1',serial_number:'BOARD-1',application_version:version,boot_version:'Main-Boot-4.0'},
    {index:1,stable:true,name:'WifiBle',node_type:58,board_type:'0.0',serial_number:'',application_version:'WifiBle-3.2',boot_version:null},
  ]}
  const initial={status:'ready',mower_id:'fixture',main:{version,package:'112.3',read_at:old},
    inventory_status:'ready',inventory,freshness:'stale',fresh_for_ms:0,
    capture:{started_at:old,finished_at:old,sha256:'a'.repeat(64)},
    baseline:{verified_date:'2026-11-09',image_sha256:'b'.repeat(64),image_bytes:2097152,current_image_verified:false}}
  let report=initial,reads=0,phone=false
  try{
    await check.route('**/api/**',route=>{
      if(route.request().method()!=='GET')unexpected.push(new URL(route.request().url()).pathname)
      return route.fulfill({status:404,json:{detail:'Outside the firmware inventory fixture.'}})
    })
    await check.route('**/api/workspace',route=>route.fulfill({json:{...workspace,...(phone?{access_role:'phone'}:{})}}))
    await check.route('**/api/firmware-inventory?*',route=>{
      if(new URL(route.request().url()).searchParams.get('expected_mower_id')!=='fixture')unexpected.push('wrong selected mower')
      return route.fulfill({json:report})
    })
    await check.route('**/api/firmware-inventory/read',route=>{
      const request=route.request()
      if(request.method()!=='POST'||JSON.stringify(request.postDataJSON())!=='{"expected_mower_id":"fixture"}')unexpected.push('invalid capture request')
      reads++
      if(reads===3)return route.fulfill({status:502,json:{detail:'The nearby read failed. The previous report was retained.'}})
      report=reads===1?{...initial,freshness:'recent',fresh_for_ms:90000,main:{...initial.main,read_at:now},
        inventory:{...inventory,read_at:now},capture:{...initial.capture,started_at:now,finished_at:now}}:
        {...report,main:{version:'40.16_Main-App-P21NA_113.0',package:null,read_at:now},inventory_status:'unsupported_version',
          inventory:{...report.inventory,source:'previous_capture'}}
      return route.fulfill({json:report})
    })
    await check.goto(`${baseUrl}/#/firmware`,{waitUntil:'domcontentloaded'})
    await check.getByRole('heading',{name:'Firmware',exact:true}).waitFor()
    const panel=check.getByRole('region',{name:'Installed firmware and board inventory',exact:true})
    await panel.waitFor().catch(()=>{throw new Error(errors[0]??'Firmware has no installed inventory panel')})
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    const radio=panel.getByRole('row',{name:/WifiBle/})
    await radio.getByText('0.0',{exact:true}).waitFor()
    await radio.getByText('Empty',{exact:true}).waitFor()
    await radio.getByText('Unavailable',{exact:true}).waitFor()
    await panel.getByText('Project research reference',{exact:true}).click()
    await panel.getByText('Not measured',{exact:true}).waitFor()
    if(reads)throw new Error('Opening Firmware started a nearby capture')
    const button=panel.getByRole('button',{name:'Read nearby firmware inventory',exact:true})
    await button.click()
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await button.click()
    await panel.getByText(/Previous inventory read/).waitFor()
    const main=panel.getByRole('definition').filter({hasText:'40.16_Main-App-P21NA_113.0'})
    await main.waitFor()
    await panel.getByText(/matching inventory schema/).waitFor()
    await button.click()
    await panel.getByRole('alert').getByText(/previous report was retained/).waitFor()
    await main.waitFor()
    await radio.getByText('0.0',{exact:true}).waitFor()
    phone=true
    report={...report,fresh_for_ms:2000}
    await check.setViewportSize({width:390,height:844})
    await check.reload({waitUntil:'domcontentloaded'})
    await panel.getByText('Recent read',{exact:true}).waitFor()
    await panel.getByText('Read a new sample from the PC.',{exact:true}).waitFor()
    if(await button.count())throw new Error('The phone offered the PC nearby reader')
    await panel.getByText('Last saved read',{exact:true}).waitFor()
    await panel.getByText('Project research reference',{exact:true}).click()
    await panel.getByText('Not measured',{exact:true}).waitFor()
    await panel.screenshot({path:'private/test-workspaces/firmware-inventory-20261110-phone.png',animations:'disabled'})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('The phone firmware view overflowed')
    if(reads!==3||unexpected.length||errors.length)throw new Error('Unexpected reads, mower commands or browser errors')
    return {scope:'Isolated browser with simulated inventory reports',cachedOpen:true,zeroBoardRevisionPreserved:true,
      emptyAndUnavailableDistinct:true,previousInventoryDated:true,changedMainReported:true,failedReadRetainedReport:true,
      currentHashNotMeasured:true,explicitReads:reads,noMowerCommands:true,phoneCachedOnly:true,freshnessExpires:true,mobileOverflow:false}
  }finally{await check.close()}
}
