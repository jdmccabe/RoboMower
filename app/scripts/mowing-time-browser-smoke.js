/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),sent=[],localReads=[]
 const weekdays=['monday','tuesday','wednesday','thursday','friday','saturday','sunday']
 const window=(start,duration,workAreaId)=>({start,duration,workAreaId,...Object.fromEntries(weekdays.map(day=>[day,day==='monday']))})
 const first=window(480,30,7),second=window(510,30,8)
 const areas=[{workAreaId:7,name:'Fixture lawn',type:'SYSTEMATIC',progress:30},{workAreaId:8,name:'Other fixture lawn',type:'SYSTEMATIC',progress:25}]
 const mower={id:'fixture',name:'Fixture mower',model:'Automower 440 iQ'}
 const now=Date.now(),hash='a'.repeat(64)
 const snapshot={source:'cloud',mower,observed_at:new Date(now).toISOString(),source_timestamp:now-1000,connected:true,battery_percent:80,
   status:{state:'PAUSED',activity:'NOT_APPLICABLE',error_code:0,work_area_id:7},capabilities:{workAreas:true},work_areas:areas,
   calendar:{tasks:[first,second]},positions:[],settings:{},statistics:{},planner:{}}
 const w={mode:'live',read_only:false,recording:{active:false,count:6},commands:[],mowers:[mower],snapshot}
 const observations=Array.from({length:6},(_,i)=>{
   const observed=now-1000-i*120000
   return {...snapshot,source_timestamp:observed,observed_at:new Date(observed+1000).toISOString(),
     status:{...snapshot.status,state:'IN_OPERATION',activity:'MOWING'},work_areas:[{...areas[0],progress:30-i*2},areas[1]]}
 })
 const feature=(label,kind,points)=>({id:label,label,kind,shape:'polygon',points})
 const features=[
   feature('Fixture lawn','work_area',[[0,0],[40000,0],[40000,25000],[0,25000]]),
   feature('Exclusion','stay_out',[[5000,5000],[15000,5000],[15000,15000],[5000,15000]]),
   feature('Other fixture lawn','work_area',[[50000,0],[90000,0],[90000,25000],[50000,25000]]),
 ]
 let matchingMap=true
 await check.route('**/api/**',r=>{
   if(r.request().method()!=='GET')sent.push({unexpected:r.request().url()})
   return r.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
 })
 await check.route('**/api/workspace',r=>r.fulfill({json:w}))
 await check.route('**/api/maintenance',r=>r.fulfill({json:{source:'cloud',mower_id:mower.id,entries:[]}}))
 await check.route('**/api/history',r=>{localReads.push('history');return r.fulfill({json:{observations}})})
 await check.route('**/api/site-map',r=>{localReads.push('site-map');return r.fulfill({json:{status:'ready',mower_id:mower.id,source_sha256:hash,features}})})
 await check.route('**/api/map-locations',r=>{
   localReads.push('map-locations')
   return r.fulfill({json:{status:'ready',mower_id:mower.id,map_sha256:matchingMap?hash:'b'.repeat(64),
     calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}}})
 })
 await check.route('**/api/details/calendar?area_id=*',r=>{
   const id=Number(new URL(r.request().url()).searchParams.get('area_id'))
   return r.fulfill({json:{status:'ready',mower_id:mower.id,observed_at:snapshot.observed_at,fingerprint:hash,
     data:{tasks:[id===7?first:second],area_id:id,clock:'mower_local'}}})
 })
 await check.route('**/api/commands',r=>{sent.push(r.request().postDataJSON());return r.fulfill({json:w})})
 const readText=(text)=>check.getByText(text).first().waitFor({state:'visible'})
 const preview=check.locator('summary').filter({hasText:/^Recommended mowing time$/})
 const add=check.getByRole('button',{name:'Add suggested windows to draft',exact:true})
 const save=check.getByRole('button',{name:'Save schedule to mower',exact:true})
 try {
   await check.goto('http://127.0.0.1:8321/#/schedule')
   await check.getByRole('form',{name:'Schedule editor',exact:true}).waitFor()
   if(localReads.length||sent.length)throw new Error('Preview read data before opening')
   if(await preview.count()!==1)throw new Error('The schedule editor has no mowing-time preview control')
   await preview.click()
   await readText('Registered map area: 900 m² after exclusions.')
   await readText('140 min per week')
   await readText('About 98 min remain on the reported pass.')
   if(localReads.length!==3)throw new Error('Expected only three saved-data reads')
   for(const day of weekdays.slice(2))await check.getByLabel(`Available ${day}`,{exact:true}).uncheck()
   await check.getByLabel('Available until',{exact:true}).fill('10:00')
   const list=check.getByRole('list',{name:'Suggested schedule windows',exact:true})
   await list.getByText('mon · 09:00–09:55',{exact:true}).waitFor()
   await list.getByText('tue · 08:00–08:55',{exact:true}).waitFor()
   if(await save.isEnabled())throw new Error('Preview made a draft change')
   await add.click()
   await readText('Added 2 windows to the local draft.')
   if(sent.length||!await save.isEnabled()||await add.isEnabled())throw new Error('Draft was sent, unavailable or repeatable')
   if(await check.getByLabel('Window 2 start',{exact:true}).inputValue()!=='09:00'||
      await check.getByLabel('Window 3 duration',{exact:true}).inputValue()!=='55')throw new Error('Staged windows differ from preview')
   await Promise.all([check.waitForResponse('**/api/commands'),save.click()])
   if(sent.length!==1||sent[0].kind!=='SetCalendar'||sent[0].expected_mower_id!==mower.id||sent[0].params.expected_fingerprint!==hash||
      sent[0].params.area_id!==7||sent[0].params.tasks.length!==3||sent[0].params.tasks[1].workAreaId!==7||
      !sent[0].params.tasks[2].tuesday)throw new Error('Explicit Save lost scope, revision or suggested windows')

   matchingMap=false
   await check.getByLabel('Schedule work area',{exact:true}).selectOption('8')
   await check.getByLabel('Window 1 start',{exact:true}).waitFor()
   await preview.click()
   await readText('No uniquely matched registered map area is available.')
   if(await check.getByLabel('Window 2 start',{exact:true}).count())throw new Error('Other area inherited the prior draft')
   await readText('There is insufficient saved progress for a full-pass estimate.')
   await check.getByLabel('Measured full pass (minutes)',{exact:true}).fill('180')
   await readText('180 min per week')
   await readText('About 135 min remain on the reported pass.')
   await check.getByLabel('Available until',{exact:true}).fill('08:00')
   await readText('Select days and distinct start and end times.')
   if(await add.count()||sent.length!==1)throw new Error('Invalid availability staged or sent windows')
   await check.setViewportSize({width:390,height:844})
   if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Mowing-time preview overflows at 390px')
   return {scope:'isolated browser fixtures',registeredAreaM2:900,recordedWeeklyMinutes:140,estimatedRemainingMinutes:98,
     avoidedOtherArea:true,stagedBeforeExplicitSave:true,scopedSave:true,mismatchedRegistrationRejected:true,measurementFallback:true,
     invalidAvailabilityBlocked:true,mobileOverflow:false}
 }finally{await check.close()}
}
