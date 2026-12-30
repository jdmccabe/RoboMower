/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],errors=[]
  check.on('pageerror',e=>errors.push(e.message))
  const now=new Date().toISOString()
  const w={mode:'live',recording:{active:false},commands:[],mowers:[],
    return_notices:['Charger arrival unconfirmed · Mower reports stopped after Park.'],
    snapshot:{source:'cloud',mower:{id:'fixture',name:'Test mower',model:'Fixture'},
      observed_at:now,source_timestamp:Date.now(),connected:true,battery_percent:65,
      status:{state:'STOPPED',activity:'NOT_APPLICABLE',error_code:0},capabilities:{},
      work_areas:[],positions:[],calendar:[],statistics:{},settings:{},planner:{}}}
  const trace={mower_id:'fixture',received_at:now,state:2,error:0,attempts:[
    {kind:'ParkUntilFurtherNotice',submitted_at:now,windows:[
      {first:694,last:698,received_at:now,duration_ms:10122,all_speeds_zero:true}]}]}
  await check.route('**/api/**',route=>{
    const url=new URL(route.request().url())
    if(route.request().method()!=='GET')writes.push(url.pathname)
    if(url.pathname==='/api/workspace')return route.fulfill({json:w})
    if(url.pathname==='/api/stop-history'&&url.searchParams.get('expected_mower_id')==='fixture')
      return route.fulfill({json:trace})
    return route.fulfill({status:404,json:{detail:'Unavailable in test'}})
  })
  try{
    await check.goto(baseUrl+'/#/recovery')
    await check.getByText(/Charger arrival unconfirmed/).waitFor()
    await check.getByText(/10.12 s between samples/).waitFor()
    w.snapshot.source_timestamp-=300000
    await check.setViewportSize({width:375,height:810})
    await check.reload()
    await check.getByText(/Current state unconfirmed/).waitFor()
    await check.getByText(/10.12 s between samples/).waitFor()
    if(await check.getByText(/Charger arrival unconfirmed/).count())throw Error('Stale alert appeared live')
    const overflow=await check.getByLabel('Onboard stop history').evaluate(e=>e.scrollWidth>e.clientWidth+1)
    if(writes.length||errors.length||overflow)throw Error(JSON.stringify({writes,errors,overflow}))
    return {writes,errors,overflow}
  }finally{await check.close()}
}
