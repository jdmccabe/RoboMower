/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const now=new Date().toISOString(),workspace={mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',observed_at:now,mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 let captures=0,commands=0;
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:workspace}));
 await check.route('**/api/history',r=>r.fulfill({json:{observations:[]}}));
 await check.route('**/api/activity',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',events:[],commands:[],unread:0,total:0}}));
 await check.route('**/api/jobs',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',jobs:[]}}));
 await check.route('**/api/commands**',r=>{commands++;return r.fulfill({status:500,json:{detail:'Forbidden test command'}})});
 await check.route('**/api/diagnostics/capture',r=>{captures++;const b=r.request().postDataJSON();if(b.expected_mower_id!=='fixture'||b.expected_source!=='cloud')throw new Error('Capture lacks workspace guard');return r.fulfill({json:{status:'partial',captured_at:now,snapshot_recorded:true,messages_fresh:false,private_report_saved:true}})});
 const status={state:'STOPPED',activity:'STOPPED_IN_GARDEN',inactive_reason:'NONE',error_code:25,error_confirmable:false,area_alias:'area-1'};
 const payload={schema_version:1,created_at:now,source:'cloud',mower_alias:'mower-1',model_family:'440 iQ',observations:[{observed_at:'2026-11-03T14:00:00Z',source_timestamp:12345,connected:true,battery_percent:75,status,areas:[]},{observed_at:'2026-11-03T14:10:00Z',source_timestamp:12399,connected:true,battery_percent:74,status:{...status,state:'IN_OPERATION',activity:'MOWING',error_code:0},areas:[]}],events:[],commands:[],messages:[],redaction:{identifiers:'pseudonyms',coordinates:'excluded',free_text:'excluded',credentials:'excluded',timestamps:'preserved'},limits:{observations:500,events:200,commands:100,messages:100,observations_truncated:false,events_truncated:false,commands_truncated:false,messages_truncated:false}};
 const payload_json=JSON.stringify(payload),sha256=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(payload_json)))].map(v=>v.toString(16).padStart(2,'0')).join('');
 const file={name:'diagnostic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({format:'robomower-diagnostic-v1',payload_json,sha256}))};
 await check.goto('http://127.0.0.1:8321/#/history');
 await check.getByRole('button',{name:'Capture current cloud report',exact:true}).click();
 await check.getByRole('status').filter({hasText:'message history could not be refreshed'}).waitFor();
 const link=await check.getByRole('link',{name:'Download redacted diagnostics',exact:true}).getAttribute('href');
 if(!link.includes('expected_mower_id=fixture')||!link.includes('expected_source=cloud'))throw new Error('Export missing selected-workspace guard');
 await check.getByLabel('Open diagnostic file',{exact:true}).setInputFiles(file);
 const viewer=check.getByRole('region',{name:'Diagnostic file replay',exact:true});
 await viewer.waitFor();
 if(await check.locator('[data-replay-state]').innerText()!=='STOPPED')throw new Error('Wrong first replay sample');
 await check.getByRole('button',{name:'Next replay sample',exact:true}).click();
 if(await check.locator('[data-replay-state]').innerText()!=='IN_OPERATION')throw new Error('Replay did not step');
 await check.getByText('10 minute observation gap before this sample.',{exact:false}).waitFor();
 const bad={...file,name:'corrupt.json',buffer:Buffer.from(JSON.stringify({format:'robomower-diagnostic-v1',payload_json:payload_json+' ',sha256}))};
 await check.getByLabel('Open diagnostic file',{exact:true}).setInputFiles(bad);
 await check.getByRole('alert').filter({hasText:'checksum'}).waitFor();
 if(await check.locator('[data-replay-state]').innerText()!=='IN_OPERATION')throw new Error('Invalid file discarded accepted replay');
 await check.setViewportSize({width:390,height:844});const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(errors.length||overflow||captures!==1||commands!==0)throw new Error('Replay sent an action or failed layout');
 await check.getByRole('button',{name:'Clear replay',exact:true}).click();
 if(await check.locator('.diagnostic-replay').count()!==0)throw new Error('Clear replay did not clear file view');
 await check.close();return {scope:'synthetic capture and browser-local file replay',captureOnce:true,partialCaptureExplicit:true,exportTargetBound:true,fileIntegrityChecked:true,stepping:true,observationGapExplicit:true,badImportRetainsReplay:true,clearReplay:true,mowerCommands:commands,phoneOverflow:overflow,pageErrors:errors};
}
