/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async(page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],unexpectedWrites=[]
  const mower={id:'fixture',name:'Fixture mower',model:'Automower 440 iQ'}
  const home='101',copy='9223372036854775807',stamp=new Date().toISOString()
  const snapshot={source:'cloud',mower,observed_at:stamp,source_timestamp:Date.now(),connected:true,battery_percent:80,
    status:{state:'PAUSED',activity:'NOT_APPLICABLE',error_code:0},capabilities:{},work_areas:[],
    calendar:{tasks:[]},positions:[],settings:{},statistics:{},planner:{}}
  const workspace={mode:'live',read_only:false,recording:{active:false,count:0},commands:[],mowers:[mower],snapshot}
  let profiles=[{profile_id:home,name:'Home',active:true}],revision=1,checks=0,reads=0
  const fingerprint=()=>String(revision).padStart(64,'0')
  function observation(profileId,name,matches,message){
    checks++
    return {profile_id:profileId,name,matches,message,observed_at:new Date(Date.parse(stamp)+checks*1000).toISOString()}
  }

  await check.route('**/api/**',route=>{
    if(route.request().method()!=='GET')unexpectedWrites.push(route.request().url())
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  await check.route('**/api/workspace',route=>route.fulfill({json:workspace}))
  const read=route=>{
    reads++
    return route.fulfill({json:{status:'ready',mower_id:mower.id,observed_at:stamp,fingerprint:fingerprint(),
      data:{review:{profiles,current_profile_id:home,revision:fingerprint()}}}})
  }
  await check.route('**/api/details/profiles',read)
  await check.route('**/api/details/profiles/download',read)
  await check.route('**/api/commands',route=>{
    const {request_id,expected_mower_id,kind,params}=route.request().postDataJSON()
    if(expected_mower_id!==mower.id||params.expected_profile_revision!==fingerprint())throw new Error('Edit did not use the reviewed list')
    writes.push({kind,params})
    let profile_verification
    if(kind==='CreateProfile'&&params.profile_id===home&&params.name==='Spring yard'){
      profiles=[...profiles,{profile_id:copy,name:params.name,active:false}]
      revision++
      profile_verification=observation(copy,params.name,true,'The profile list shows a new inactive copy named Spring yard.')
    }else if(kind==='RenameProfile'&&params.profile_id===home&&params.name==='North yard'){
      profiles=profiles.map(row=>row.active?{...row,name:params.name}:row)
      revision++
      profile_verification=observation(home,params.name,true,'The profile list shows the new name North yard.')
    }else if(kind==='DeleteProfile'&&params.profile_id===copy){
      profile_verification=observation(copy,'Spring yard',false,'The profile list still includes Spring yard.')
    }else{
      throw new Error('Unexpected profile edit or wrong target')
    }
    workspace.commands=[{id:request_id,kind,params,created_at:stamp,status:'accepted',
      message:'Accepted by Husqvarna. Waiting for the reported result.',profile_verification},...workspace.commands]
    return route.fulfill({json:workspace})
  })
  let verifyReads=0
  await check.route('**/api/commands/*/verify',route=>{
    if(!route.request().url().endsWith(`${workspace.commands[0]?.id}/verify`))throw new Error('Wrong edit checked')
    verifyReads++
    profiles=profiles.filter(profile=>profile.profile_id!==copy)
    revision++
    workspace.commands[0].profile_verification=observation(copy,'Spring yard',true,'The profile list no longer includes Spring yard.')
    return route.fulfill({json:workspace})
  })

  const panel=check.getByRole('region',{name:'Mowing profiles',exact:true})
  const list=panel.getByRole('list',{name:'Reported profiles',exact:true})
  const button=name=>panel.getByRole('button',{name,exact:true})
  const review=button('Review profile edit')
  try {
    await check.goto(`${baseUrl}/#/mower`,{waitUntil:'domcontentloaded'})
    await panel.getByText('Mowing profiles',{exact:true}).click()
    await list.getByText('Home',{exact:false}).waitFor()
    const create=button('Copy current profile')
    if(await create.count()!==1)throw new Error('The profile panel has no management controls')
    if(await button('Delete an inactive profile').count())throw new Error('The only profile could be deleted')
    await create.click()
    const name=panel.getByLabel('New profile name',{exact:true})
    if(await review.isEnabled())throw new Error('A blank profile name could be reviewed')
    await name.fill('Spring yard')
    await review.click()
    await panel.getByText(/Create Spring yard from Home/).waitFor()
    await panel.getByText(/copy the current profile’s settings/i).waitFor()
    if(writes.length)throw new Error('Copy review performed a write')
    await button('Cancel edit').click()
    if(await button('Create profile').count()||writes.length)throw new Error('Cancel still offered a reviewed write')
    await create.click()
    await name.fill('Spring yard')
    await review.click()
    await button('Create profile').click()
    await panel.getByText(/shows a new inactive copy named Spring yard/).waitFor()
    await list.getByText('Spring yard',{exact:true}).waitFor()

    await button('Rename current profile').click()
    await name.fill('North yard')
    await review.click()
    await panel.getByText(/Rename Home to North yard/).waitFor()
    if(writes.length!==1)throw new Error('Rename review submitted the edit')
    await button('Rename profile').click()
    await panel.getByText(/shows the new name North yard/).waitFor()
    await list.getByText(/North yard.*Current profile/).waitFor()

    await button('Delete an inactive profile').click()
    const target=panel.getByRole('combobox',{name:'Profile to delete',exact:true})
    if(await target.locator(`option[value="${home}"]`).count())throw new Error('Delete offered the current profile')
    await target.selectOption(copy)
    await review.click()
    await panel.getByText('Delete Spring yard',{exact:true}).waitFor()
    await panel.getByText(/removes the saved profile and its installation settings/).waitFor()
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Profile edit overflows at phone width')
    if(writes.length!==2)throw new Error('Deletion review performed a write')
    await button('Delete profile').click()
    await panel.getByText(/still includes Spring yard/).waitFor()
    await list.getByText('Spring yard',{exact:true}).waitFor()
    await button('Check profile status').click()
    await panel.getByText(/no longer includes Spring yard/).waitFor()
    await list.getByText('Spring yard',{exact:true}).waitFor({state:'hidden'})
    if(writes.length!==3||verifyReads!==1||reads<4||unexpectedWrites.length)throw new Error('Profile effects were not checked without resubmission')
    return {scope:'isolated browser fixtures',singleProfileCopy:true,copyReviewReadOnly:true,cancelReadOnly:true,
      renameCurrent:true,inactiveDeleteOnly:true,deletePendingThenObserved:true,cacheRefreshesWithoutRepeatWrite:true,
      mobileOverflow:false,simulatedProfileEdits:writes.length}
  }finally{await check.close()}
}
