/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),reads=[],writes=[],errors=[]
  check.on('pageerror',error=>errors.push(error.message))
  check.on('request',request=>{
    const url=new URL(request.url())
    if (url.pathname.startsWith('/api/')&&request.method()!=='GET') writes.push(url.pathname)
  })
  const now=Date.now(),mower={id:'fixture',name:'Chart fixture',model:'440 iQ'}
  const snapshot={source:'cloud',observed_at:new Date(now).toISOString(),source_timestamp:now-1000,
    mower,connected:true,battery_percent:37,status:{state:'PAUSED',activity:'NOT_APPLICABLE',error_code:0},capabilities:{},
    positions:[],calendar:[],work_areas:[],statistics:{},settings:{},planner:{}}
  const workspace={mode:'live',snapshot,mowers:[mower],commands:[],recording:{active:false,count:4}}
  const doc={mower_id:mower.id,source:'cloud',truncated:false}
  const point=(x,value,break_before,quality='recorded',detail='Saved reading')=>({x,value,break_before,quality,detail})
  const battery={...doc,view:'battery',clock:'pc_receipt',series:[{key:'battery',label:'Battery',unit:'%',points:[
    point(now-180_000,0,true),point(now-120_000,37,false),point(now-60_000,null,true,'missing'),
    point(now,41,true,'limited','Repeated status timestamp.')] }]}
  const nearby={...doc,view:'nearby',clock:'getter_receipt',series:[
    {key:'roll',label:'Roll',unit:'°',points:[point(now-50,-1,true)]},
    {key:'left_wheel',label:'Left wheel speed',unit:'mm/s',points:[point(now-10,0,true),point(now,20,true)]},
  ]}
  const receiverTime=now-120_000
  const epos={...doc,view:'epos',clock:'getter_receipt',series:[
    {key:'reference_signal',label:'Reference station signal',unit:'%',points:[
      point(now-121_000,0,true),point(now-61_000,null,true,'missing','Getter reading unavailable.'),
      point(now-1000,75,true)]},
    {key:'rtk_solution',label:'RTK solution',unit:'state',states:{0:'no_fix',1:'float',2:'fix'},points:[
      point(now-121_000,0,true),point(now-61_000,1,true),point(now-1000,2,true)]},
    {key:'gps_accuracy',label:'GPS horizontal accuracy estimate',unit:'mm',points:[
      {...point(receiverTime+1000,1070,true),receiver_fix_time_ms:receiverTime}]},
  ]}
  const files=['a'.repeat(64),'b'.repeat(64)].map(sha256=>({sha256,imported_at:new Date(now).toISOString(),sample_count:2}))
  const boots=['c'.repeat(64),'d'.repeat(64)].map(id=>({id,last_upload_at:new Date(now).toISOString()}))
  const firstReceipt='2026-11-10T18:00:00.123456+00:00'
  const uploaded=(x,value,sequence,boot_tick_ms,boundary,missing)=>({
    ...point(x,value,boundary,'recorded','Raw onboard reading.'),sequence,boot_tick_ms,first_received_at:firstReceipt,
    ...(missing?{missing_sequences_before:missing}:{}),
  })
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unused synthetic endpoint'}}))
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  await check.route('**/api/history',route=>route.fulfill({json:{observations:[]}}))
  await check.route('**/api/telemetry-history?*',route=>{
    const query=new URL(route.request().url()).searchParams
    const view=query.get('view'),file=query.get('file_sha256'),boot=query.get('boot_session')
    reads.push({view,file,boot,source:query.get('expected_source'),id:query.get('expected_mower_id')})
    if (query.get('expected_source')!==workspace.snapshot.source||query.get('expected_mower_id')!==workspace.snapshot.mower.id) {
      return route.fulfill({status:400,json:{detail:'Unexpected workspace'}})
    }
    if (view==='battery') return route.fulfill({json:{...battery,source:workspace.snapshot.source,mower_id:workspace.snapshot.mower.id}})
    if (view==='nearby') return route.fulfill({json:nearby})
    if (view==='epos') return route.fulfill({json:epos})
    if (view==='native_logs') {
      const points=[uploaded(0,-1,'0','1000',true),uploaded(5000,0,'1','6000',false),
        uploaded(20000,2,'4','21000',true,'2')]
      return route.fulfill({json:{...doc,view,clock:'boot_elapsed',boot_sessions:[{...boots[0],application_restarts:42}],
        boot_session:boots[0].id,delivery:{samples_in_window:3,files_in_window:2,incomplete_samples:0},
        series:[{key:'roll',label:'Roll',unit:'°',points}]}})
    }
    if (view==='onboard') {
      if (file||boot&&!boots.some(item=>item.id===boot)) throw new Error('Wrong saved boot selection')
      const older=boot===boots[1].id
      const points=older?[uploaded(1,0,'0','0',true),uploaded(2,-20,'1','9007199254740993',true)]:[
        uploaded(0,0,'0','9007199254741393',true),uploaded(1000,-200,'1','9007199254742393',false),
        uploaded(4000,400,'4','9007199254745393',true,'2'),uploaded(5000,420,'5','9007199254746393',false),
      ]
      const boot_sampling=older?{adjacent_pairs:1,cadence_pairs:0,median_interval_ms:null,slowest_interval_ms:null,
        longest_run_ms:null,sequence_gaps:0,unreceived_sequences:'0',clock_breaks:0,
        pause_count:1,longest_pause_ms:'9007199254740993',pause_threshold_ms:180_000}:
        {adjacent_pairs:3,cadence_pairs:2,median_interval_ms:1000,slowest_interval_ms:1000,longest_run_ms:1000,
          sequence_gaps:1,unreceived_sequences:'2',clock_breaks:0,pause_count:0,longest_pause_ms:null,pause_threshold_ms:180_000}
      return route.fulfill({json:{...doc,view,clock:older?'boot_record_order':'boot_elapsed',boot_sessions:boots,
        boot_session:boot??boots[0].id,boot_info:{source_next_lower_bound:older?'2':'8',source_lost_lower_bound:older?'0':'1',
          unreceived_tail:older?'0':'2',counter_uncertainty_seen:!older},
        boot_sampling,
        series:[{key:'left_wheel',label:'Left wheel speed',unit:'mm/s',points},
          {key:'roll',label:'Roll',unit:'°',points:points.map(p=>({...p,value:p.value/100}))}]}})
    }
    const older=file===files[1].sha256
    const points=older?[{...point(1,2,true),raw_time_ms:110},{...point(2,1,true),raw_time_ms:20}]:
      [{...point(0,0,true),raw_time_ms:100},{...point(5000,1,true),raw_time_ms:5100}]
    return route.fulfill({json:{...doc,view:'collector',clock:older?'record_order':'native_elapsed',files,
      file_sha256:file??files[0].sha256,series:[{key:'slope',label:'Reported slope',unit:'°',points}]}})
  })
  try {
    await check.goto(`${baseUrl}/#/history`)
    const panel=check.getByRole('region',{name:'Sensor and health charts',exact:true})
    const source=panel.getByRole('combobox',{name:'Telemetry source',exact:true})
    const reading=panel.getByLabel('Selected reading',{exact:true})
    const slider=panel.getByRole('slider',{name:/Inspect reading/})
    const chart=panel.getByRole('img',{name:'Battery chart',exact:true})
    await chart.waitFor()
    if (await chart.locator('polyline').count()!==1||await chart.locator('circle').count()!==3) throw new Error('Cloud sample gaps or points were lost')
    await reading.getByText(/Limited evidence.*Repeated status timestamp/).waitFor()
    await slider.press('Home');await reading.getByText('0%',{exact:true}).waitFor()
    await slider.press('ArrowRight');await slider.press('ArrowRight');await reading.getByText('Unavailable',{exact:true}).waitFor()
    await source.selectOption('nearby')
    await panel.getByRole('combobox',{name:'Measurement',exact:true}).selectOption('left_wheel')
    const wheel=panel.getByRole('img',{name:'Left wheel speed chart',exact:true})
    await wheel.waitFor()
    if (await wheel.locator('polyline').count()) throw new Error('Separate nearby captures were joined')
    await check.setViewportSize({width:390,height:844})
    if (!await source.locator('option[value="epos"]').count()) throw new Error('EPOS history is missing from the source selector')
    await source.selectOption('epos')
    const signal=panel.getByRole('img',{name:'Reference station signal chart',exact:true})
    await signal.waitFor()
    if (await signal.locator('polyline').count()||await signal.locator('circle').count()!==2) {
      throw new Error('EPOS signal gaps or zero values were lost')
    }
    await slider.press('Home')
    await reading.getByText('0%',{exact:true}).waitFor()
    await slider.press('ArrowRight')
    await reading.getByText('Unavailable',{exact:true}).waitFor()
    const measurement=panel.getByRole('combobox',{name:'Measurement',exact:true})
    await measurement.selectOption('rtk_solution')
    const rtk=panel.getByRole('img',{name:'RTK solution chart',exact:true})
    await rtk.getByText('RTK float',{exact:true}).waitFor()
    await slider.press('ArrowLeft')
    await reading.getByText('RTK float',{exact:true}).waitFor()
    if (await rtk.locator('polyline').count()) throw new Error('Categorical states were interpolated')
    await panel.screenshot({path:'private/test-workspaces/epos-history-20261110-phone.png',animations:'disabled'})
    await measurement.selectOption('gps_accuracy')
    await reading.getByText('Receiver fix time (UTC)',{exact:true}).waitFor()
    await reading.getByText(new Date(receiverTime).toISOString(),{exact:true}).waitFor()
    await reading.getByText(new Date(receiverTime+1000).toISOString(),{exact:true}).waitFor()
    await source.selectOption('collector')
    const slope=panel.getByRole('img',{name:'Reported slope chart',exact:true})
    await slope.waitFor()
    await panel.getByText('Elapsed native time in this file window',{exact:true}).waitFor()
    await panel.getByRole('combobox',{name:'Saved collector file',exact:true}).selectOption(files[1].sha256)
    await panel.getByText('Record order in this file',{exact:true}).waitFor()
    await reading.getByText('20 ms',{exact:true}).waitFor()
    if (await slope.locator('polyline').count()) throw new Error('A native clock reset was joined')
    await source.selectOption('onboard')
    await panel.getByText('Elapsed in this boot window',{exact:true}).waitFor()
    const onboardWheel=panel.getByRole('img',{name:'Left wheel speed chart',exact:true})
    if (await onboardWheel.locator('polyline').count()!==2||await onboardWheel.locator('[data-sequence-gap="2"]').count()!==1) {
      throw new Error('An onboard sequence gap was not visible')
    }
    await slider.press('Home')
    await reading.getByText('9007199254741393 ms',{exact:true}).waitFor()
    await reading.getByText(firstReceipt,{exact:true}).waitFor()
    await slider.press('ArrowRight');await slider.press('ArrowRight')
    await reading.getByText('Unreceived sequences before this reading',{exact:true}).waitFor()
    if (await reading.getByText('Unreceived sequences before this reading',{exact:true}).evaluate(dt=>dt.nextElementSibling.textContent)!=='2') {
      throw new Error('The reading inspector lost the missing sequence count')
    }
    await panel.getByText(/Source reported at least 1 lost record/).waitFor()
    const sampling=panel.getByRole('region',{name:'Onboard sampling summary',exact:true})
    await sampling.getByText('2 of 3 pairs',{exact:true}).waitFor()
    await sampling.getByText('2 in 1 gap',{exact:true}).waitFor()
    if (!await sampling.getByText('Median interval',{exact:true}).evaluate(dt=>dt.nextElementSibling.textContent.includes('ms'))) {
      throw new Error('The onboard summary lost the median sampling interval')
    }
    await panel.getByRole('combobox',{name:'Saved boot session',exact:true}).selectOption(boots[1].id)
    await panel.getByText('Record order in this boot window',{exact:true}).waitFor()
    await reading.getByText('9007199254740993 ms',{exact:true}).waitFor()
    if (await onboardWheel.locator('polyline').count()||await onboardWheel.locator('[data-sequence-gap]').count()) {
      throw new Error('Boot switch kept another session’s line or sequence gap')
    }
    await sampling.getByText('0 of 1 pairs',{exact:true}).waitFor()
    await sampling.getByText('1 · longest 9007199254740993 ms',{exact:true}).waitFor()
    if (await sampling.getByText('Median interval',{exact:true}).evaluate(dt=>dt.nextElementSibling.textContent)!=='Unavailable') {
      throw new Error('The paused boot displayed another session’s cadence')
    }
    const controls=panel.locator('.editor-fields select')
    if (!await controls.evaluateAll(selects=>selects.every(select=>select.getBoundingClientRect().width>=260))) {
      throw new Error('Mobile chart controls did not use the available width')
    }
    if (await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Mobile history overflow')
    await check.setViewportSize({width:1440,height:900})
    await sampling.getByText('0 of 1 pairs',{exact:true}).waitFor()
    if (!await sampling.evaluate(element=>element.scrollWidth<=element.clientWidth)) throw new Error('Desktop sampling summary overflow')
    await source.selectOption('native_logs')
    const nativeRoll=panel.getByRole('img',{name:'Roll chart',exact:true})
    await nativeRoll.waitFor()
    if (await nativeRoll.locator('polyline').count()!==1||await nativeRoll.locator('circle').count()!==3||
        await nativeRoll.locator('[data-sequence-gap="2"]').count()!==1) throw new Error('Native multi-file gap rendering differs')
    await reading.getByText(firstReceipt,{exact:true}).waitFor()
    await reading.getByText('4',{exact:true}).waitFor()
    await panel.getByText(/3 saved readings from 2 files/).waitFor()
    await panel.getByText(/Saved onboard readings delivered over authenticated Wi-Fi/).waitFor()
    workspace.mode='demo';workspace.snapshot={...snapshot,source:'demo',mower:{...mower,id:'example-mower'}}
    await check.reload()
    await panel.getByText('EXAMPLE DATA',{exact:true}).waitFor()
    await chart.waitFor()
    if (await source.locator('option').count()!==1) throw new Error('Demo offered native readings')
    if (writes.length||errors.length||reads.length!==9) throw new Error('Saved charts wrote to the API, raised an error, or repeated a read')
    return {nativeWifiRunAndGap:true,batteryGaps:true,keyboardReading:true,nativeCaptureSeparation:true,collectorFileSelection:true,
      eposCaptureGaps:true,eposZeroValueAndMissingSignalDistinct:true,eposCategoricalLabels:true,eposFixAndGetterTimesSeparate:true,
      nativeClockResetSeparate:true,onboardBootSelection:true,onboardSequenceGapVisible:true,
      exactBootTicksAndReceiptsSeparate:true,onboardClockFallback:true,onboardSamplingByBoot:true,exactLongPause:true,
      samplingAtPhoneAndDesktopWidths:true,
      demoSourceSeparated:true,savedReads:reads.length,apiWrites:writes.length,mobileControlsStacked:true,mobileOverflow:false}
  } finally {await check.close()}
}
