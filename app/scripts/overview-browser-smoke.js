// Isolated synthetic API fixture. Every /api request is intercepted before navigation.
/* eslint-disable no-unused-expressions -- Executed by the Playwright tool. */
async(page)=>{
  const check=await page.context().newPage(),errors=[],unexpected=[],commands=[];
  check.setDefaultTimeout(12000);check.on('pageerror',e=>errors.push(e.message));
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
    if(path==='/api/coverage')return reply(coverage);
    if(path==='/api/fault-reports')return reply(faults);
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
    await check.goto('http://127.0.0.1:8321/#/overview');
    const canvas=check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true});await canvas.waitFor();
    const objects=check.getByRole('complementary',{name:'Map objects'});
    const order=await objects.locator('[data-object-row]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-object-row')));
    if(order.join(',')!=='alpha,beta,gamma,tree,p1,p2,dock,boundary')throw new Error('Object sort incorrect: '+order);
    if(await canvas.evaluate(el=>el.getBoundingClientRect().height)!==660)throw new Error('Overview map must be twice the former330px height');
    if(await check.locator('.page-heading').count())throw new Error('Overview greeting remains');
    if(await check.locator('.battery-row').count()!==1||await check.locator('.mower-controls').count()!==1)throw new Error('Duplicate mower controls');
    for(const id of ['mower','charging_station','epos_reference'])await check.locator(`[data-marker-id="${id}"]`).waitFor();
    await check.locator('[data-map-id="beta"]').click();
    if(await objects.locator('[data-object-row="beta"] button').getAttribute('aria-pressed')!=='true')throw new Error('Map selection did not select list');
    await objects.locator('[data-object-row="gamma"] button').click();
    if(!await check.locator('[data-map-id="gamma"]').evaluate(el=>el.classList.contains('selected')))throw new Error('List selection did not select map');
    await check.getByRole('button',{name:'Fit all map objects',exact:true}).click();
    await check.getByRole('button',{name:'Close map selection',exact:true}).click();
    const before=await canvas.getAttribute('viewBox'),box=await canvas.boundingBox(),pointer={x:box.x+box.width*.7,y:box.y+box.height*.6};
    const anchor=await canvas.evaluate((svg,p)=>{const a=new DOMPoint(p.x,p.y).matrixTransform(svg.getScreenCTM().inverse());return [a.x,a.y]},pointer);
    const scroll=await check.evaluate(()=>scrollY);
    await check.mouse.move(pointer.x,pointer.y);await check.mouse.wheel(0,-240);
    await check.waitForFunction(old=>document.querySelector('.epos-canvas').getAttribute('viewBox')!==old,before);
    const projection=await canvas.evaluate((svg,a)=>{const p=new DOMPoint(...a).matrixTransform(svg.getScreenCTM());return [p.x,p.y]},anchor);
    if(Math.hypot(projection[0]-pointer.x,projection[1]-pointer.y)>.5)throw new Error('Wheel zoom moved pointer anchor');
    if(await check.evaluate(()=>scrollY)!==scroll)throw new Error('Wheel zoom scrolled page');
    await check.getByRole('checkbox',{name:/^Transport paths/}).uncheck();
    if(await check.locator('[data-map-kind="transport_path"]').count())throw new Error('Transport visibility failed');
    if(commands.length)throw new Error('A visibility checkbox sent a mower command');
    await check.getByRole('checkbox',{name:/^Transport paths/}).check();
    for(const id of ['p1','p2','dock','boundary'])if(!await objects.locator(`[data-object-row="${id}"] input`).isDisabled())throw new Error('Unsupported object control is enabled');
    const enabled=objects.getByRole('checkbox',{name:'Enable Alpha',exact:true});
    await enabled.click();
    await check.waitForFunction(()=>document.querySelector('[data-object-row="alpha"] input').disabled);
    if(!await enabled.isChecked())throw new Error('Unverified request optimistically changed mower enabled state');
    await check.getByRole('button',{name:'Check status',exact:true}).click();
    await check.waitForFunction(()=>!document.querySelector('[data-object-row="alpha"] input').checked&&!document.querySelector('[data-object-row="alpha"] input').disabled);
    await objects.getByText('Alpha is reported disabled.',{exact:true}).waitFor();
    if(commands.length!==1||commands[0].params.changes.enable!==false||detailReads!==1)throw new Error('Expected one fresh guarded disable request');
    if(!await check.locator('[data-map-id="alpha"]').evaluate(el=>el.classList.contains('disabled-object')))throw new Error('Disabled work area is not shown as disabled');
    failDetail=true;await objects.getByRole('checkbox',{name:'Enable Beta',exact:true}).click();
    await objects.getByRole('alert').filter({hasText:'Synthetic fresh-area read failed.'}).waitFor();
    if(commands.length!==1)throw new Error('Failed fresh read allowed another command');
    failDetail=false;
    const zone=objects.getByRole('checkbox',{name:'Enable Tree',exact:true});await zone.click();
    await check.getByRole('button',{name:'Check status',exact:true}).click();
    await check.waitForFunction(()=>!document.querySelector('[data-object-row="tree"] input').checked&&!document.querySelector('[data-object-row="tree"] input').disabled);
    if(commands.length!==2||commands[1].kind!=='SetStayOutZone'||commands[1].params.enabled!==false||zoneReads!==1)throw new Error('Expected one guarded zone disable');
    zones={...zones,dirty:true};await zone.click();
    await objects.getByRole('alert').filter({hasText:'Synchronize the zones'}).waitFor();
    if(commands.length!==2)throw new Error('An unsynchronized zone allowed a write');
    zones={...zones,dirty:false};await objects.getByRole('button',{name:'Refresh zone states',exact:true}).click();
    await check.waitForFunction(()=>!document.querySelector('[data-object-row="tree"] input').disabled);
    notSent=true;await objects.getByRole('checkbox',{name:'Enable Beta',exact:true}).click();
    await objects.getByRole('status').filter({hasText:'No change sent. The fresh reported state changed.'}).waitFor();
    if(!await objects.getByRole('checkbox',{name:'Enable Beta',exact:true}).isChecked())throw new Error('A not-sent command changed the displayed state');
    notSent=false;
    const overlays=check.getByLabel('Map overlays',{exact:true});
    await overlays.getByRole('checkbox',{name:'Cutting coverage',exact:true}).check();
    await check.locator('[data-cutting-age]').first().waitFor();
    await overlays.getByRole('checkbox',{name:'Terrain / steepness',exact:true}).check();
    await check.getByLabel('Measured terrain cells',{exact:true}).waitFor();
    await overlays.getByRole('checkbox',{name:'Incidents',exact:true}).check();
    await check.locator('[data-fault-cell]').first().waitFor();
    await overlays.getByRole('checkbox',{name:'Incidents',exact:true}).uncheck();
    if(await check.locator('[data-fault-cell]').count())throw new Error('Incident overlay did not hide');
    if(!await overlays.getByRole('checkbox',{name:/Cutting path/}).isDisabled())throw new Error('Unavailable cutting trace is selectable');
    await check.getByRole('button',{name:'Park',exact:true}).click();
    const maintenance=check.getByRole('option',{name:'Park at Maintenance Point (unavailable)',exact:true});
    if(!await maintenance.isDisabled())throw new Error('Unimplemented maintenance command can be sent');
    await check.getByRole('button',{name:'Close command options',exact:true}).click();
    const nav=check.getByRole('navigation',{name:'Main navigation'});
    for(const name of ['Lawn & paths','Terrain & incidents','Cutting coverage'])if(await nav.getByRole('link',{name,exact:true}).count())throw new Error('Redundant navigation remains');
    failDetail=false;workspace={...workspace,commands:[]};
    await check.reload();await canvas.waitFor();
    await check.getByLabel('Map overlays',{exact:true}).getByRole('checkbox',{name:'Cutting coverage',exact:true}).check();
    await check.locator('[data-cutting-age]').first().waitFor();
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Desktop overflow');
    await check.screenshot({path:'F:/repos/RoboMower/app/test-results/overview-consolidated-desktop.png',fullPage:true});
    await check.setViewportSize({width:390,height:844});
    await check.waitForFunction(()=>document.querySelector('.sidebar').getBoundingClientRect().right<=0);
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone overflow');
    if(await check.locator('.battery-row:visible').count()!==1||await check.locator('.mower-controls:visible').count()!==1)throw new Error('Phone controls missing or duplicated');
    await check.screenshot({path:'F:/repos/RoboMower/app/test-results/overview-consolidated-phone.png',fullPage:true});
    await check.setViewportSize({width:1440,height:1100});
    for(const [path,query] of [['lawn','tools=map'],['coverage','layer=coverage'],['terrain','layer=terrain']]){
      await check.goto('http://127.0.0.1:8321/#/'+path);
      await check.waitForURL('**/#/overview?'+query);
      await check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true}).waitFor();
      if(path==='lawn'){
        await check.getByRole('heading',{name:'Work-area settings',exact:true}).waitFor();
        await check.getByText('Saved map versions & comparison',{exact:true}).waitFor();
        if(await check.getByRole('checkbox',{name:'Area enabled',exact:true}).count())throw new Error('Duplicate area-enable editor remains');
      }
    }
    if(unexpected.length)throw new Error('Missing fixture handlers: '+unexpected.join(', '));
    if(errors.length)throw new Error(errors.join('; '));
    return {scope:'isolated synthetic browser; no real mower/cloud calls',mapHeight:660,objects:8,sort:true,bidirectionalSelection:true,
      wheelZoomAnchored:true,pageScrollUnchanged:true,layerVisibilitySendsNoCommand:true,guardedAreaDisable:true,guardedZoneDisable:true,unsynchronizedZoneBlocksWrite:true,zoneStateRefresh:true,nonOptimisticState:true,
      failedFreshReadBlocksWrite:true,notSentKeepsStateAndShowsFailure:true,coverageTerrainIncidentOverlays:true,unsupportedControlsExplained:true,maintenanceOptionVisibleUnavailable:true,
      singleMowerControlPanel:true,redundantPagesRedirect:true,desktopPhoneOverflow:false,requestsToRealApi:0,unexpectedFixtureEndpoints:unexpected,pageErrors:errors};
  }finally{await check.close();}
}
