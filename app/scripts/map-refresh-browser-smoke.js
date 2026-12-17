// Run through scripts/run-browser-check.mjs. Every /api request uses a synthetic fixture.
/* eslint-disable no-unused-expressions -- Executed by the Playwright tool. */
async(page,_baseUrl,artifactDir)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[],commands=[];
  check.setDefaultTimeout(12000);check.on('pageerror',e=>errors.push(e.message));
  const coverageReplies=[];
  const now=new Date().toISOString(),revision='a'.repeat(64),mid='overview-fixture';
  const f=(id,label,kind,points)=>({id,label,kind,shape:['transport_path','connection'].includes(kind)?'polyline':'polygon',points});
  const features=[f('gamma','Gamma','work_area',[[0,15000],[10000,15000],[10000,25000],[0,25000]]),
    f('p2','Zeta path','transport_path',[[5000,10000],[5000,15000]]),
    f('tree','Tree','stay_out',[[3000,3000],[4500,3000],[4500,4500],[3000,4500]]),
    f('beta','Beta','work_area',[[15000,0],[25000,0],[25000,10000],[15000,10000]]),
    f('dock','Dock connection','connection',[[-5000,5000],[0,5000]]),
    {...f('alpha','Alpha','work_area',[[0,0],[10000,0],[10000,10000],[0,10000]]),source_id:'1'},
    f('boundary','Other boundary','other_boundary',[[20000,20000],[22000,20000],[22000,22000]]),
    f('p1','Alpha path','transport_path',[[10000,5000],[15000,5000]])];
  const map={status:'ready',features,bounds:[-5000,0,25000,25000],counts:{work_area:3,stay_out:1,transport_path:2,connection:1,other_boundary:1},
    downloaded_at:now,source_sha256:'overview-fixture-map',geometry_count:8,point_count:28};
  let workspace={mode:'live',read_only:false,access_role:undefined,mowers:[],env_credentials_available:false,installation_revision:revision,
    recording:{active:false,count:12,interval_seconds:60,last_recorded:now,error:null},commands:[],
    snapshot:{source:'cloud',observed_at:now,source_timestamp:Date.now(),mower:{id:mid,name:'My Automower',model:'Automower 440 iQ'},
      connected:true,battery_percent:82,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',inactive_reason:'NONE',error_code:0,error_confirmable:false,work_area_id:null},
      capabilities:{workAreas:true,stayOutZones:true},positions:[],calendar:[],statistics:{},settings:{},planner:{},
      work_areas:[{workAreaId:1,name:'Alpha',enabled:true,progress:25},{workAreaId:2,name:'Beta',enabled:true},{workAreaId:3,name:'Gamma',enabled:false}]}};
  const marker=(id,label,point,source='native_installation')=>({id,label,point,source,available:true,read_at:now,accuracy_mm:null,stale:false,note:'Synthetic position'});
  const registration={status:'ready',configured:true,mower_id:mid,map_sha256:map.source_sha256,captured_at:now,
    calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true},
    markers:[marker('mower','Mower',[8000,6000],'nearby_rtk'),marker('charging_station','Charging station',[-2000,5000]),marker('epos_reference','EPOS reference station',[0,20000])]};
  const base={mower_id:mid,map_sha256:map.source_sha256,registration_read_at:now};
  const terrain={...base,status:'ready',cell_size_mm:1000,calibration:{revision:'terrain-fixture',reference_deg:18,check_error_deg:.3},candidates:[],direction_ready:false,
    cells:[{x_mm:6000,y_mm:6000,slope_deg:18,observations:4,spread_deg:.3,quality:'cross_heading'}]};
  const coverage={...base,status:'ready',cell_size_mm:1000,subcell_size_mm:250,calibration:{revision:'cut-fixture',width_mm:230,margin_mm:5},candidates:[],
    cells:[{x_mm:5000,y_mm:5000,subcells:[[0,Date.now()],[1,Date.now()-86400000]]}]};
  const faults={...base,status:'ready',cell_size_mm:5000,categories:[{id:'trapped',label:'Trapped',codes:[2]}],counts:{trapped:1},unclassified_reports:0,
    unlocated_reports:0,off_map_reports:0,archived_messages:1,truncated:false,note:'Synthetic report',
    reports:[{id:'fault',code:2,category:'trapped',time:Math.floor(Date.now()/1000),severity:'ERROR',point:[16000,6000],location:'reported_gps',off_map:false,duration_seconds:null}]};
  const zoneId='00000000-1111-4222-8333-000000000001';
  let zones={dirty:false,zones:[{id:zoneId,name:'Tree',enabled:true}]};
  let failDetail=false,detailReads=0,zoneReads=0,notSent=false;
  await check.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname,body=request.postDataJSON();
    const reply=json=>route.fulfill({json});
    if(path==='/api/preferences')return reply({revision:'fixture',timezones:['system','UTC'],values:{units:'metric',time_format:'system',timezone:'system',text_scale:1,reduced_motion:false,
      desktop_notifications:false,quiet_hours:false,quiet_start:'22:00',quiet_end:'07:00',fault_alerts:true,completion_alerts:true,charging_alerts:false,connection_alerts:true,satellite_alerts:true,firmware_alerts:true}});
    if(path==='/api/workspace')return reply(workspace);
    if(path==='/api/site-map')return reply(map);
    if(path==='/api/site-map/download')return reply(map);
    if(path==='/api/map-locations')return reply(registration);
    if(path==='/api/ground-notes')return reply({source:'cloud',...base,entries:[]});
    if(path==='/api/native-telemetry')return reply({...base,status:'ready',configured:true,busy:false,capture_count:0,sample_count:0,captures_for_map:0,samples:[],truncated:false,last_error:null,qualification:{terrain:false,cutting:false,dead_reckoning:false}});
    if(path==='/api/terrain')return reply(terrain);
    if(path==='/api/motion-replay-windows')return reply({...base,windows:[],truncated:false});
    if(path==='/api/coverage'){coverageReplies.push(coverage.recorded_activity?.cells.length??0);return reply(coverage);}
    if(path==='/api/fault-reports')return reply({...faults,messages_read_at:now});
    if(path==='/api/fault-episode-map')return reply({...base,status:'ready',cell_size_mm:2000,categories:[],episodes:[],truncated:false});
    if(path==='/api/satellite-search-map')return reply({...base,status:'ready',cell_size_mm:2000,episodes:[],truncated:false,max_accuracy_mm:1000,max_read_age_seconds:60});
    if(path==='/api/activity')return reply({source:'cloud',mower_id:mid,events:[],unread:0});
    if(path==='/api/details/zones'||path==='/api/details/zones/download'){
      if(request.method()==='POST')zoneReads++;
      return reply({status:'ready',mower_id:mid,observed_at:new Date().toISOString(),fingerprint:'c'.repeat(64),installation_revision:revision,data:zones});
    }
    if(path==='/api/native-telemetry/collector')return reply({mower_id:mid,files:[],file:null,truncated:false});
    if(path==='/api/details/work-area')return reply({status:'ready',mower_id:mid,observed_at:now,fingerprint:'b'.repeat(64),installation_revision:revision,
      data:workspace.snapshot.work_areas.find(a=>a.workAreaId===Number(url.searchParams.get('area_id')))});
    if(path==='/api/details/work-area/download'){
      detailReads++;
      if(failDetail)return route.fulfill({status:502,json:{detail:'Synthetic fresh-area read failed.'}});
      const area=workspace.snapshot.work_areas.find(a=>a.workAreaId===Number(url.searchParams.get('area_id')));
      return reply({status:'ready',mower_id:mid,observed_at:new Date().toISOString(),fingerprint:'b'.repeat(64),installation_revision:revision,data:area});
    }
    if(path==='/api/commands'){
      if(!['SetArea','SetStayOutZone'].includes(body.kind)||body.expected_mower_id!==mid||body.params.expected_installation_revision!==revision)
        throw new Error('Wrong guarded object command');
      if(body.kind==='SetArea'&&(typeof body.params.changes.enable!=='boolean'||typeof body.params.expected.enable!=='boolean'))throw new Error('Wrong area change');
      if(body.kind==='SetStayOutZone'&&(body.params.zone_id!==zoneId||typeof body.params.enabled!=='boolean'||body.params.expected_name!=='Tree'))throw new Error('Wrong zone change');
      commands.push(body);
      workspace={...workspace,commands:[{id:body.request_id,kind:body.kind,params:body.params,created_at:now,status:notSent?'not_sent':'accepted',
        message:notSent?'No change sent. The fresh reported state changed.':'Accepted by synthetic mower.',verification:null}]};
      return reply(workspace);
    }
    if(/^\/api\/commands\/[^/]+\/verify$/.test(path)){
      const command=workspace.commands[0],areaId=command.params.area_id;
      if(command.kind==='SetStayOutZone')zones={...zones,zones:zones.zones.map(z=>({...z,enabled:command.params.enabled}))};
      workspace={...workspace,snapshot:{...workspace.snapshot,observed_at:new Date(Date.now()+100).toISOString(),
        work_areas:workspace.snapshot.work_areas.map(a=>a.workAreaId===areaId?{...a,enabled:command.params.changes.enable}:a)},
        commands:[{...command,verification:{matches:true,observed_at:new Date().toISOString(),status:workspace.snapshot.status,
          ...(command.kind==='SetStayOutZone'?{zone_enabled:zones.zones[0].enabled,zone_id:zoneId}:{}),note:'Synthetic reported value.'}}]};
      return reply(workspace);
    }
    unexpected.push(`${request.method()} ${path}`);
    return route.fulfill({status:404,json:{detail:'Unconfigured synthetic endpoint'}});
  });
  try{
    await check.setViewportSize({width:1440,height:1100});
    await check.clock.install();
    coverage.status='needs_calibration';coverage.calibration=null;coverage.cells=[];
    coverage.recorded_activity={status:'ready',sample_count:2,cells:[{x_mm:7000,y_mm:7000,observations:2,last_received_at:now}],note:'Recorded sample positions, not complete cut footprints.'};
    faults.native_reports=[{id:'wifi-lift',code:15,category:'lift',point:[12000,7000],first_received_at:now,last_received_at:now,source:'onboard_wifi',accuracy_mm:30}];
    await check.goto('http://127.0.0.1:8321/#/overview?layer=coverage');
    await check.locator('[data-cutting-unknown]').waitFor();
    if(await check.locator('[data-cutting-age]').count())throw new Error('Undated blade points were presented as last-cut dates');
    const liveOverlays=check.getByLabel('Map overlays',{exact:true});
    await liveOverlays.getByRole('checkbox',{name:'Incidents',exact:true}).check();
    await check.locator('[data-native-fault="wifi-lift"]').waitFor();
    if(await liveOverlays.getByRole('checkbox',{name:'Terrain / steepness',exact:true}).isChecked())throw new Error('Incidents unexpectedly require terrain');
    const mowerMarker=check.locator('[data-marker-id="mower"]');const beforeMarker=await mowerMarker.getAttribute('style');
    registration.markers[0].point=[11000,6000];
    await check.clock.runFor(10_100);
    await check.waitForFunction(previous=>document.querySelector('[data-marker-id="mower"]').getAttribute('style')!==previous,beforeMarker);
    coverage.recorded_activity.cells.push({x_mm:7500,y_mm:7000,observations:1,last_received_at:now});
    await check.clock.runFor(30_100);
    await check.clock.resume();
    if(!coverageReplies.includes(2))throw new Error('Coverage did not refresh after new Wi-Fi files');
    coverage.estimated_last_cut={status:'ready',cells:[{x_mm:1000,y_mm:1000,subcells:[[0,Date.now()]]}]};
    coverage.visitation={status:'ready',cell_size_mm:1000,cells:[{x_mm:7000,y_mm:7000,last_visited_at:Date.now()-600000},{x_mm:8000,y_mm:7000,last_visited_at:Date.now()-7200000}],samples_used:2,undated_samples:12,note:'Tile visits, independent of blade state.'};
    await check.clock.runFor(30_100);await check.clock.resume();
    await check.locator('[data-cutting-age="0"]').waitFor();
    await check.locator('[data-cutting-age="1"]').waitFor();
    if(await check.locator('[data-recorded-cut]').count())throw new Error('Timed strips still displayed as blade-on dots');
    const target=await check.locator('svg.epos-canvas').evaluate(svg=>{
      const p=new DOMPoint(7025,7025).matrixTransform(svg.getScreenCTM());return {x:p.x,y:p.y};
    });
    await check.mouse.move(target.x,target.y);
    await check.getByText(/^Last visit:/).waitFor();
    const visitPath=await check.locator('[data-cutting-age="0"]').getAttribute('d');
    if(!visitPath.includes('h1000v1000h-1000Z')||visitPath.includes('M1000 1000'))throw new Error('View must color whole visit tiles and ignore cutter footprints');
    const beforeCut=await check.locator('[data-cutting-age="0"]').getAttribute('d');
    coverage.visitation.cells.push({x_mm:9000,y_mm:7000,last_visited_at:Date.now()});
    await check.clock.runFor(30_100);await check.clock.resume();
    await check.waitForFunction(previous=>document.querySelector('[data-cutting-age="0"]')?.getAttribute('d')!==previous,beforeCut);
    await check.screenshot({path:artifactDir+'/last-cut-estimate.png'});
    await check.setViewportSize({width:390,height:844});
    await check.locator('svg.epos-canvas').scrollIntoViewIfNeeded();
    const phoneTarget=await check.locator('svg.epos-canvas').evaluate(svg=>{
      const p=new DOMPoint(7025,7025).matrixTransform(svg.getScreenCTM());return {x:p.x,y:p.y};
    });
    await check.mouse.click(phoneTarget.x,phoneTarget.y);
    await check.getByText(/^Last visit:/).waitFor();
    terrain.direction_ready=true;
    terrain.cells=[{x_mm:6000,y_mm:6000,slope_deg:45,observations:4,spread_deg:1,quality:'cross_heading',downhill:{bearing_deg:90,observations:4,spread_deg:2}},
      {x_mm:7000,y_mm:6000,slope_deg:10,observations:1,spread_deg:0,quality:'single',downhill:null}];
    await liveOverlays.getByRole('checkbox',{name:'Terrain / steepness',exact:true}).check();
    await check.locator('[data-slope-direction="90"]').waitFor();
    await check.locator('[data-slope-direction="unknown"]').waitFor();
    const gradient=await check.locator('linearGradient').evaluateAll(all=>all.map(g=>({x1:Number(g.getAttribute('x1')),x2:Number(g.getAttribute('x2')),stops:[...g.querySelectorAll('stop')].map(s=>s.getAttribute('stop-color'))})));
    if(!gradient.some(g=>g.x2>g.x1&&g.stops[0]==='#fff'&&g.stops[1]==='rgb(0 0 0)'))throw new Error('Missing east-downhill white-to-black terrain gradient');
    if(await check.locator('[data-cutting-unknown]').getAttribute('fill')!=='#aeb4b8')throw new Error('Unknown cut ground is not gray');
    if(unexpected.length)throw new Error('Missing fixture handlers: '+unexpected.join(', '));
    if(errors.length)throw new Error(errors.join('; '));
    if(commands.length)throw new Error('Map display sent a mower command');
    return {scope:'isolated synthetic API; no real mower controls',automaticPositionUpdates:true,automaticWifiCuttingSamples:true,automaticDatedVisits:true,pointReadout:true,grayUnknownGround:true,directionalGrayscaleTerrain:true,independentIncidentCheckbox:true,commands:0,pageErrors:errors};
  }finally{await check.close();}
}
