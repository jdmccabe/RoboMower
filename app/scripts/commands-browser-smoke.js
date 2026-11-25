/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321') => {
  const check=await page.context().newPage(), sent=[];
  let parkChecks=0;
  const w={mode:'live',read_only:false,mowers:[],recording:{active:false,count:0},commands:[],
    snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Fixture'},observed_at:new Date().toISOString(),connected:true,battery_percent:80,
      status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:25,error_confirmable:true},capabilities:{workAreas:true,canConfirmError:true},
      work_areas:[{workAreaId:7,name:'Fixture lawn'}],positions:[],calendar:[],statistics:{},settings:{},planner:{}}};
  function parkReport(phase,state,activity) {
    const observed_at=new Date().toISOString(),source_timestamp=Date.now();
    const command=w.commands[0],fresh=phase!=='stale';
    const last_evidence=fresh?{phase,observed_at,source_timestamp}:command.verification.park.last_evidence;
    command.verification={observed_at,source_timestamp,status:{state,activity},newer_source_status:fresh,
      matches:phase==='docked'?true:phase==='stopped'?false:null,park:{phase,last_evidence}};
  }
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unexpected synthetic API request'}}));
  await check.route('**/api/workspace',route=>route.fulfill({json:w}));
  await check.route('**/api/site-map',route=>route.fulfill({json:{status:'not_connected'}}));
  await check.route('**/api/commands',async route=>{
    const input=route.request().postDataJSON();sent.push(input);
    w.commands=[{id:input.request_id,kind:input.kind,params:input.params,status:'accepted',message:'Accepted by Husqvarna. Physical execution is not yet confirmed.',created_at:new Date().toISOString(),verification:null}];
    if(input.kind==='ParkUntilNextSchedule')parkReport('park_requested','IN_OPERATION','NOT_APPLICABLE');
    await route.fulfill({json:w});
  });
  await check.route('**/api/commands/*/verify',async route=>{
    if(w.commands[0].kind==='ParkUntilNextSchedule') {
      parkChecks++;
      if(parkChecks===1)parkReport('travelling','IN_OPERATION','GOING_HOME');
      else if(parkChecks===2)parkReport('docked','RESTRICTED','PARKED_IN_CS');
      else parkReport('stale','RESTRICTED','PARKED_IN_CS');
    } else w.commands[0].verification={observed_at:new Date().toISOString(),status:{state:'PAUSED',activity:'NOT_APPLICABLE'},matches:true};
    await route.fulfill({json:w});
  });
  await check.route('**/api/refresh',route=>{
    parkReport('stopped','STOPPED','NOT_APPLICABLE');
    return route.fulfill({json:w});
  });
  try {
    await check.goto(`${baseUrl}/#/overview`);
    const card=check.locator('.mower-card');
    await card.getByRole('button',{name:'Mow',exact:true}).click();
    if(await card.getByRole('combobox',{name:'Action',exact:true}).inputValue()!=='Start')throw new Error('Mow must default to immediate timed mowing');
    await card.getByRole('button',{name:'Timed mowing',exact:true}).click();
    if(sent.length!==1||sent[0].kind!=='Start'||sent[0].params.minutes!==60)throw new Error('Default Mow did not send one timed Start');
    await card.getByRole('button',{name:'Mow',exact:true}).click();
    await card.getByRole('combobox',{name:'Action',exact:true}).selectOption('ResumeSchedule');
    await card.getByRole('button',{name:'Resume schedule',exact:true}).click();
    await card.getByRole('button',{name:'Check status',exact:true}).click();
    await card.getByText('Schedule override cleared. Check the reported activity below.',{exact:false}).waitFor();
    if(sent.length!==2||sent[1].kind!=='ResumeSchedule'||Object.keys(sent[1].params).length)throw new Error('Resume schedule must remain a separate command');
    await card.getByRole('button',{name:'Mow',exact:true}).click();
    await card.getByRole('combobox',{name:'Action',exact:true}).selectOption('StartInWorkArea');
    await card.getByLabel('Duration (minutes)',{exact:true}).fill('45');
    await card.getByRole('button',{name:'Mow one area',exact:true}).click();
    await card.getByRole('status',{name:'Latest command',exact:true}).getByText('API accepted',{exact:true}).waitFor();
    if(sent.length!==3||sent[2].kind!=='StartInWorkArea'||sent[2].params.minutes!==45||sent[2].params.area_id!==7)throw new Error('Incorrect timed area-start request');
    await card.getByRole('button',{name:'Check status',exact:true}).click();
    await card.getByText(/The latest cloud status matches the request/).waitFor();

    await card.getByRole('button',{name:'Park',exact:true}).click();
    await card.getByRole('button',{name:'Park until next schedule',exact:true}).click();
    const park=card.getByRole('status',{name:'Latest command',exact:true});
    const checkPark=()=>park.getByRole('button',{name:'Check status',exact:true}).click();
    await park.getByText(/reports a Park override/).waitFor();
    await checkPark();
    await park.getByText(/reports Going home/).waitFor();
    if(await park.getByText(/parked at the charger|cloud status matches/i).count())throw new Error('Park travel displayed as arrival');
    await check.getByRole('button',{name:'Refresh observation',exact:true}).click();
    await park.getByText(/Charger arrival is unconfirmed/).waitFor();
    await checkPark();
    await park.getByText(/is parked at the charger/).waitFor();
    await checkPark();
    await park.getByText(/cached or out-of-order report/).waitFor();
    await park.getByText(/Last fresh check.*parked at the charger/).waitFor();

    w.commands[0].verification={observed_at:new Date().toISOString(),status:{state:'IN_OPERATION',activity:'GOING_HOME'},matches:true};
    await check.setViewportSize({width:390,height:844});
    await check.reload();
    const mobile=check.locator('.mower-card');
    await mobile.getByText(/Saved Park status from an earlier check/).waitFor();
    if(await mobile.getByText(/parked at the charger|cloud status matches/i).count())throw new Error('Legacy Park report displayed as arrival');
    await mobile.getByRole('button',{name:'Pause',exact:true}).click();
    await mobile.getByRole('status',{name:'Latest command',exact:true}).getByText('Pause',{exact:true}).waitFor();
    await check.goto(`${baseUrl}/#/recovery`);
    await check.getByRole('button',{name:'Acknowledge error',exact:true}).click();
    await check.getByRole('status',{name:'Latest command',exact:true}).getByText('Acknowledge error',{exact:true}).waitFor();
    if(sent.at(-1).kind!=='ConfirmError'||sent.at(-1).params.error_code!==25)throw new Error('Acknowledgement was not bound to the displayed fault');
    if(sent.length!==6||sent[3].kind!=='ParkUntilNextSchedule'||parkChecks!==3)throw new Error('Expected a single Park submission and three status checks');
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Mobile control overflow');
    return {scope:'synthetic browser; no mower commands',timedAreaStart:true,acceptanceSeparateFromExecution:true,readOnlyStatusVerification:true,
      parkTravelSeparateFromDock:true,parkRefreshShowsStop:true,parkLastFreshCheckRetained:true,legacyParkMatchNotTreatedAsArrival:true,
      parkSubmissions:1,parkChecks,mobilePause:true,errorBoundAcknowledgement:true,submittedExactly:sent.length,mobileOverflow:false};
  } finally {await check.close();}
}
