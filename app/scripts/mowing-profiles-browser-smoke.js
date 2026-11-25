/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],unexpectedWrites=[]
  const mower={id:'fixture',name:'Fixture mower',model:'Automower 440 iQ'}
  const home={profile_id:'101',name:'Home',active:true},orchard={profile_id:'9223372036854775807',name:'Orchard',active:false}
  const stamp=new Date().toISOString(),revision='a'.repeat(64)
  const snapshot={source:'cloud',mower,observed_at:stamp,source_timestamp:Date.now(),connected:true,battery_percent:80,
    status:{state:'PAUSED',activity:'NOT_APPLICABLE',error_code:0},capabilities:{},work_areas:[],
    calendar:{tasks:[]},positions:[],settings:{},statistics:{},planner:{}}
  const workspace={mode:'live',read_only:false,recording:{active:false,count:0},commands:[],mowers:[mower],snapshot}
  let profiles=[home,orchard],revisionOfInstallation=null,profileReads=0,verifyReads=0,mapReads=0,mapDownloads=0

  await check.route('**/api/**',route=>{
    if(route.request().method()!=='GET')unexpectedWrites.push(route.request().url())
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  const list=route=>{
    profileReads++
    return route.fulfill({json:{status:'ready',mower_id:mower.id,observed_at:stamp,fingerprint:'b'.repeat(64),
      installation_revision:revisionOfInstallation,data:{review:{profiles,
        current_profile_id:profiles.find(profile=>profile.active)?.profile_id??null,revision}}}})
  }
  await check.route('**/api/details/profiles',list)
  await check.route('**/api/details/profiles/download',list)
  await check.route('**/api/commands',route=>{
    const request=route.request().postDataJSON()
    writes.push(request)
    revisionOfInstallation='c'.repeat(64)
    workspace.installation_revision=revisionOfInstallation
    workspace.commands=[{id:request.request_id,kind:request.kind,params:request.params,created_at:stamp,status:'accepted',
      message:'Accepted by Husqvarna. Waiting for the reported result.',profile_verification:{profile_id:home.profile_id,
        name:home.name,matches:false,observed_at:stamp}}]
    return route.fulfill({json:workspace})
  })
  await check.route('**/api/commands/*/verify',route=>{
    if(!route.request().url().endsWith(`${workspace.commands[0]?.id}/verify`))throw new Error('Wrong command checked')
    verifyReads++
    profiles=[{...home,active:false},{...orchard,active:true}]
    revisionOfInstallation='d'.repeat(64)
    workspace.installation_revision=revisionOfInstallation
    workspace.commands[0].profile_verification={profile_id:orchard.profile_id,name:orchard.name,matches:true,observed_at:stamp}
    return route.fulfill({json:workspace})
  })
  await check.route('**/api/site-map',route=>{mapReads++;return route.fulfill({json:{status:'profile_refresh_required'}})})
  await check.route('**/api/site-map/download',route=>{mapDownloads++;return route.fulfill({status:404,json:{detail:'Unexpected map download'}})})

  const panel=check.getByRole('region',{name:'Mowing profiles',exact:true})
  const select=panel.getByRole('combobox',{name:'Profile to activate',exact:true})
  const review=panel.getByRole('button',{name:'Review profile change',exact:true})
  const activate=panel.getByRole('button',{name:'Activate profile',exact:true})
  async function openProfiles(){
    await check.goto(`${baseUrl}/#/mower`,{waitUntil:'domcontentloaded'})
    await check.getByRole('heading',{name:'Advertised capabilities',exact:true}).waitFor()
    await panel.waitFor().catch(()=>{throw new Error('The mower screen has no profile controls')})
    await panel.getByText('Mowing profiles',{exact:true}).click()
    await panel.getByRole('list',{name:'Reported profiles',exact:true}).waitFor()
  }
  try {
    await openProfiles()
    await panel.getByText('Current profile',{exact:true}).waitFor()
    if(profileReads!==1||writes.length||await activate.count())throw new Error('Opening profiles submitted a request')
    await select.selectOption(orchard.profile_id)
    await review.click()
    await panel.getByText(/Switch from Home to Orchard/).waitFor()
    await panel.getByText(/load.*work areas, map and settings/).waitFor()
    if(writes.length)throw new Error('Review submitted a profile change')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Profile review overflows at phone width')
    await Promise.all([check.waitForResponse('**/api/commands'),activate.click()])
    await panel.getByText(/still reports Home as current/).waitFor()
    const request=writes[0]
    if(writes.length!==1||request.kind!=='ActivateProfile'||request.expected_mower_id!==mower.id||
       request.params.profile_id!==orchard.profile_id||request.params.expected_profile_revision!==revision||await activate.count()){
      throw new Error('Activation lost the reviewed profile or could repeat without review')
    }
    await panel.getByRole('button',{name:'Check profile status',exact:true}).click()
    await panel.getByText(/now reports Orchard as current/).waitFor()
    if(verifyReads!==1||writes.length!==1)throw new Error('Checking status resubmitted the activation')

    await check.goto(`${baseUrl}/#/lawn`,{waitUntil:'domcontentloaded'})
    await check.getByText(/Download the map for the current profile/).waitFor()
    if(!mapReads||mapDownloads)throw new Error('An old profile map was reused or automatically replaced')
    profiles=[{...orchard,active:true}]
    await openProfiles()
    await panel.getByText('Only one profile was reported.',{exact:true}).waitFor()
    if(await select.count()||writes.length!==1||unexpectedWrites.length)throw new Error('A one-profile mower offered activation')
    return {scope:'isolated browser fixtures',profileInspection:true,reviewReadOnly:true,exactInt64Id:true,scopedActivation:true,
      acceptanceSeparateFromReportedCurrent:true,verificationReadOnly:true,mapRequiresRefresh:true,singleProfileSwitchUnavailable:true,
      mobileOverflow:false,simulatedActivations:1}
  }finally{await check.close()}
}
