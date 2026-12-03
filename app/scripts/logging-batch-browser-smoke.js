/* Synthetic components and intercepted GETs only; no mower, PIN or cloud calls. */
async (page,baseUrl='http://127.0.0.1:8345/private/test-workspaces/logging-batch-ui-20261202/index.html') => {
  const check=await page.context().newPage(),errors=[],requests=[];
  check.on('pageerror',error=>errors.push(error.message));
  const summary={samples:361,source_span_ms:1800000,consecutive_sample_ms:1790000,quality_sample_ms:1500000,longest_quality_run_ms:1200000,
    qualified_samples:{position:350,orientation:361,speed:361,blade_rpm:360,state:361,activity:361,error:361},window_truncated:true,error_observations_truncated:false,
    error_observations:[{cycle:'1',native_tick_ms:'1000',error:12,previous_error:null,continuity_known:false},
      {cycle:'2',native_tick_ms:'6000',error:0,previous_error:12,continuity_known:true}]};
  const delivery={configured:true,state:'listening',message:'Waiting for saved logs',native_sessions:3,native_completed:2,active_uploads:0,last_native_failure:'TimeoutError',
    last_native_diagnostic:{phase:'saved_log_ack',image_verified:true,hash_replies:128,requests:170,received_bytes:9000,sent_bytes:1000,last_operation:[4826,8]},
    last_native_batch:{files:64,new_files:60,new_samples:720,duplicate_files:4,empty:false}};
  await check.route('**/api/**',async route=>{
    const request=route.request();requests.push([request.method(),new URL(request.url()).pathname]);
    if (request.method()!=='GET') throw new Error('Viewer sent a write');
    if (request.url().includes('/native-telemetry/collector')) return route.fulfill({json:{mower_id:'fixture',delivery,files:[],file:null,truncated:false}});
    if (request.url().includes('/telemetry-history')) {
      const view=new URL(request.url()).searchParams.get('view');
      return route.fulfill({json:{mower_id:'fixture',source:'cloud',view,clock:'boot_elapsed',series:[],truncated:false,...(view==='native_logs'?{run_quality:summary}:{})}});
    }
    return route.fulfill({status:404,json:{detail:'Unexpected fixture request'}});
  });
  try {
    await check.goto(baseUrl);
    await check.getByLabel('Telemetry source',{exact:true}).selectOption('native_logs');
    const quality=check.getByRole('region',{name:'Saved run quality'});
    await quality.getByText('350 of 361 samples',{exact:true}).waitFor();
    await quality.getByText(/does not certify 30 minutes of mowing/).waitFor();
    await quality.getByText(/Older samples exist/).waitFor();
    await quality.getByText(/Recorded fault-code observations/).click();
    await quality.getByText('Unknown / gap',{exact:true}).waitFor();
    await check.getByText('Wi-Fi delivery diagnostics',{exact:true}).click();
    await check.getByText('TimeoutError',{exact:true}).waitFor();
    await check.getByText('128 of 128; matched',{exact:true}).waitFor();
    await check.getByText('60 new files, 720 new samples, 4 duplicate files',{exact:true}).waitFor();
    await check.getByText('Stopped at the bounded batch limit',{exact:true}).waitFor();
    await check.setViewportSize({width:390,height:844});
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Panels overflow phone viewport');
    await check.getByRole('button',{name:'Refresh saved files'}).click();
    await check.getByText('Waiting for saved logs',{exact:true}).waitFor();
    if(errors.length)throw new Error(JSON.stringify(errors));
    if(requests.some(([method])=>method!=='GET'))throw new Error('Viewer wrote state');
    return {scope:'Synthetic component browser, intercepted GETs only; no hardware',qualitySummary:true,faultGapNotFalseClear:true,
      imageCheckProgress:true,failureVisible:true,batchLimitVisible:true,mobileOverflow:false,requests:requests.length};
  } finally {await check.close();}
}
