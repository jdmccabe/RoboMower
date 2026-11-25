/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const map={status:'ready',source_sha256:'fixture-map',downloaded_at:new Date().toISOString(),geometry_count:2,point_count:6,bounds:[-10000,-10000,20000,20000],counts:{work_area:1,connection:1},features:[{id:'lawn',kind:'work_area',shape:'polygon',label:'Fixture lawn',points:[[-10000,-10000],[20000,-10000],[20000,20000],[-10000,20000]]},{id:'dock-line',kind:'connection',shape:'polyline',label:'Dock',points:[[1200,2300],[4500,2300]]}]};
 const workspace={mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 const m=(id,label,point,source='native_installation')=>({id,label,point,source,available:true,read_at:new Date().toISOString(),accuracy_mm:id==='mower'?31:null,stale:false,note:'Fixture source'});
 let positions={status:'ready',configured:true,mower_id:'fixture',map_sha256:'fixture-map',calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true},captured_at:new Date().toISOString(),cloud_separation_m:16,markers:[m('mower','Mower',[9000,6000],'nearby_rtk'),m('charging_station','Charging station',[1200,2300]),m('epos_reference','EPOS reference station',[0,0]),m('cloud_gps','Cloud GPS',[15000,6000],'cloud_gps')]};
 let reads=0,fail=false,gpsMode=false;
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:workspace}));
 await check.route('**/api/ground-notes',r=>r.fulfill({json:{source:'cloud',mower_id:workspace.snapshot.mower.id,map_sha256:map.source_sha256,entries:[]}}));
 await check.route('**/api/site-map',r=>r.fulfill({json:map}));
 await check.route('**/api/map-locations',r=>r.fulfill({json:positions}));
 await check.route('**/api/map-locations/read',async r=>{
  reads++;if(r.request().postDataJSON().expected_mower_id!=='fixture')throw new Error('Nearby read missing selected mower guard');
  if(fail)return r.fulfill({status:502,json:{detail:'Synthetic nearby read failed.'}});
  positions={...positions,markers:positions.markers.map(p=>p.id==='mower'?{...p,point:[10000,7000]}:p)};
  if(gpsMode)positions={...positions,status:'partial',position_reliable:false,quality:{gps_satellites:18,rtk_solution:'float'},
   markers:[...positions.markers.map(p=>p.id==='mower'?{...p,source:'nearby_gps',accuracy_mm:2500,fix_at:new Date().toISOString()}:p),
    {...m('last_rtk','Last reliable RTK',[9000,6000],'nearby_rtk'),stale:true,read_at:new Date(Date.now()-3600000).toISOString()}]};
  return r.fulfill({json:positions});
 });
 async function verifyProjected(){
  const canvas=check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true});
  const orientation=await canvas.evaluate(svg=>{
   const {x,y,width,height}=svg.viewBox.baseVal,ctm=svg.getScreenCTM();
   const origin=new DOMPoint(x+width/2,y+height/2).matrixTransform(ctm);
   const north=new DOMPoint(x+width/2,y+height/2+100).matrixTransform(ctm);
   const east=new DOMPoint(x+width/2+100,y+height/2).matrixTransform(ctm);
   const label=svg.querySelector('.epos-area-label')?.getScreenCTM();
   return {northUp:north.y<origin.y&&Math.abs(north.x-origin.x)<.01,
    eastRight:east.x>origin.x&&Math.abs(east.y-origin.y)<.01,
    labelUpright:!!label&&label.a>0&&label.d>0&&Math.abs(label.b)<.01&&Math.abs(label.c)<.01};
  });
  if(!orientation.northUp||!orientation.eastRight||!orientation.labelUpright)throw new Error('Map orientation or label direction is incorrect: '+JSON.stringify(orientation));
  for(const p of positions.markers.filter(p=>p.id!=='cloud_gps')){
   const node=check.locator(`[data-marker-id="${p.id}"]`);await node.waitFor();
   // The request mock changes before React applies the response. Wait for the
   // visible marker to settle against the independent SVG screen transform.
   await check.waitForFunction(({id,point})=>{
    const marker=document.querySelector(`[data-marker-id="${id}"]`),svg=document.querySelector('.epos-canvas');
    if(!marker||!svg)return false;
    const r=marker.getBoundingClientRect(),p=new DOMPoint(...point).matrixTransform(svg.getScreenCTM());
    return Math.hypot(r.x+r.width/2-p.x,r.y+r.height/2-p.y)<=1.2;
   },{id:p.id,point:p.point});
   const rect=await node.boundingBox();
   const expected=await canvas.evaluate((svg,point)=>{const p=new DOMPoint(...point).matrixTransform(svg.getScreenCTM());return {x:p.x,y:p.y}},p.point);
   if(!rect||Math.hypot(rect.x+rect.width/2-expected.x,rect.y+rect.height/2-expected.y)>1.2)throw new Error('Marker projection differs from SVG coordinates');
  }
 }
 try{
  await check.setViewportSize({width:1440,height:1000});
  await check.goto('http://127.0.0.1:8321/#/lawn');
  await check.locator('[data-marker-id="mower"]').waitFor();await verifyProjected();
  if(await check.locator('.map-north').innerText()!=='N ↑')throw new Error('Compass does not point up');
  if(await check.locator('[data-marker-id="cloud_gps"]').count())throw new Error('Approximate cloud GPS should be optional');
  await check.getByRole('checkbox',{name:'Show approximate cloud GPS',exact:true}).check();
  await check.locator('[data-marker-id="cloud_gps"]').waitFor();
  await check.getByRole('button',{name:'Zoom in',exact:true}).click();await verifyProjected();
  await check.getByRole('button',{name:'Fit all map objects',exact:true}).click();
  const canvas=check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true});
  await canvas.scrollIntoViewIfNeeded();
  const box=await canvas.boundingBox(),before=await canvas.getAttribute('viewBox');
  const markerBefore=await check.locator('[data-marker-id="mower"]').boundingBox();
  await check.mouse.move(box.x+box.width*.85,box.y+box.height*.8);
  await check.mouse.down();await check.mouse.move(box.x+box.width*.85+42,box.y+box.height*.8+28,{steps:5});await check.mouse.up();
  await check.waitForFunction(old=>document.querySelector('.epos-canvas').getAttribute('viewBox')!==old,before);
  await verifyProjected();
  const markerAfter=await check.locator('[data-marker-id="mower"]').boundingBox();
  if(Math.abs(markerAfter.x-markerBefore.x-42)>1.2||Math.abs(markerAfter.y-markerBefore.y-28)>1.2)throw new Error('Map pan did not follow the pointer');
  await check.getByRole('button',{name:'Fit all map objects',exact:true}).click();
  await check.getByRole('button',{name:'Read nearby positions',exact:true}).click();
  await check.waitForFunction(()=>document.querySelector('[data-marker-id="mower"]')?.style.left);
  await verifyProjected();
  if(reads!==1)throw new Error('Manual read was repeated');
  fail=true;
  await check.getByRole('checkbox',{name:'Live nearby updates (30s)',exact:true}).check();
  await check.getByRole('alert').getByText(/Synthetic nearby read failed/).waitFor();
  if(await check.getByRole('checkbox',{name:'Live nearby updates (30s)',exact:true}).isChecked())throw new Error('Live reader did not pause after failure');
  if(reads!==2)throw new Error('Failure retried automatically');
  await verifyProjected();
  fail=false;gpsMode=true;
  await check.getByRole('button',{name:'Read nearby positions',exact:true}).click();
  await check.locator('[data-marker-id="mower"][data-marker-source="nearby_gps"]').waitFor();
  await check.locator('[data-accuracy-for="mower"]').waitFor();
  await check.getByRole('checkbox',{name:'Show last reliable RTK',exact:true}).check();
  await check.locator('[data-marker-id="last_rtk"]').waitFor();
  await verifyProjected();
  await check.setViewportSize({width:390,height:844});await verifyProjected();
  if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)||errors.length)throw new Error('Map location browser layout failed');
  return {scope:'synthetic browser; no Bluetooth or mower actions',primaryMarkers:3,northUp:true,eastRight:true,uprightLabels:true,compassUp:true,panFollowsPointer:true,zeroCoordinateReference:true,svgProjectionMatches:true,projectionAfterZoomPanAndResize:true,optionalCloudGPS:true,manualReadOnce:true,failedLiveReadPaused:true,previousMarkersRetained:true,timestampedGPSFallback:true,accuracyCircle:true,optionalLastRTK:true,phoneOverflow:false,pageErrors:errors};
 }finally{await check.close()}
}
