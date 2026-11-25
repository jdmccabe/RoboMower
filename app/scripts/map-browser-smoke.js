// Isolated synthetic API fixture; never uses or changes the owner's cloud session.
/* eslint-disable no-unused-expressions -- Playwright evaluates this function value. */
async (page) => {
  const check = await page.context().newPage();
  const errors = [];
  check.on('pageerror', error => errors.push(error.message));
  const f = (id,label,kind,shape,points) => ({id,label,kind,shape,points});
  const features = [
    f('a','Alpha','work_area','polygon',[[0,0],[10,0],[10,10],[0,10]]),
    f('b','Beta','work_area','polygon',[[15,0],[25,0],[25,10],[15,10]]),
    f('c','Gamma','work_area','polygon',[[0,15],[10,15],[10,25],[0,25]]),
    f('tree','Tree','stay_out','polygon',[[3,3],[4,3],[4,4]]),
    f('p1','Path one','transport_path','polyline',[[10,5],[15,5]]),
    f('p2','Path two','transport_path','polyline',[[5,10],[5,15]]),
    f('dock','Dock connection','connection','polyline',[[-5,5],[0,5]]),
    f('other','Other boundary','other_boundary','polygon',[[20,20],[22,20],[22,22]]),
  ];
  const map = {status:'ready',features,bounds:[-5,0,25,25],counts:{work_area:3,stay_out:1,transport_path:2,connection:1,other_boundary:1},downloaded_at:new Date().toISOString(),source_sha256:'synthetic-map-fixture',geometry_count:8,point_count:23};
  const workspace = {mode:'live',mowers:[],recording:{active:false,count:0,interval_seconds:60},env_credentials_available:false,read_only:true,
    snapshot:{source:'cloud',observed_at:new Date().toISOString(),mower:{id:'fixture-mower',name:'Map fixture',model:'Fixture'},status:{},positions:[],calendar:[],statistics:{},settings:{},capabilities:{},planner:{},work_areas:[{workAreaId:1,name:'Alpha',progress:25},{workAreaId:2,name:'Beta'},{workAreaId:3,name:'Gamma'}]}};
  let downloads=0, fail=false;
  await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unconfigured synthetic endpoint'}}));
  await check.route('**/api/workspace', route => route.fulfill({json:workspace}));
  await check.route('**/api/ground-notes',route=>route.fulfill({json:{source:'cloud',mower_id:workspace.snapshot.mower.id,map_sha256:map.source_sha256,entries:[]}}));
  await check.route('**/api/map-locations', route => route.fulfill({json:{status:'needs_read',mower_id:'fixture-mower',map_sha256:map.source_sha256,configured:false,markers:[]}}));
  await check.route('**/api/site-map', route => route.fulfill({json:{status:'not_downloaded'}}));
  await check.route('**/api/site-map/download', route => {
    downloads++;
    return route.fulfill(fail ? {status:502,json:{detail:'Synthetic download failure.'}} : {json:map});
  });
  try {
    await check.setViewportSize({width:1440,height:1000});
    await check.goto('http://127.0.0.1:8321/#/lawn');
    const canvas=check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true});
    await canvas.waitFor();
    const count=await check.locator('[data-map-id]').count();
    if(count!==8 || downloads!==1)throw new Error(`Expected all eight objects and one automatic download; got ${count}/${downloads}`);
    const initial=await canvas.getAttribute('viewBox');
    await check.getByRole('button',{name:'Zoom in',exact:true}).click();
    const zoomed=await canvas.getAttribute('viewBox');
    if(zoomed===initial)throw new Error('Zoom did not change the camera');
    await check.getByRole('button',{name:'Fit all map objects',exact:true}).click();
    if(await canvas.getAttribute('viewBox')!==initial)throw new Error('Fit all did not restore the full export bounds');
    const paths=check.getByRole('checkbox',{name:/^Transport paths/});
    await paths.uncheck();
    if(await check.locator('[data-map-kind="transport_path"]').count()!==0)throw new Error('Layer filter failed');
    await paths.check();
    await check.locator('[data-map-id="p1"]').focus();
    await check.locator('[data-map-id="p1"]').press('Enter');
    await check.locator('.map-inspector').getByRole('heading',{name:'Path one',exact:true}).waitFor();
    await check.getByRole('button',{name:'Close map selection',exact:true}).click();
    await check.getByRole('button',{name:'Alpha',exact:true}).last().click();
    await check.locator('.map-inspector').getByRole('heading',{name:'Alpha',exact:true}).waitFor();
    await check.getByRole('button',{name:'Close map selection',exact:true}).click();
    await check.getByRole('button',{name:'Fit all map objects',exact:true}).click();
    const box=await canvas.boundingBox();
    await check.mouse.move(box.x+box.width*.8,box.y+box.height*.8);
    await check.mouse.down();
    await check.mouse.move(box.x+box.width*.8+50,box.y+box.height*.8+35,{steps:5});
    await check.mouse.up();
    if(await canvas.getAttribute('viewBox')===initial)throw new Error('Pan did not change the camera');
    await check.getByRole('button',{name:'Fit all map objects',exact:true}).click();
    fail=true;
    await check.getByRole('button',{name:'Refresh map',exact:true}).click();
    await check.getByRole('alert').filter({hasText:'previously downloaded map remains visible'}).waitFor();
    if(await check.locator('[data-map-id]').count()!==8)throw new Error('Failed refresh discarded the accepted map');
    await check.setViewportSize({width:390,height:844});
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone map layout overflows');
    if(errors.length)throw new Error(errors.join('; '));
    return {scope:'synthetic browser fixture',renderedObjects:count,automaticDownloads:1,zoom:true,fit:true,pan:true,layerFilters:true,keyboardSelection:true,areaSelection:true,failedRefreshKeepsMap:true,mobileOverflow:false,pageErrors:errors};
  } finally {await check.close();}
}
