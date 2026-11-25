/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const workspace={mode:'live',mowers:[],recording:{active:false,count:3},snapshot:{source:'cloud',observed_at:new Date().toISOString(),mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 let usage={source:'cloud',mower_id:'fixture',observations:{records:3,payload_bytes:3000,oldest:'2026-10-01T00:00:00Z',newest:'2026-11-01T00:00:00Z'},events:{records:2,payload_bytes:1000},kept:['Command submission ledger','Saved maps and private reports']},stale=true,applies=0,previews=0,commands=0;
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:workspace}));
 await check.route('**/api/privacy',r=>r.fulfill({json:usage}));
 await check.route('**/api/privacy/preview',r=>{previews++;const body=r.request().postDataJSON();if(body.expected_mower_id!=='fixture'||body.expected_source!=='cloud')throw new Error('Privacy preview missing workspace guard');return r.fulfill({json:{source:'cloud',mower_id:'fixture',operation:body.operation,cutoff:'2026-11-03T16:00:00Z',affected_records:2,matching_records:2,payload_bytes:2000,truncated:false,preview_hash:(stale?'a':'b').repeat(64),kept:usage.kept}})});
 await check.route('**/api/privacy/apply',r=>{applies++;const body=r.request().postDataJSON();if(body.expected_mower_id!=='fixture'||body.expected_source!=='cloud'||body.confirmation!=='apply-previewed-history-change'||body.cutoff!=='2026-11-03T16:00:00Z')throw new Error('Privacy apply missing confirmation/target guard');if(stale)return r.fulfill({status:400,json:{detail:'The selected history changed. Preview it again before applying.'}});if(body.preview_hash!=='b'.repeat(64))throw new Error('Stale preview applied');usage={...usage,observations:{...usage.observations,payload_bytes:1000}};return r.fulfill({json:{source:'cloud',mower_id:'fixture',changed_records:2,usage}})});
 await check.route('**/api/commands**',r=>{commands++;return r.fulfill({status:500,json:{detail:'Forbidden'}})});
 await check.goto('http://127.0.0.1:8321/#/settings');
 await check.getByRole('combobox',{name:'History record age',exact:true}).selectOption('0');
 await check.getByRole('button',{name:'Preview history change',exact:true}).click();
 await check.getByRole('region',{name:'History change preview',exact:true}).waitFor();
 if(!await check.getByRole('button',{name:'Apply previewed history change',exact:true}).isDisabled())throw new Error('Apply enabled without confirmation');
 await check.getByLabel('Confirm previewed history change',{exact:true}).check();
 await check.getByRole('button',{name:'Apply previewed history change',exact:true}).click();
 await check.getByRole('alert').filter({hasText:'selected history changed'}).waitFor();
 if(await check.getByRole('button',{name:'Apply previewed history change',exact:true}).count())throw new Error('Failed apply left a reusable confirmed preview');
 if(applies!==1)throw new Error('Failed cleanup automatically retried');
 stale=false;await check.getByRole('button',{name:'Preview history change',exact:true}).click();
 await check.getByLabel('Confirm previewed history change',{exact:true}).check();
 await check.getByRole('button',{name:'Apply previewed history change',exact:true}).click();
 await check.getByRole('status').filter({hasText:'2 history records changed.'}).waitFor();
 if(applies!==2||previews!==2||usage.observations.records!==3||commands)throw new Error('Cleanup outcome or request counts differ');
 await check.setViewportSize({width:390,height:844});const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(overflow||errors.length)throw new Error('Privacy phone layout failed');
 await check.close();return {scope:'synthetic history only; no owner deletion',previewBeforeApply:true,explicitConfirmation:true,targetAndFingerprintBound:true,failedApplyNeedsNewPreview:true,noAutomaticRetry:true,positionRedactionKeepsObservations:true,mowerCommands:commands,phoneOverflow:overflow,pageErrors:errors};
}
