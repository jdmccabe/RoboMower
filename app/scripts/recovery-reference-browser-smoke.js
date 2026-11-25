/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],requests=[],errors=[]
  check.on('pageerror',error=>errors.push(error.message))
  check.on('request',request=>{
    if (new URL(request.url()).pathname.startsWith('/api/') && request.method()!=='GET') writes.push(request.method())
  })
  const snapshot={source:'cloud',mower:{id:'fixture',name:'Fixture mower',model:'Fixture'},connected:true,battery_percent:60,
    observed_at:new Date().toISOString(),status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0,error_confirmable:false},
    capabilities:{},work_areas:[],positions:[],calendar:[],statistics:{},settings:{},planner:{}}
  const workspace={mode:'live',mowers:[snapshot.mower],snapshot,commands:[],recording:{active:false,count:0}}
  const captures=[{started_utc:'2026-10-01T16:01:12.123456+00:00',finished_utc:'2026-10-01T16:01:22.654321+00:00',source_sha256:'a'.repeat(64)},
    {started_utc:'2026-10-01T16:03:05.123456+00:00',finished_utc:'2026-10-01T16:03:15.654321+00:00',source_sha256:'b'.repeat(64)}]
  const rows=[
    {id:'state',group:'Status',label:'Application state',before:'Stopped',after:'In operation',comparison:'changed'},
    {id:'physical',group:'STOP',label:'Physical STOP input',before:'Released',after:'Released',comparison:'same'},
    {id:'software',group:'STOP',label:'Software STOP',before:'Active',after:'Inactive',comparison:'changed'},
    {id:'release',group:'STOP',label:'STOP release blocking',before:'Active',after:'Active',comparison:'same'},
    {id:'wheel',group:'Start gates',label:'Wheel start gate',before:'Closed',after:'Open',comparison:'changed'},
    {id:'blade',group:'Start gates',label:'Blade start gate',before:'Closed',after:'Closed',comparison:'same'},
    {id:'lift',group:'Safety inputs',label:'Lift input',before:null,after:'Inactive',comparison:'unknown'},
  ]
  await check.route('**/api/**',route=>route.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}))
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  await check.route('**/api/fault-catalogue',route=>route.fulfill({json:{scope:'Fixture',messages:[],counts:{},dashboard_manual_states:[]}}))
  await check.route('**/api/recovery-reference?*',route=>{
    const mowerId=new URL(route.request().url()).searchParams.get('expected_mower_id')
    requests.push(mowerId)
    return route.fulfill({json:mowerId==='fixture'?{status:'ready',mower_id:mowerId,main_version:'40.16_Main-App-P21NA_112.3',captures,rows}:
      {status:'needs_import',mower_id:mowerId}})
  })
  try {
    await check.goto(`${baseUrl}/#/recovery`)
    const panel=check.getByRole('region',{name:'Saved STOP and Start comparison',exact:true})
    const table=panel.getByRole('table',{name:'Archived recovery readings',exact:true})
    await table.waitFor()
    for (const [name,values] of [['Physical STOP input',['Released','Released','Same']],['Software STOP',['Active','Inactive','Changed']],
      ['STOP release blocking',['Active','Active','Same']],['Wheel start gate',['Closed','Open','Changed']],
      ['Blade start gate',['Closed','Closed','Same']],['Lift input',['Unknown','Inactive','Unknown']]]) {
      const cells=await table.getByRole('row',{name:new RegExp(name)}).getByRole('cell').allTextContents()
      if (cells.join(',')!==values.join(',')) throw new Error(`Incorrect historical values for ${name}`)
    }
    const times=await table.locator('time').evaluateAll(nodes=>nodes.map(node=>node.dateTime))
    if (times.join(',')!==captures.flatMap(capture=>[capture.started_utc,capture.finished_utc]).join(',')) throw new Error('Capture windows lost their source times')
    await check.getByText('Understand the stop first',{exact:true}).waitFor()
    await check.getByText('Stopped',{exact:true}).first().waitFor()
    await check.setViewportSize({width:390,height:844})
    if (await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone layout overflow')
    workspace.snapshot={...snapshot,mower:{id:'other',name:'Other mower',model:'Fixture'}}
    workspace.mowers.push(workspace.snapshot.mower)
    await table.waitFor({state:'detached',timeout:15000})
    await panel.getByText('Import the witnessed capture pair on this PC to view its comparison.',{exact:true}).waitFor()
    if (requests.join(',')!=='fixture,other'||errors.length||writes.length) throw new Error('Saved reference did not stay scoped to the selected mower and local reads')
    return {timestampsPreserved:true,distinctGateAndLatchReadings:true,unknownPreserved:true,currentStatusSeparate:true,
      mowerSwitchClearedReference:true,apiWrites:writes.length,mobileOverflow:false}
  } finally {await check.close()}
}
