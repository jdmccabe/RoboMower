/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),sent=[];
 const days=['monday','tuesday','wednesday','thursday','friday','saturday','sunday'];
 const task={start:1380,duration:90,workAreaId:7,...Object.fromEntries(days.map(d=>[d,d==='monday']))};
 const area={workAreaId:7,name:'Fixture lawn',type:'SYSTEMATIC',enabled:true,cuttingHeight:50,orientation:900,orientationShift:900,overlap:50};
 const w={mode:'live',read_only:false,recording:{active:false,count:0},commands:[],mowers:[],snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Fixture'},observed_at:new Date().toISOString(),connected:true,battery_percent:80,status:{state:'PAUSED'},capabilities:{workAreas:true,headlights:true},work_areas:[area],calendar:{tasks:[task]},positions:[],settings:{headlight:{mode:'ALWAYS_OFF'}},statistics:{},planner:{}}};
 const detail=(data)=>({status:'ready',mower_id:'fixture',observed_at:new Date().toISOString(),fingerprint:'a'.repeat(64),data});
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:w}));
  await check.route('**/api/maintenance',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',entries:[]}}));
 await check.route('**/api/details/calendar**',r=>r.fulfill({json:detail({tasks:[task],area_id:7,clock:'mower_local'})}));
 await check.route('**/api/details/work-area**',r=>r.fulfill({json:detail(area)}));
 await check.route('**/api/commands',async r=>{const p=r.request().postDataJSON();sent.push(p);w.commands=[{id:p.request_id,kind:p.kind,params:p.params,status:'accepted',message:'Accepted by Husqvarna.',created_at:new Date().toISOString()}];await r.fulfill({json:w})});
 async function submit(name){await Promise.all([check.waitForResponse(r=>r.url().endsWith('/api/commands')),check.getByRole('button',{name,exact:true}).click()])}
 try{
  await check.goto('http://127.0.0.1:8321/#/schedule');
  await check.getByRole('form',{name:'Schedule editor',exact:true}).waitFor();
  await check.getByRole('button',{name:'Copy window 1',exact:true}).click();
  await check.getByRole('button',{name:'Add window',exact:true}).click();
  await check.getByRole('button',{name:'Remove window 2',exact:true}).click();
  await submit('Save schedule to mower');
  if(sent[0].kind!=='SetCalendar'||sent[0].params.area_id!==7||sent[0].params.tasks.length!==2||sent[0].params.tasks[0].duration!==90||sent[0].expected_mower_id!=='fixture')throw new Error('Schedule scope or overnight duration lost');
  await check.goto('http://127.0.0.1:8321/#/mower');
  await check.getByLabel('Cutting height (%)',{exact:true}).fill('60');
  await check.getByLabel('Area enabled',{exact:true}).uncheck();
  await submit('Save area settings');
  if(sent[1].kind!=='SetArea'||sent[1].params.changes.cuttingHeight!==60||sent[1].params.expected.cuttingHeight!==50||sent[1].params.changes.enable!==false)throw new Error('Area change/expected values incorrect');
  await check.getByLabel('Lighting mode',{exact:true}).selectOption('EVENING_ONLY');
  await submit('Save headlight mode');
  if(sent[2].kind!=='SetHeadlight'||sent[2].params.expected_mode!=='ALWAYS_OFF')throw new Error('Headlight baseline lost');
  await check.setViewportSize({width:390,height:844});
  if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Editor mobile overflow');
  return {scope:'synthetic browser; no actual mower changes',calendarCopyAddRemove:true,overnightDurationPreserved:true,areaScopePreserved:true,partialAreaSettings:true,headlightSettings:true,expectedValuesIncluded:true,mobileOverflow:false};
 }finally{await check.close()}
}
