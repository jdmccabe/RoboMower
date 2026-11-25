/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const old='a'.repeat(64),current='b'.repeat(64),now=new Date().toISOString();
 const feature=(id,shape,kind,points)=>({id,label:id,shape,kind,points});
 const lawn=feature('lawn','polygon','work_area',[[0,0],[10000,0],[10000,10000],[0,10000]]),oldRoute=feature('route','polyline','transport_path',[[0,0],[1000,1000]]),newRoute={...oldRoute,points:[[0,0],[2000,2000]]},removed=feature('removed','polygon','stay_out',[[1000,1000],[1500,1000],[1000,1500]]),added={...removed,id:'added',points:[[3000,3000],[3500,3000],[3000,3500]]};
 const map={status:'ready',source_sha256:current,downloaded_at:now,geometry_count:3,point_count:9,bounds:[0,0,10000,10000],counts:{work_area:1,transport_path:1,stay_out:1},features:[lawn,newRoute,added]};
 const workspace={mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',observed_at:now,mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}};
 const listing={status:'ready',mower_id:'fixture',versions:[current,old].map(source_sha256=>({source_sha256,downloaded_at:now,first_downloaded_at:now,downloads:1,geometry_count:3,point_count:9}))};
 const comparison={mower_id:'fixture',before_sha256:old,after_sha256:current,bounds:[0,0,10000,10000],counts:{added:1,removed:1,changed:1,unchanged:1},direct_route_changes:1,frame_alignment:'not_verified',note:'No origin migration or route validity is inferred.',changes:[{change:'unchanged',before:lawn,after:lawn},{change:'changed',before:oldRoute,after:newRoute,geometry_changed:true},{change:'removed',before:removed,after:null},{change:'added',before:null,after:added}]};
 let calls=0,fail=false,listReads=0;
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:workspace}));
 await check.route('**/api/ground-notes',r=>r.fulfill({json:{source:'cloud',mower_id:workspace.snapshot.mower.id,map_sha256:map.source_sha256,entries:[]}}));
 await check.route('**/api/site-map',r=>r.fulfill({json:map}));
 await check.route('**/api/map-locations',r=>r.fulfill({json:{status:'needs_read',markers:[]}}));
 await check.route('**/api/site-map/revisions',r=>{listReads++;return r.fulfill({json:listing})});
 await check.route('**/api/site-map/compare',r=>{calls++;const body=r.request().postDataJSON();if(body.expected_mower_id!=='fixture'||body.before_sha256!==old||body.after_sha256!==current)throw new Error('Comparison target mismatch');return fail?r.fulfill({status:502,json:{detail:'Synthetic comparison failed; previous comparison retained.'}}):r.fulfill({json:comparison})});
 await check.goto('http://127.0.0.1:8321/#/lawn');await check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true}).waitFor();
 if(listReads!==0)throw new Error('Closed revision panel performed work');
 await check.getByText('Saved map versions & comparison',{exact:true}).click();
 await check.getByRole('combobox',{name:'Map version before',exact:true}).waitFor();
 await check.getByRole('button',{name:'Compare saved maps',exact:true}).click();
 const svg=check.getByRole('img',{name:'Map revision comparison',exact:true});await svg.waitFor();
 if(await svg.locator('[data-revision-change]').count()!==5)throw new Error('Missing comparison objects');
 await check.getByText('1 directly changed route objects',{exact:true}).waitFor();
 await check.getByText('Coordinate-frame alignment between exports is unverified.',{exact:false}).waitFor();
 await check.getByLabel('Show unchanged objects',{exact:true}).uncheck();
 if(await svg.locator('[data-revision-change]').count()!==4)throw new Error('Unchanged filter removed changed geometry');
 fail=true;await check.getByRole('button',{name:'Compare saved maps',exact:true}).click();
 await check.getByRole('alert').filter({hasText:'Synthetic comparison failed'}).waitFor();
 if(await svg.count()!==1||await check.locator('[data-map-id]').count()!==3||calls!==2)throw new Error('Failure lost accepted comparison or changed main map');
 await check.setViewportSize({width:390,height:844});const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(overflow||errors.length)throw new Error('Revision responsive verification failed');
 await check.close();return {scope:'synthetic saved maps; no cloud download or mower command',lazyLoad:true,changesVisible:true,unchangedFilter:true,unverifiedFrameExplicit:true,targetBound:true,failedCompareRetainsPrevious:true,mainMapUnchanged:true,phoneOverflow:overflow,pageErrors:errors};
}
