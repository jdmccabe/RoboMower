/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const sha='a'.repeat(64),now=new Date().toISOString(),oldId='11111111-1111-4111-8111-111111111111',expiredId='22222222-2222-4222-8222-222222222222';
 const workspace={mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',observed_at:now,mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 const map={status:'ready',source_sha256:sha,downloaded_at:now,geometry_count:1,point_count:4,bounds:[0,0,10000,10000],counts:{work_area:1},features:[{id:'lawn',label:'Fixture lawn',kind:'work_area',shape:'polygon',points:[[0,0],[10000,0],[10000,10000],[0,10000]]}]};
 const base={source:'cloud',mower_id:'fixture',point:[3000,4000],radius_mm:1000,kind:'note',expires_at:null,updated_at:now,revision:'b'.repeat(64),expired:false};
 let entries=[{...base,id:oldId,text:'Old map root',map_sha256:'b'.repeat(64),current_map:false},{...base,id:expiredId,text:'Old wet patch',map_sha256:sha,current_map:true,expired:true,expires_at:'2020-01-01T00:00:00Z'}],saves=0,removes=0,createdId='';const saveTargets=[];
 const response=()=>({source:'cloud',mower_id:'fixture',map_sha256:sha,entries});
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:workspace}));
 await check.route('**/api/site-map',r=>r.fulfill({json:map}));
 await check.route('**/api/map-locations',r=>r.fulfill({json:{status:'needs_read',markers:[]}}));
 await check.route('**/api/ground-notes',r=>{
  if(r.request().method()==='GET')return r.fulfill({json:response()});
  saves++;const body=r.request().postDataJSON(),entry=body.entry,prior=entries.find(n=>n.id===entry.id);
  saveTargets.push({id:entry.id,text:entry.text});
  if(body.expected_source!=='cloud'||body.expected_mower_id!=='fixture'||body.expected_map_sha256!==sha)throw new Error('Note missing selected map guard');
  if(prior&&body.expected_revision!==prior.revision)return r.fulfill({status:400,json:{detail:'This note changed in another window. Reload before saving.'}});
  if(!prior){createdId=entry.id;if(Math.hypot(entry.point[0]-2000,entry.point[1]-3000)>30||!entry.expires_at)throw new Error('Map click or expiry was not preserved')}
  const note={...base,...entry,map_sha256:sha,current_map:true,expired:false,revision:String(saves).padStart(64,'0')};entries=[note,...entries.filter(n=>n.id!==note.id)];return r.fulfill({json:response()});
 });
 await check.route('**/api/ground-notes/*/remove',r=>{removes++;const body=r.request().postDataJSON();if(body.expected_source!=='cloud'||body.expected_mower_id!=='fixture')throw new Error('Remove missing workspace guard');const id=r.request().url().split('/').at(-2),prior=entries.find(n=>n.id===id);if(body.expected_revision!==prior.revision)throw new Error('Remove missing revision guard');entries=entries.filter(n=>n.id!==id);return r.fulfill({json:response()})});
 await check.goto('http://127.0.0.1:8321/#/lawn');
 const canvas=check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true});await canvas.waitFor();
 await check.getByText('Old map root',{exact:true}).waitFor();
 if(await check.locator('[data-marker-source="ground_note"]').count()!==0)throw new Error('Expired/previous-map note was drawn');
 async function pick(point){const p=await canvas.evaluate((svg,point)=>{const p=new DOMPoint(...point).matrixTransform(svg.getScreenCTM());return {x:p.x,y:p.y}},point);await check.mouse.click(p.x,p.y)}
 await check.getByRole('button',{name:'Add ground note',exact:true}).click();await pick([2000,3000]);
 await check.getByRole('textbox',{name:'Ground note text',exact:true}).fill('Stays wet after rain');
 await check.getByRole('combobox',{name:'Ground note type',exact:true}).selectOption('wet');
 await check.getByRole('spinbutton',{name:'Ground note radius',exact:true}).fill('2');
 await check.getByLabel('Ground note expiry',{exact:true}).fill('2030-11-03T15:00');
 await check.getByRole('button',{name:'Save ground note',exact:true}).click();
 await check.getByRole('status').filter({hasText:'Ground note saved'}).waitFor();
 if(await check.locator('[data-marker-source="ground_note"]').count()!==1)throw new Error('Saved note marker missing');
 await check.reload();await check.getByText('Stays wet after rain',{exact:true}).waitFor();
 if(await check.locator('[data-marker-source="ground_note"]').count()!==1)throw new Error('Note did not persist');
 await check.getByLabel('Show expired notes on this map',{exact:true}).check();
 if(await check.locator('[data-marker-source="ground_note"]').count()!==2)throw new Error('Expired visibility toggle failed');
 await check.getByRole('button',{name:'Place on current map',exact:true}).click();await pick([3000,4000]);
 await check.getByRole('button',{name:'Save ground note',exact:true}).click();await check.getByRole('status').filter({hasText:'Ground note saved'}).waitFor();
 if(entries.find(n=>n.id===oldId).map_sha256!==sha)throw new Error('Explicit reposition did not update map binding. Save targets: '+JSON.stringify(saveTargets));
 await check.getByRole('button',{name:'Remove note: Stays wet after rain',exact:true}).click();
 await check.getByRole('button',{name:'Confirm remove note',exact:true}).click();await check.getByRole('status').filter({hasText:'Ground note removed'}).waitFor();
 if(entries.some(n=>n.id===createdId)||entries.length!==2||removes!==1)throw new Error('Removal changed another note');
 await check.locator(`[data-ground-note="${oldId}"]`).getByRole('button',{name:'Edit note',exact:true}).click();
 entries=entries.map(n=>n.id===oldId?{...n,revision:'f'.repeat(64)}:n);
 await check.getByRole('textbox',{name:'Ground note text',exact:true}).fill('Stale edit');
 await check.getByRole('button',{name:'Save ground note',exact:true}).click();
 await check.getByRole('alert').filter({hasText:'changed in another window'}).waitFor();
 if(saves!==3||entries.find(n=>n.id===oldId).text!=='Old map root')throw new Error('Stale draft overwrote a note or retried');
 await check.waitForResponse(r=>r.url().endsWith('/api/ground-notes')&&r.request().method()==='GET',{timeout:12000});
 if(!await check.getByRole('alert').filter({hasText:'changed in another window'}).isVisible())throw new Error('Cache polling hid the failed-save feedback');
 await check.setViewportSize({width:390,height:844});const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(overflow||errors.length)throw new Error('Ground-note phone layout failed');
 await check.close();return {scope:'synthetic browser; no mower commands',mapPointCapture:true,persistedMarker:true,expiryVisibility:true,explicitReposition:true,overlappingMarkerPlacement:true,revisionConflict:true,failedSaveFeedbackRetained:true,confirmedSingleRemoval:true,phoneOverflow:overflow,pageErrors:errors};
}
