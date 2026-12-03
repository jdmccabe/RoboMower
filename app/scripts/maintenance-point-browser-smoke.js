/* Isolated synthetic UI check. Every API request is intercepted. */
async (page,baseUrl='http://127.0.0.1:8321') => {
  const check=await page.context().newPage(),sent=[],errors=[];
  check.on('pageerror',error=>errors.push(error.message));
  let checks=0;
  const w={mode:'live',read_only:false,mowers:[],recording:{active:false,count:0},commands:[],
    snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Fixture'},observed_at:new Date().toISOString(),connected:true,battery_percent:100,
      status:{state:'IN_OPERATION',activity:'PARKED_IN_CS',mode:'HOME',error_code:0},capabilities:{workAreas:true},
      work_areas:[],positions:[],calendar:[],statistics:{},settings:{},planner:{}}};
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unexpected synthetic API request'}}));
  await check.route('**/api/workspace',route=>route.fulfill({json:w}));
  await check.route('**/api/site-map',route=>route.fulfill({json:{status:'not_connected'}}));
  await check.route('**/api/commands',async route=>{
    const input=route.request().postDataJSON();sent.push(input);
    w.commands=[{id:input.request_id,kind:input.kind,params:input.params,status:'accepted',message:'Accepted',created_at:new Date().toISOString(),verification:null}];
    await route.fulfill({json:w});
  });
  const phases=['at_charger','satellite_search','travelling','parked_reported','stale','manual_action'];
  await check.route('**/api/commands/*/verify',async route=>{
    const phase=phases[checks++],fresh=phase!=='stale';
    const last=w.commands[0].verification?.maintenance.last_evidence;
    const at=new Date().toISOString();
    w.commands[0].verification={observed_at:at,source_timestamp:Date.now(),status:w.snapshot.status,newer_source_status:fresh,
      matches:phase==='parked_reported'?true:phase==='manual_action'?false:null,
      maintenance:{phase,last_evidence:fresh?{phase,observed_at:at,source_timestamp:Date.now()}:last}};
    await route.fulfill({json:w});
  });
  try {
    await check.goto(`${baseUrl}/#/overview`);
    const card=check.locator('.mower-card');await card.getByRole('button',{name:'Park',exact:true}).click();
    const choice=card.getByRole('combobox',{name:'Action',exact:true});
    await choice.selectOption('ParkAtMaintenancePoint');
    if(await choice.locator('option:checked').isDisabled())throw new Error('Maintenance action is still a disabled placeholder');
    await card.getByText(/may leave its charger and move/).waitFor();
    await card.getByText(/nearby Bluetooth is not needed/).waitFor();
    if(await card.getByText(/not yet supported|unavailable/).count())throw new Error('Obsolete unavailable label remains');
    await card.getByRole('button',{name:'Park at Maintenance Point',exact:true}).click();
    if(sent.length!==1||sent[0].kind!=='ParkAtMaintenancePoint'||sent[0].expected_mower_id!=='fixture'||Object.keys(sent[0].params).length)throw new Error('Wrong maintenance command');
    const result=card.getByRole('status',{name:'Latest command',exact:true});
    await result.getByText(/Arrival is not yet verified/).waitFor();
    const verify=()=>result.getByRole('button',{name:'Check status',exact:true}).click();
    await verify();await result.getByText(/still reported at the charger/).waitFor();
    if(await result.getByText(/is parked at the charger|reports stopped in maintenance mode/).count())throw new Error('Charger treated as maintenance arrival');
    await verify();await result.getByText(/searching for satellites/).waitFor();
    await verify();await result.getByText(/travel in maintenance mode/).waitFor();
    await verify();await result.getByText(/Confirm that it is at your maintenance point/).waitFor();
    await verify();await result.getByText(/cached or out of order/).waitFor();await result.getByText(/Last fresh report/).waitFor();
    await check.setViewportSize({width:390,height:844});await check.reload();
    await verify();await result.getByText(/normal controls may require manual action/).waitFor();
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Maintenance control overflows phone layout');
    if(sent.length!==1||checks!==6||errors.length)throw new Error(JSON.stringify({sent:sent.length,checks,errors}));
    return {scope:'Synthetic browser;all API calls intercepted;no real mower command',maintenanceSubmission:1,readOnlyChecks:6,
      enabledAction:true,correctDestination:true,chargerNotArrival:true,satelliteAndTravelReports:true,physicalArrivalLimit:true,staleProgressRetained:true,mobileOverflow:false};
  } finally {await check.close();}
}
