/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page)=>{
 const check=await page.context().newPage();let records=[];
 const w={mode:'live',commands:[],mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],calendar:[],work_areas:[],statistics:{},settings:{},planner:{}}};
 const result=()=>({source:'cloud',mower_id:'fixture',entries:records});
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected fixture request'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:w}));
 await check.route('**/api/maintenance',async r=>{if(r.request().method()==='POST'){const input=r.request().postDataJSON();if(input.expected_mower_id!=='fixture'||input.expected_source!=='cloud')throw new Error('Missing maintenance target');records.push(input)}await r.fulfill({json:result()})});
 await check.route('**/api/maintenance/*/remove',async r=>{records=[];await r.fulfill({json:result()})});
 try{
  await check.goto('http://127.0.0.1:8321/#/mower');
  await check.getByLabel('Maintenance category',{exact:true}).selectOption('seal');
  await check.getByLabel('Maintenance notes',{exact:true}).fill('Fixture seal replacement');
  await check.getByRole('button',{name:'Add maintenance record',exact:true}).click();
  await check.getByRole('cell',{name:'Fixture seal replacement',exact:true}).waitFor();
  await check.getByRole('button',{name:/Remove Chassis seal record/}).click();
  await check.getByText('0 records',{exact:true}).waitFor();
  await check.goto('http://127.0.0.1:8321/#/settings');
  await check.getByRole('link',{name:'Download reference backup',exact:true}).waitFor();
  if(await check.getByRole('link',{name:'Export complete history',exact:true}).getAttribute('href')!=='/api/export/all')throw new Error('Complete export is missing');
  await check.setViewportSize({width:390,height:844});
  if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Local data mobile overflow');
  return {scope:'synthetic browser',maintenanceAddRemove:true,targetBound:true,backupVisible:true,completeExportVisible:true,mobileOverflow:false};
 }finally{await check.close()}
}
