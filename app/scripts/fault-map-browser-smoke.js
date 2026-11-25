/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const sha='a'.repeat(64),now=new Date().toISOString(),workspace={mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',observed_at:now,mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 const map={status:'ready',source_sha256:sha,downloaded_at:now,geometry_count:1,point_count:4,bounds:[0,0,20000,16000],counts:{work_area:1},features:[{id:'lawn',label:'Fixture lawn',kind:'work_area',shape:'polygon',points:[[0,0],[20000,0],[20000,16000],[0,16000]]}]};
 const report=(id,code,category,point,day)=>({id,code,category,point,time:Date.UTC(2026,10,day,1)/1000,severity:'ERROR',location:point?'reported_gps':'not_reported',off_map:false,duration_seconds:null});
 const data={status:'ready',mower_id:'fixture',map_sha256:sha,categories:[{id:'trapped',label:'Trapped reports',codes:[9]},{id:'collision',label:'Chassis collision reports',codes:[148]},{id:'position',label:'Position-fix reports (duration unknown)',codes:[93,111]},{id:'dock',label:'Stuck in charging station reports',codes:[16]}],counts:{trapped:1,collision:1,position:2,dock:0},reports:[report('a',93,'position',[1000,1000],3),report('b',93,'position',[1500,1500],3),report('c',9,'trapped',[6000,6500],4),report('d',148,'collision',null,3)],unclassified_reports:2,unlocated_reports:1,off_map_reports:0,archived_messages:6,truncated:false,cell_size_mm:5000,messages_read_at:now,note:'GPS accuracy and outage duration are not supplied.'};
 let registered=true,refreshes=0,commands=0,positionReads=0,positionReadAt=null,faultReadAt=null,episodeReadAt=null,terrainReadAt=null;
 let pendingTravel=null,travelLimit=false;
 const location=()=>positionReadAt?{status:'ready',mower_id:'fixture',map_sha256:sha,captured_at:positionReadAt,markers:[],configured:true,
  calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}}:{status:'needs_read',markers:[],configured:false};
 const routeReports=[...data.reports,report('e',148,'collision',[12000,7000],3),
  {...report('off',9,'trapped',[-200,7500],4),off_map:true},
  {...report('conflict',148,'collision',[16000,9000],4),location:'conflicting_reports'}];
 const episode=(id,category,code,day,point,outcome='reported_cleared')=>({id,category,code,
  first_observed:new Date(Date.UTC(2026,10,day,1)).toISOString(),observed_span_seconds:60,beginning:'transition_observed',outcome,closure_observed_at:now,
  location_status:point?'stationary_during_report_span':'no_qualified_cell',
  position:point?{point,cell_origin:point.map(axis=>Math.floor(axis/2000)*2000),accuracy_mm:60,read_at:now}:null});
 const episodes=[episode('trapped-1','trapped',9,4,[9100,6500]),episode('trapped-2','trapped',9,3,[9200,6500]),
  episode('trapped-unknown','trapped',9,3,null,'observation_gap'),episode('collision-1','collision',148,3,[12300,6500])];
 const slopeCells=[[2000,5,90],[3000,7,270],[4000,6,0],[5000,4,null]].map(([x,slope,bearing])=>({
  x_mm:x,y_mm:7000,slope_deg:slope,quality:'cross_heading',spread_deg:0,observations:2,
  downhill:bearing===null?null:{bearing_deg:bearing,spread_deg:2,observations:2},
 }));
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:workspace}));
 await check.route('**/api/site-map',r=>r.fulfill({json:map}));
 await check.route('**/api/map-locations',r=>r.fulfill({json:location()}));
 await check.route('**/api/map-locations/read',r=>{
  positionReads++;positionReadAt=new Date(Date.parse(now)+60000).toISOString();return r.fulfill({json:location()});
 });
 await check.route('**/api/ground-notes',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',map_sha256:sha,entries:[]}}));
 await check.route('**/api/terrain?*',r=>r.fulfill({json:{
  status:terrainReadAt?'ready':'needs_registration',mower_id:'fixture',map_sha256:sha,registration_read_at:terrainReadAt,
  direction_ready:!!terrainReadAt,candidates:[],cell_size_mm:1000,cells:terrainReadAt?slopeCells:[],
  calibration:{revision:'b'.repeat(64),reference_deg:12,check_error_deg:.4,direction:{reference_bearing_deg:90,check_error_deg:0}},
 }}));
 await check.route('**/api/fault-reports',r=>r.fulfill({json:{...data,status:registered?'ready':'needs_registration',
  registration_read_at:faultReadAt,reports:positionReadAt?routeReports:data.reports}}));
 await check.route('**/api/fault-episode-map?*',async r=>{
  const params=new URL(r.request().url()).searchParams;
  if(params.get('expected_mower_id')!=='fixture'||params.get('expected_map_sha256')!==sha)throw new Error('Incorrect episode map target');
  const from=params.get('from_day'),through=params.get('through_day');
  const included=day=>(!from||day>=from)&&(!through||day<=through);
  const earlier=included('2026-11-03'),later=included('2026-11-04');
  const travel={from_day:from,through_day:through,limit_reached:travelLimit,
   cells:!episodeReadAt||travelLimit||!earlier&&!later?[]:[{origin:[8000,6000],
    distance_mm:(earlier?1200:0)+(later?600:0),pair_count:(earlier?3:0)+(later?2:0),entry_count:earlier?2:0}]};
  if(pendingTravel)await pendingTravel;
  return r.fulfill({json:{status:episodeReadAt?'ready':'needs_registration',mower_id:'fixture',map_sha256:sha,
   registration_read_at:episodeReadAt,episodes,categories:[{id:'trapped',label:'Trapped'},{id:'collision',label:'Chassis collision'},
    {id:'dock',label:'Stuck in charging station'}],truncated:false,cell_size_mm:2000,travel}});
 });
 await check.route('**/api/activity',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',unread:0,total:1,commands:[],events:[
  {id:'trapped-1',kind:'fault_episode',observed_at:now,notice:false,title:'Reported trapped episode',data:episodes[0]},
 ]}}));
 await check.route('**/api/satellite-search-map**',r=>r.fulfill({json:{status:positionReadAt?'ready':'needs_registration',mower_id:'fixture',
  map_sha256:sha,registration_read_at:positionReadAt,truncated:false,cell_size_mm:2000,max_accuracy_mm:250,max_read_age_seconds:60,
  episodes:positionReadAt?[{id:'long-search',first_observed:now,duration_seconds:800,location_status:'prior_position',
   prior_position:{point:[14500,7000],cell_origin:[14000,6000],accuracy_mm:100,read_at:now,age_seconds:10,source:'nearby_position'}}]:[]}}));
 await check.route('**/api/details/messages/download',r=>{refreshes++;return r.fulfill({json:{status:'ready',mower_id:'fixture'}})});
 await check.route('**/api/commands**',r=>{commands++;return r.fulfill({status:500,json:{detail:'Forbidden'}})});
 await check.goto(`${baseUrl}/#/terrain`);
 await check.getByRole('heading',{name:'Fault-report heat map',exact:true}).waitFor();
 const episodePanel=check.getByRole('region',{name:'Observed fault episodes',exact:true});
 const episodeCell=check.locator('[data-episode-cell]');
 await episodePanel.getByText(/Register the selected map/).waitFor();
 if(await episodeCell.count())throw new Error('An unregistered episode position appeared on the map');
 await check.waitForFunction(()=>document.querySelectorAll('[data-fault-cell]').length===2);
 if(await check.locator('[data-fault-cell="0:0"]').getAttribute('data-report-count')!=='2')throw new Error('Cell count does not match distinct reports');
 await check.getByLabel('Fault reports from date',{exact:true}).fill('2026-11-03');
 await check.getByLabel('Fault reports to date',{exact:true}).fill('2026-11-03');
 await check.waitForFunction(()=>document.querySelectorAll('[data-fault-cell]').length===1);
 await check.getByRole('checkbox',{name:/Position-fix reports/}).uncheck();
 if(await check.locator('[data-fault-cell]').count()!==0)throw new Error('Unlocated collision report became a plotted point');
 await check.getByRole('checkbox',{name:/Position-fix reports/}).check();
 await check.getByLabel('Show individual reported GPS',{exact:true}).check();
 if(await check.locator('[data-fault-point]').count()!==2)throw new Error('Reported point filter differs from cells');
 await check.getByRole('button',{name:'Refresh mower messages',exact:true}).click();
 await check.waitForFunction(()=>document.querySelectorAll('[data-fault-cell]').length===1);
 registered=false;await check.getByRole('button',{name:'Refresh saved reports',exact:true}).click();
 await check.getByText('The installed coordinate frame has not been verified.',{exact:false}).waitFor();
 if(await check.locator('[data-fault-cell]').count()||await check.locator('[data-fault-point]').count())throw new Error('Unregistered frame still plotted supplied points');
 registered=true;positionReadAt=now;faultReadAt=now;episodeReadAt=now;terrainReadAt=now;
 await check.reload();
 await episodePanel.getByText(/3 episodes · 2 placed in 1 cell/).waitFor();
 if(await episodeCell.getAttribute('data-episode-count')!=='2')throw new Error('Episode density counted the wrong reports');
 await episodePanel.getByText('Inspect observed episodes (3)',{exact:true}).click();
 await episodePanel.getByRole('cell',{name:/^Observation gap · outcome unknown/}).waitFor();
 await episodePanel.getByText('Qualified position unavailable',{exact:true}).waitFor();
 const travelDetails=episodePanel.locator('details').filter({hasText:'Compare sampled travel in fault cells'});
 await travelDetails.locator('summary').click();
 const travelRow=travelDetails.getByRole('row').nth(1);
 await travelDetails.getByRole('button',{name:'Locate fault cell 8000,6000',exact:true}).waitFor();
 if((await travelRow.getByRole('cell').allTextContents()).slice(1).join('|')!=='2|1.8 m|5|2') {
  throw new Error('Same-cell episodes duplicated travel or changed its counts');
 }
 const category=episodePanel.getByRole('combobox',{name:'Episode type',exact:true});
 await category.selectOption('collision');
 await check.locator('[data-episode-category="collision"]').waitFor();
 if(await episodeCell.count()!==1||await episodeCell.getAttribute('data-episode-count')!=='1')throw new Error('Episode categories mixed their cells');
 await travelRow.getByRole('cell',{name:'No qualifying sample',exact:true}).waitFor();
 if((await travelRow.getByRole('cell').allTextContents()).slice(1).join('|')!=='1|No qualifying sample|—|—') {
  throw new Error('Unsampled cell was treated as a zero travel reading');
 }
 await category.selectOption('trapped');
 let releaseTravel;
 pendingTravel=new Promise(resolve=>{releaseTravel=resolve;});
 try {
  await episodePanel.getByLabel('Episode first seen from (UTC)',{exact:true}).fill('2026-11-04');
  await travelDetails.getByText('Reading saved travel for these dates…',{exact:true}).waitFor();
  if(await travelRow.count())throw new Error('Travel from the earlier date filter remained visible');
 } finally {
  pendingTravel=null;releaseTravel();
 }
 await episodePanel.getByText(/1 episode · 1 placed/).waitFor();
 await travelRow.getByRole('cell',{name:'0.6 m',exact:true}).waitFor();
 if((await travelRow.getByRole('cell').allTextContents()).slice(1).join('|')!=='1|0.6 m|2|0') {
  throw new Error('Travel comparison used a different date window from the episodes');
 }
 if(await episodeCell.getAttribute('data-episode-count')!=='1')throw new Error('Episode date filter did not update its count');
 const panel=check.getByRole('region',{name:'Detour preview',exact:true});
 await panel.getByRole('combobox',{name:'Work area for detour'}).selectOption('lawn');
 const svg=check.locator('svg.epos-canvas');
 async function pick(label,x,y){
  await panel.getByRole('button',{name:`Choose route ${label}`,exact:true}).click();
  await panel.getByText(`Select the ${label} on the map.`,{exact:true}).waitFor();
  await svg.scrollIntoViewIfNeeded();
  const at=await svg.evaluate((el,p)=>{
   const screen=new DOMPoint(p.x,p.y).matrixTransform(el.getScreenCTM());return {x:screen.x,y:screen.y};
  },{x,y});
  await check.mouse.click(at.x,at.y);
 }
 await pick('start',1000,7200);await pick('finish',19000,7200);
 const avoid=panel.getByRole('checkbox',{name:'Avoid selected trapped and collision report cells'});
 const avoidEpisodes=panel.getByRole('checkbox',{name:'Avoid selected observed episode cells',exact:true});
 const compare=panel.getByRole('button',{name:'Compare routes',exact:true});
 const route=check.locator('[data-detour-route="alternative"]'),cells=check.locator('[data-detour-report]');
 const avoidedEpisodes=check.locator('[data-detour-episode]');
 await compare.click();await route.waitFor();
 if(await avoidEpisodes.isChecked()||await avoidedEpisodes.count())throw new Error('Episode avoidance was enabled by default');
 await avoidEpisodes.check();await route.waitFor({state:'detached'});
 await panel.getByText(/^1 selected stationary cell /).waitFor();
 await compare.click();await route.waitFor();
 if(await avoidedEpisodes.getAttribute('data-detour-episode')!=='8000,6000'||await avoidedEpisodes.getAttribute('width')!=='2000') {
  throw new Error('Trapped episode used the wrong grid');
 }
 await panel.getByRole('columnheader',{name:'Episode cells within clearance',exact:true}).waitFor();
 const episodeCounts=async()=>Promise.all(['Shortest preview','Detour'].map(async label=>{
  const row=panel.getByRole('row',{name:new RegExp(`^${label} `)});
  return (await row.getByRole('cell').allTextContents()).at(-1);
 }));
 if((await episodeCounts()).join(',')!=='1,0')throw new Error('Episode clearance counts differ');
 await category.selectOption('collision');await route.waitFor({state:'detached'});
 await panel.getByText(/^0 selected stationary cells/).waitFor();
 await episodePanel.getByLabel('Episode first seen from (UTC)',{exact:true}).fill('2026-11-03');
 await compare.click();await route.waitFor();
 if(await avoidedEpisodes.getAttribute('data-detour-episode')!=='12000,6000')throw new Error('The selected episode category did not change the detour cells');
 const episodeThrough=episodePanel.getByLabel('Episode first seen through (UTC)',{exact:true});
 await episodeThrough.fill('2026-11-02');await route.waitFor({state:'detached'});
 await panel.getByText('Choose a valid UTC date range in Observed fault episodes.',{exact:true}).waitFor();
 await travelDetails.getByText('Choose a valid UTC date range to compare travel.',{exact:true}).waitFor();
 if(await travelRow.count())throw new Error('Invalid episode dates kept the travel values visible');
 if(await compare.isEnabled())throw new Error('An invalid episode date range allowed comparison');
 await episodeThrough.fill('2026-11-04');
 await avoid.check();await compare.click();await route.waitFor();
 const mixed=await panel.getByRole('row',{name:/Shortest preview/}).getByRole('cell').allTextContents();
 if(mixed.slice(-3).join(',')!=='1,2,1'||await cells.count()!==2||await avoidedEpisodes.count()!==1) {
  throw new Error('The comparison mixed episode, report or search counts');
 }
 const desktopViewport=check.viewportSize();
 await check.setViewportSize({width:390,height:844});
 const resultsTable=panel.getByRole('region',{name:'Route comparison results',exact:true});
 if(await resultsTable.evaluate(element=>element.scrollWidth>element.clientWidth+1)) {
  throw new Error('Phone layout hid the episode clearance count');
 }
 await check.setViewportSize(desktopViewport);
 await avoidEpisodes.uncheck();await route.waitFor({state:'detached'});
 await avoid.check();
 await panel.getByText(/2 selected report cells from the fault-report heat map/).waitFor();
 await compare.click();await route.waitFor();
 if(await cells.count()!==2||await cells.first().getAttribute('width')!=='5000')throw new Error('Incorrect report detour cells');
 const baseline=await panel.getByRole('row',{name:/Shortest preview/}).getByRole('cell').allTextContents();
 const alternate=await panel.getByRole('row',{name:/^Detour/}).getByRole('cell').allTextContents();
 if(baseline.slice(-2).join(',')!=='1,2'||alternate.slice(-2).join(',')!=='0,0')throw new Error('Route hazard counts differ');
 await check.getByLabel('Fault reports from date',{exact:true}).fill('2026-11-04');
 await route.waitFor({state:'detached'});await compare.click();await route.waitFor();
 if(await cells.count()!==1||await cells.first().getAttribute('data-detour-report')!=='5000,5000')throw new Error('Fault date did not change the route cells');
 await check.getByRole('checkbox',{name:/Trapped reports/}).uncheck();
 await route.waitFor({state:'detached'});await compare.click();await route.waitFor();
 if(await cells.count())throw new Error('Unselected report category still changed route');
 await check.getByRole('checkbox',{name:/Trapped reports/}).check();
 await compare.click();await route.waitFor();
 await avoidEpisodes.check();await compare.click();await route.waitFor();
 const avoidSteep=panel.getByRole('checkbox',{name:'Avoid steep measured cells',exact:true});
 await avoidSteep.check();
 await panel.getByLabel('Slope limit (°)',{exact:true}).fill('10');
 await compare.click();await route.waitFor();
 const directionTable=panel.getByRole('region',{name:'Directional slope estimates',exact:true});
 await directionTable.waitFor();
 const directionValues=await directionTable.getByRole('row',{name:/^Shortest preview/}).getByRole('cell').allTextContents();
 if(directionValues.slice(-5).join('|')!=='7.0°|5.0°|6.0°|3.00 m|15.00 m'||await directionTable.getByRole('row',{name:/^Detour/}).count()!==1) {
  throw new Error('Directional slopes or route distances differ');
 }
 await check.setViewportSize({width:390,height:844});
 if(await directionTable.evaluate(element=>element.scrollWidth>element.clientWidth+1)) {
  throw new Error('Phone layout hid a directional slope column');
 }
 await check.setViewportSize(desktopViewport);
 await check.getByRole('button',{name:'Refresh terrain',exact:true}).click();
 await directionTable.waitFor({state:'detached'});
 await compare.click({trial:true});
 if(await directionTable.count())throw new Error('Refreshed terrain restored the earlier directional estimates');
 await compare.click();
 await directionTable.waitFor();
 await Promise.all([
  check.waitForResponse(r=>new URL(r.url()).pathname==='/api/fault-reports'),
  check.getByRole('button',{name:'Read nearby positions',exact:true}).click(),
 ]);
 await route.waitFor({state:'detached'});
 await directionTable.waitFor({state:'detached'});
 await episodeCell.waitFor({state:'detached'});
 if(await travelRow.count())throw new Error('Stale map registration still showed a travel comparison');
 await panel.getByText('Refresh saved fault reports for this map registration.',{exact:true}).waitFor();
 await panel.getByText('Refresh saved episodes for this map registration.',{exact:true}).waitFor();
 if(await avoidedEpisodes.count())throw new Error('An earlier episode overlay survived the registration change');
 if(await compare.isEnabled())throw new Error('Stale fault registration allowed routing');
 await avoid.uncheck();
 if(await compare.isEnabled())throw new Error('Stale episode registration allowed comparison');
 await avoidEpisodes.uncheck();
 await panel.getByText('Refresh the steepness map for the registered EPOS map.',{exact:true}).waitFor();
 if(await compare.isEnabled())throw new Error('Stale terrain registration allowed comparison');
 await avoidSteep.uncheck();await compare.click();await route.waitFor();
 if(await cells.count())throw new Error('Search-only detour included report cells');
 faultReadAt=positionReadAt;
 episodeReadAt=positionReadAt;
 travelLimit=true;
 await episodePanel.getByRole('button',{name:'Refresh saved episodes',exact:true}).click();
 await episodeCell.waitFor();
 await travelDetails.getByText('Too many travel cells. Narrow the UTC date range.',{exact:true}).waitFor();
 if(await travelRow.count())throw new Error('Travel limit presented an empty result as measured evidence');
 travelLimit=false;
 await check.getByRole('button',{name:'Refresh saved reports',exact:true}).click();
 await avoid.check();await compare.click();await route.waitFor();
 if(await cells.count()!==1)throw new Error('Current registration did not restore report avoidance');
 await avoidEpisodes.check();await compare.click();await route.waitFor();
 if(await avoidedEpisodes.count()!==1)throw new Error('Current registration did not restore episode avoidance');
 await episodePanel.getByRole('button',{name:'Refresh saved episodes',exact:true}).click();
 await route.waitFor({state:'detached'});
 await panel.getByText(/^1 selected stationary cell /).waitFor();
 if(await route.count())throw new Error('A completed archive read restored an outdated episode detour');
 await category.selectOption('trapped');
 await travelRow.getByRole('cell',{name:'1.8 m',exact:true}).waitFor();
 const plan=check.locator('details.feature-plan').filter({hasText:'Everything planned for terrain & incidents'});
 await plan.locator('summary').click();
 const feature=plan.locator('.feature-row').filter({hasText:'Detour comparison'});
 await feature.getByText('PC preview available. Field route validation pending',{exact:true}).waitFor();
 await check.setViewportSize({width:390,height:844});
 const travelTable=travelDetails.getByRole('region',{name:'Sampled travel at fault cells',exact:true});
 if(await travelTable.evaluate(element=>element.scrollWidth>element.clientWidth+1)) {
  throw new Error('Phone layout hid some of the travel comparison columns');
 }
 const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(overflow||errors.length||refreshes!==1||positionReads!==1||commands||await check.locator('[data-map-id]').count()!==1)throw new Error('Fault layer changed the map or sent a control');
 await check.goto(`${baseUrl}/#/history`);
 await check.getByText('60 s observed · Fresh report showed clear',{exact:true}).waitFor();
 if(errors.length||commands)throw new Error('Episode history sent a control or raised an error');
 await check.close();return {scope:'synthetic archived fault reports and observed episodes',densityCells:true,mowerClockDateFilter:true,categoryFilter:true,
  unlocatedNotPlotted:true,individualGPS:true,registrationGate:true,oneExplicitMessageRefresh:true,baseMapUnchanged:true,
  mixedSearchAndReportDetour:true,reportFiltersInvalidateRoute:true,staleRegistrationBlocksReports:true,searchOnlyStillWorks:true,
  automaticCacheReadAfterRegistration:true,featureCatalogueEntry:true,episodeCounts:true,episodeCategoryAndDateFilters:true,
  unlocatedEpisodeRetained:true,episodeRegistrationGate:true,episodeTimeline:true,episodeAvoidanceOptIn:true,
  episodeDetourUsesOwnGridAndCount:true,episodeSelectionAndReadInvalidateDetour:true,staleEpisodeRegistrationBlocksComparison:true,
  phoneEpisodeCountsFit:true,episodeTravelCountedOnce:true,episodeTravelUsesCurrentDates:true,
  unsampledEpisodeTravelExplicit:true,staleRegistrationHidesEpisodeTravel:true,episodeTravelLimitWithheld:true,
  invalidDatesKeepTravelPanelOpen:true,phoneEpisodeTravelFits:true,
  directionalSlopeEstimatesForBothRoutes:true,unknownDirectionalDistanceSeparate:true,
  terrainRefreshAndRegistrationClearDirection:true,phoneDirectionalSlopeColumnsFit:true,
  mowerCommands:commands,phoneOverflow:overflow,pageErrors:errors};
}
