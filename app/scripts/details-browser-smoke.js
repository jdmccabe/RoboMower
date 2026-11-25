/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page) => {
  const check=await page.context().newPage();let downloads=0;
  const w={mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Fixture'},status:{},capabilities:{},work_areas:[],positions:[],calendar:[],statistics:{totalCuttingTime:7200,numberOfCollisions:0},settings:{},planner:{}}};
  const catalogue={scope:'Inspected fixture',counts:{explicit_policy_rows:1},messages:[{code:25,label:'Cutting system blocked',symbol:'CUTTING',explicit_native_policy:true,fatal_with_override_off:true,confirmable_with_override_off:true}]};
  const messages={status:'ready',mower_id:'fixture',observed_at:new Date().toISOString(),fingerprint:'fixture',data:{messages:[{time:1793660400000,code:25,severity:'ERROR'}]}};
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}}));
  await check.route('**/api/workspace',route=>route.fulfill({json:w}));
  await check.route('**/api/maintenance',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',entries:[]}}));
  await check.route('**/api/history',route=>route.fulfill({json:{observations:[]}}));
  await check.route('**/api/fault-catalogue',route=>route.fulfill({json:catalogue}));
  await check.route('**/api/details/messages',route=>route.fulfill({json:{status:'not_downloaded'}}));
  await check.route('**/api/details/messages/download',route=>{downloads++;return downloads===1?route.fulfill({json:messages}):route.fulfill({status:502,json:{detail:'Synthetic read failure'}})});
  try {
    await check.goto('http://127.0.0.1:8321/#/history');
    await check.getByRole('cell',{name:'Cutting system blocked',exact:true}).waitFor();
    if(downloads!==1)throw new Error('Message download repeated');
    await check.getByRole('button',{name:'Refresh',exact:true}).click();
    await check.getByRole('alert').getByText(/previous messages are retained/).waitFor();
    await check.getByRole('cell',{name:'Cutting system blocked',exact:true}).waitFor();
    await check.goto('http://127.0.0.1:8321/#/recovery');
    await check.getByLabel('Search fault reference').fill('cutting');
    await check.getByText('1 matching message codes',{exact:true}).click();
    await check.getByRole('cell',{name:'Cutting system blocked',exact:true}).waitFor();
    await check.getByLabel('Search fault reference').fill('unknown fixture');
    await check.getByText('0 matching message codes',{exact:true}).waitFor();
    await check.goto('http://127.0.0.1:8321/#/mower');
    await check.getByRole('heading',{name:'Mowing and charging statistics',exact:true}).waitFor();
    await check.getByText('2 h',{exact:true}).waitFor();
    await check.setViewportSize({width:390,height:844});
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Mobile details overflow');
    return {scope:'synthetic browser',cloudMessages:true,failedRefreshRetainsMessages:true,faultSearch:true,reportedHours:true,mobileOverflow:false};
  } finally{await check.close();}
}
