/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const sha='a'.repeat(64),now=new Date().toISOString(),w={mode:'live',mowers:[],commands:[],recording:{active:false,count:0},snapshot:{source:'cloud',observed_at:now,mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 const map={status:'ready',source_sha256:sha,downloaded_at:now,geometry_count:1,point_count:4,bounds:[-1000,-1000,10000,10000],counts:{work_area:1},features:[{id:'lawn',label:'Fixture lawn',kind:'work_area',shape:'polygon',points:[[0,0],[10000,0],[10000,10000],[0,10000]]}]};
 const sample={id:'capture/0',observed_at:now,started_at:now,duration_ms:250,point:[0,0],position:{x_mm:0,y_mm:0,heading_deg:90,accuracy_mm:31,reliable:true},orientation:{roll_deg:-12.3,pitch_deg:4.5,yaw_deg:90,slope_deg:13,sensor_ok:true,imu_ready:true,imu_reliability_raw:1},motion:{driver_mm_s:0,right_mm_s:0,left_mm_s:0,right_rotation_raw:100,left_rotation_raw:100},blade:{measured_rpm:0,running_state:0,feedback_running:false,defect:false,blocked:false},quality:{frame_matches:true,position_available:true,within_pairing_window:true,unavailable_getters:[],terrain_qualified:false,cutting_credit:false,terrain_note:'Calibration required.',cutting_note:'Blade-off sample; no cutting credit.'},read_windows:{orientation:{started_at:now,observed_at:now,elapsed_ms:10,result:0}}};
 let data={status:'needs_read',mower_id:'fixture',map_sha256:sha,configured:true,busy:false,last_error:null,capture_count:0,sample_count:0,captures_for_map:0,samples:[],truncated:false,qualification:{terrain:false,cutting:false,dead_reckoning:false}},captures=0,fail=false,controls=0;
 const revision='b'.repeat(64),refs=[1,2,3].map(i=>({id:`00000000-0000-4000-8000-00000000000${i}`,
  observed_at:now,roll_deg:i===3?-10:0,pitch_deg:i===2?10:0}));
 const slope={slope_deg:6,observations:2,spread_deg:0,quality:'cross_heading'};
 const cells=[{...slope,x_mm:1000,y_mm:1000},{...slope,x_mm:3000,y_mm:1000},{...slope,x_mm:5000,y_mm:1000}];
 let positionReadAt=null,terrainReadAt=now,calibrations=0,positionReads=0,directionReady=false;
 let replayReads=0;
 let calibration={revision,reference_deg:10,check_error_deg:0};
 const savedWindow={id:'motion/1',sample_index:1,started_at:now,speed_read_span_ms:40,
  anchor:{point:[5000,5000],headingDeg:90,positionErrorMm:30,headingErrorDeg:1},
  step:{endMs:375,leftMmS:400,rightMmS:400,driverMmS:400,
   fix:{point:[5164,5000],headingDeg:90,positionErrorMm:25,headingErrorDeg:1,reliable:true,sameFrame:true}}};
 const turningWindow={...savedWindow,id:'turn/0',sample_index:0,started_at:new Date(Date.parse(now)-1000).toISOString(),
  anchor:{...savedWindow.anchor,point:[6000,5000]},
  step:{...savedWindow.step,endMs:300,leftMmS:200,rightMmS:600,
   fix:{...savedWindow.step.fix,point:[6114,5021],headingDeg:72}}};
 const positions=()=>positionReadAt?{status:'ready',mower_id:'fixture',map_sha256:sha,captured_at:positionReadAt,markers:[],configured:true,
  calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}}:{status:'needs_read',markers:[],configured:false};
 const terrain=()=>({status:'ready',mower_id:'fixture',map_sha256:sha,registration_read_at:terrainReadAt,
  calibration,direction_ready:directionReady,candidates:refs,cell_size_mm:1000,cells:directionReady?cells.map((cell,i)=>({
   ...cell,downhill:i===2?null:{bearing_deg:i===0?90:0,observations:2,spread_deg:3}
  })):cells});
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:w}));await check.route('**/api/site-map',r=>r.fulfill({json:map}));
 await check.route('**/api/map-locations',r=>r.fulfill({json:positions()}));
 await check.route('**/api/map-locations/read',r=>{
  positionReads++;positionReadAt=new Date(Date.parse(now)+60_000).toISOString();return r.fulfill({json:positions()});
 });
 await check.route('**/api/terrain?*',r=>{
  const p=new URL(r.request().url()).searchParams;
  if(p.get('expected_mower_id')!=='fixture'||p.get('expected_map_sha256')!==sha)throw new Error('Terrain read lacks exact target/map guard');
  return r.fulfill({json:terrain()});
 });
 await check.route('**/api/terrain/calibration',r=>{
  const b=r.request().postDataJSON();calibrations++;
  if(b.expected_mower_id!=='fixture'||b.expected_map_sha256!==sha||b.expected_revision!==revision||
     b.downhill_bearing_deg!==0||b.reference_deg!==10||b.level_capture_id!==refs[0].id||
     b.incline_capture_id!==refs[1].id||b.check_capture_id!==refs[2].id)throw new Error('Wrong directional reference request');
  directionReady=true;
  calibration={...calibration,revision:'c'.repeat(64),direction:{reference_bearing_deg:0,check_error_deg:2}};
  return r.fulfill({json:terrain()});
 });
 await check.route('**/api/motion-replay-windows?*',r=>{
  const p=new URL(r.request().url()).searchParams;replayReads++;
  if(p.get('expected_mower_id')!=='fixture'||p.get('expected_map_sha256')!==sha||
     p.get('expected_revision')!==calibration.revision||!directionReady)throw new Error('Replay used the wrong calibration or map');
  return r.fulfill({json:{status:'ready',mower_id:'fixture',map_sha256:sha,registration_read_at:terrainReadAt,
   calibration_revision:calibration.revision,windows:[savedWindow,turningWindow]}});
 });
 await check.route('**/api/ground-notes',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',map_sha256:sha,entries:[]}}));
 await check.route('**/api/native-telemetry',r=>r.fulfill({json:data}));
 let studies=0
 await check.route('**/api/native-telemetry/wheel-study',r=>{
  studies++;const b=r.request().postDataJSON()
  if(b.expected_mower_id!=='fixture'||b.expected_map_sha256!==sha||Object.keys(b).length!==2)throw new Error('Study lacks target/map guard')
  data={...data,last_wheel_study:{observed_at:now,status:'ready',rows:[...data.samples].reverse(),
    summary:{samples:3,paired:3,moving:3,qualified:3,median_period_ms:810,max_pair_span_ms:85,candidates:[],pivots:3,usable_motion:3,longest_run_ms:0,pivot_drift:[],
     turns:[{start:0,end:2,model_deg:55.7,heading_deg:28,orientation_deg:29,review:true}],
     weak_turns:[{start:0,flag:2,end:2,yaw_deg:28,model_deg:55.7,differential_mm:389}],model_track_mm:400}}}
  return r.fulfill({json:data})
 })
 await check.route('**/api/native-telemetry/read',r=>{
  captures++;const b=r.request().postDataJSON();if(b.expected_mower_id!=='fixture'||b.expected_map_sha256!==sha||Object.keys(b).length!==2)throw new Error('Sensor read lacks exact target/map guard');
  if(fail)return r.fulfill({status:502,json:{detail:'Synthetic sensor timeout; no retry.'}});
  data={...data,status:'ready',capture_count:1,sample_count:3,captures_for_map:1,samples:[sample,{...sample,id:'capture/1',point:null,position:{...sample.position,reliable:false}},{...sample,id:'capture/2',point:null,duration_ms:3000}]};return r.fulfill({json:data});
 });
 await check.route('**/api/commands**',r=>{controls++;return r.fulfill({status:500,json:{detail:'Forbidden test control'}})});
 await check.goto(`${baseUrl}/#/coverage`);const panel=check.getByRole('region',{name:'Nearby native sensor telemetry',exact:true});await panel.getByRole('heading',{name:'Nearby sensor telemetry',exact:true}).waitFor();
 if(captures)throw new Error('Opening screen automatically read sensors');
 await panel.getByRole('button',{name:'Capture 3 sensor samples',exact:true}).click();await check.locator('[data-native-blade-rpm]').getByText('0 RPM',{exact:true}).waitFor();
 await panel.getByText('Individual sensor observations.',{exact:false}).waitFor();
 if(await check.locator('[data-native-sample]').count())throw new Error('Observation overlay defaulted on');
 await panel.getByLabel('Show sensor observation locations',{exact:true}).check();
 if(await check.locator('[data-native-sample]').count()!==1)throw new Error('Unreliable/slow sample became a plotted point or zero was dropped');
 await panel.getByRole('button',{name:'Refresh saved sensors',exact:true}).click();if(captures!==1)throw new Error('Cache refresh sent another sensor request');
 if(studies)throw new Error('Study launched implicitly')
 await panel.getByRole('button',{name:'Record wheel motion for 30 seconds'}).click()
 await panel.getByText('Wheel study · 3 of 3 speed pairs').waitFor()
 await panel.getByText('Slow turn at samples 1–3.',{exact:false}).waitFor()
 await panel.getByRole('table',{name:'Turns with opposing wheel speeds'}).getByText('Review shortfall').waitFor()
 await panel.getByText('Compare wheels in time order').click()
 if(studies!==1||await panel.locator('details[open] tbody tr').count()!==3)throw new Error('Missing wheel rows or repeated read')
 fail=true;await panel.getByRole('button',{name:'Capture 3 sensor samples',exact:true}).click();await panel.getByRole('alert').getByText('Synthetic sensor timeout; no retry.',{exact:false}).waitFor();
 if(await check.locator('[data-native-sample]').count()!==1||await check.locator('[data-native-blade-rpm]').innerText()!=='0 RPM')throw new Error('Failed capture discarded accepted readings');
 const href=await panel.getByRole('link',{name:'Export native sensor history',exact:true}).getAttribute('href');if(!href.includes('expected_mower_id=fixture'))throw new Error('Native export lacks mower guard');
 await check.setViewportSize({width:390,height:844});const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(captures!==2||controls||overflow||errors.length||await check.locator('[data-map-id]').count()!==1)throw new Error('Capture retried, sent controls or changed map/layout');
 positionReadAt=now;
 await check.setViewportSize({width:1440,height:900});
 await check.goto(`${baseUrl}/#/terrain`);
 await check.reload();
 const surveyPanel=check.getByRole('region',{name:'Stationary terrain survey',exact:true});
 const arrows=check.locator('[data-terrain-downhill]');
 await surveyPanel.getByText(/^3 measured cells/).waitFor();
 if(await arrows.count())throw new Error('Magnitude-only calibration drew an arrow');
 const detourPanel=check.getByRole('region',{name:'Detour preview',exact:true});
 await detourPanel.getByRole('combobox',{name:'Work area for detour',exact:true}).selectOption('lawn');
 const replayPanel=check.getByRole('region',{name:'Dead reckoning replay',exact:true});
 const source=replayPanel.getByRole('combobox',{name:'Motion source',exact:true});
 await source.selectOption('saved');
 await replayPanel.getByText('Save a downhill calibration for this registered EPOS origin.',{exact:true}).waitFor();
 if(replayReads)throw new Error('Saved replay read before heading calibration');
 await surveyPanel.getByText('Replace calibration',{exact:true}).click();
 await surveyPanel.getByLabel('Level surface',{exact:true}).selectOption(refs[0].id);
 await surveyPanel.getByLabel('Measured incline',{exact:true}).selectOption(refs[1].id);
 await surveyPanel.getByLabel('Same incline, different heading',{exact:true}).selectOption(refs[2].id);
 await surveyPanel.getByLabel('Measured incline (degrees)',{exact:true}).fill('10');
 await surveyPanel.getByLabel('Downhill bearing (degrees clockwise from north)',{exact:true}).fill('0');
 await surveyPanel.getByRole('button',{name:'Save calibration',exact:true}).click();
 await surveyPanel.getByText(/^2 cells with agreeing downhill readings/).waitFor();
 const vector=locator=>locator.evaluate(path=>{
  const matrix=path.getCTM();
  const start=path.getPointAtLength(0).matrixTransform(matrix);
  const end=path.getPointAtLength(560).matrixTransform(matrix);
  return [end.x-start.x,end.y-start.y];
 });
 const [eastX,eastY]=await vector(check.locator('[data-terrain-downhill="90"]'));
 const [northX,northY]=await vector(check.locator('[data-terrain-downhill="0"]'));
 if(await arrows.count()!==2||eastX<=0||Math.abs(eastY)>0.001||northY<=0||Math.abs(northX)>0.001) {
  throw new Error('Downhill arrows did not match the verified east/north frame');
 }
 await replayPanel.getByRole('combobox',{name:'Saved motion window',exact:true}).selectOption(savedWindow.id);
 await replayPanel.getByRole('button',{name:'Run saved motion replay',exact:true}).click();
 await replayPanel.getByText('The saved ending pose agrees within the assumed bounds.',{exact:true}).waitFor();
 const replayPath=check.locator('[data-replay-path]'),fix=check.locator('[data-replay-fix]');
 const points=(await replayPath.getAttribute('points')).split(' ');
 if(points[0]!=='5000,5000'||points.at(-1)!=='5150,5000'||await fix.getAttribute('cx')!=='5164') {
  throw new Error('Replay lost recorded timing or replaced the estimate with the saved fix');
 }
 await replayPanel.getByText(/0\.38 s accepted · 0\.15 m estimated travel/).waitFor();
 const readsBeforeReview=replayReads;
 await replayPanel.getByText('Check wheel signs and turns',{exact:true}).click();
 const selectedCheck=replayPanel.getByRole('region',{name:'Selected window direction check',exact:true});
 const archiveCheck=replayPanel.getByRole('region',{name:'Wheel-sign choices across saved windows',exact:true});
 const cellsIn=(table,name)=>table.getByRole('row',{name}).getByRole('cell').allTextContents();
 if((await cellsIn(selectedCheck,/^Travel /)).join('|')!=='Forward|Forward|Agrees'||
    (await cellsIn(selectedCheck,/^Turn /)).join('|')!=='Unclear|Unclear|Unclear') {
  throw new Error('Selected travel or ambiguous turn was classified incorrectly');
 }
 if((await cellsIn(archiveCheck,/^As reported /)).join('|')!=='2 / 0 / 0|1 / 0 / 1'||
    (await cellsIn(archiveCheck,/^Both signs inverted /)).join('|')!=='0 / 2 / 0|0 / 1 / 1') {
  throw new Error('Archive wheel-sign counts differ');
 }
 const savedSelect=replayPanel.getByRole('combobox',{name:'Saved motion window',exact:true});
 await savedSelect.selectOption(turningWindow.id);
 if((await cellsIn(selectedCheck,/^Turn /)).join('|')!=='Left|Left|Agrees')throw new Error('Left turn did not agree with the poses');
 await savedSelect.selectOption(savedWindow.id);
 if(replayReads!==readsBeforeReview)throw new Error('Comparing wheel signs read the archive again');
 await check.setViewportSize({width:390,height:844});
 if(await savedSelect.evaluate(element=>element.getBoundingClientRect().width<260))throw new Error('Saved motion label was squeezed on phone');
 for(const table of [selectedCheck,archiveCheck]) {
  if(await table.evaluate(element=>element.scrollWidth>element.clientWidth+1))throw new Error('Wheel direction check columns did not fit on phone');
 }
 if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Saved replay overflowed on phone');
 await check.setViewportSize({width:1440,height:900});
 await source.selectOption('simulated');
 await replayPath.waitFor({state:'detached'});
 await detourPanel.getByRole('button',{name:'Choose route start',exact:true}).click();
 const mapCanvas=check.locator('svg.epos-canvas');
 await mapCanvas.scrollIntoViewIfNeeded();
 const anchor=await mapCanvas.evaluate(svg=>{
  const p=new DOMPoint(4000,5000).matrixTransform(svg.getScreenCTM());return {x:p.x,y:p.y};
 });
 await check.mouse.click(anchor.x,anchor.y);
 await replayPanel.getByLabel('Trace duration (s)',{exact:true}).fill('0.2');
 await replayPanel.getByRole('button',{name:'Run simulated replay',exact:true}).click();
 await replayPanel.getByText('The simulated trace ended within its limits.',{exact:true}).waitFor();
 if(await fix.count())throw new Error('Simulated replay plotted the saved ending pose');
 await source.selectOption('saved');
 await replayPanel.getByRole('button',{name:'Run saved motion replay',exact:true}).click();
 await fix.waitFor();
 calibration={...calibration,revision:'d'.repeat(64)};
 await check.getByRole('button',{name:'Refresh terrain',exact:true}).click();
 await replayPath.waitFor({state:'detached'});
 await replayPanel.getByRole('button',{name:'Run saved motion replay',exact:true}).click({trial:true});
 if(await fix.count())throw new Error('Old ending pose remained after calibration changed');
 await replayPanel.getByRole('button',{name:'Run saved motion replay',exact:true}).click();
 await replayPath.waitFor({state:'attached'});
 await check.getByRole('button',{name:'Read nearby positions',exact:true}).click();
 await surveyPanel.getByText('Refresh terrain for the current map registration.',{exact:true}).waitFor();
 if(await arrows.count()||await check.locator('[data-terrain-cell]').count()||await replayPath.count()||await fix.count()||await archiveCheck.count()) {
  throw new Error('Stale terrain or saved motion was plotted');
 }
 terrainReadAt=positionReadAt;
 await surveyPanel.getByRole('button',{name:'Refresh terrain',exact:true}).click();
 await check.locator('[data-terrain-downhill="90"]').waitFor();
 directionReady=false;
 await surveyPanel.getByRole('button',{name:'Refresh terrain',exact:true}).click();
 await surveyPanel.getByText('Calibrate downhill direction again for this EPOS origin.',{exact:true}).waitFor();
 if(await arrows.count()||await check.locator('[data-terrain-cell]').count()!==3)throw new Error('Origin change lost slope magnitudes or kept old arrows');
 await check.setViewportSize({width:390,height:844});
 const terrainOverflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(captures!==2||calibrations!==1||positionReads!==1||controls||terrainOverflow||errors.length)throw new Error('Terrain used an extra live request or overflowed on phone');
 await check.close();return {scope:'synthetic native sensor captures and terrain references',explicitRead:true,targetAndMapBound:true,
  zeroRPMRetained:true,noFalseCuttingOrTerrainCredit:true,onlyQualifiedObservationPoints:true,cacheReadNoRadio:true,
  failedReadRetainsSamples:true,noAutomaticRetry:true,exportMowerBound:true,bearingZeroSaved:true,
  eastAndNorthArrowsVerified:true,staleRegistrationHidesTerrain:true,originChangeKeepsMagnitudeOnly:true,
  savedReplayRequiresCalibration:true,savedAnchorAndTimingPreserved:true,endingPoseSeparate:true,
  calibrationAndRegistrationInvalidateSavedReplay:true,savedReplayPhoneFits:true,simulatedReplayStillWorks:true,replayReads,
  wheelDirectionTravelTurnAndUnclear:true,fourWheelSignChoicesCompared:true,wheelReviewUsesCachedWindows:true,
  wheelReviewPhoneColumnsFit:true,staleRegistrationHidesWheelReview:true,
  calibrations,positionReads,mowerCommands:controls,phoneOverflow:overflow||terrainOverflow,pageErrors:errors};
}
