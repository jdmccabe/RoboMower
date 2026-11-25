/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],errors=[]
  check.on('pageerror',error=>errors.push(error.message))
  const now=Date.now(),mower={id:'resume-fixture',name:'Resume fixture',model:'440 iQ'}
  const area={id:'edited',kind:'work_area',shape:'polygon',label:'Edited lawn',
    points:[[-5000,-2000],[7000,-2000],[7000,4500],[-5000,4500]]}
  const map={status:'ready',source_sha256:'e'.repeat(64),downloaded_at:new Date(now).toISOString(),
    geometry_count:1,point_count:4,bounds:[-5000,-2000,7000,4500],counts:{work_area:1},features:[area]}
  const registeredAt=new Date(now).toISOString()
  let coverageAt=new Date(now-1000).toISOString(),coverageReads=0
  const old=now-3*86_400_000
  const coverage={status:'ready',mower_id:mower.id,map_sha256:map.source_sha256,cell_size_mm:250,subcell_size_mm:50,
    calibration:{revision:'b'.repeat(64),width_mm:240,margin_mm:20},candidates:[],cells:[
      {x_mm:4500,y_mm:3750,subcells:[[15,old],[16,now-3_600_000]]},
      {x_mm:2000,y_mm:3750,subcells:[[15,old]]},
      {x_mm:7250,y_mm:3750,subcells:[[15,old]]},
      {x_mm:3000,y_mm:3000,subcells:[[20,old],[21,old]]},
      {x_mm:-4000,y_mm:-500,subcells:[[0,old]]},
    ]}
  const snapshot={source:'cloud',mower,status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}
  await check.route('**/api/**',route=>{
    const request=route.request(),url=new URL(request.url())
    if(request.method()!=='GET') writes.push(url.pathname)
    if(url.pathname==='/api/workspace') return route.fulfill({json:{mode:'live',snapshot,mowers:[mower],commands:[],recording:{active:false,count:0}}})
    if(url.pathname==='/api/site-map') return route.fulfill({json:map})
    if(url.pathname==='/api/map-locations') return route.fulfill({json:{status:'ready',mower_id:mower.id,
      map_sha256:map.source_sha256,captured_at:registeredAt,markers:[],calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}}})
    if(url.pathname==='/api/ground-notes') return route.fulfill({json:{source:'cloud',mower_id:mower.id,map_sha256:map.source_sha256,entries:[]}})
    if(url.pathname==='/api/coverage') {
      if(url.searchParams.get('expected_mower_id')!==mower.id||url.searchParams.get('expected_map_sha256')!==map.source_sha256) {
        throw new Error('Coverage read used the wrong mower or map')
      }
      coverageReads++
      return route.fulfill({json:{...coverage,registration_read_at:coverageAt}})
    }
    return route.fulfill({status:404,json:{detail:'Unused fixture endpoint'}})
  })
  try {
    await check.goto(`${baseUrl}/#/coverage`)
    const priority=check.getByRole('region',{name:'Resume priority preview',exact:true})
    const comparison=check.getByRole('region',{name:'Resume pattern comparison',exact:true})
    const compare=comparison.getByRole('button',{name:'Preview resume patterns',exact:true})
    const build=priority.getByRole('button',{name:'Preview resume priorities',exact:true})
    const table=comparison.getByRole('table',{name:'Modeled resume pattern comparison',exact:true})
    const contour=check.getByLabel('Modeled early contour cut swath',{exact:true})
    const stripe=check.getByLabel('Modeled early stripe cut swath',{exact:true})
    const limit=comparison.getByLabel(/Compare first run over \(m\)|Travel limit per start \(m\)/)
    await priority.getByLabel('Work area for resume preview',{exact:true}).selectOption(area.id)
    await build.click()
    await comparison.getByText('Refresh the last-cut map for the current registration.',{exact:true}).waitFor()
    if(await compare.count()) throw new Error('A stale coverage registration offered a comparison')
    const startingReads=coverageReads
    coverageAt=registeredAt
    const refresh=check.getByRole('button',{name:'Refresh last-cut map',exact:true})
    await refresh.click()
    await comparison.waitFor({state:'detached'})
    await build.click()
    await comparison.getByLabel('First loop inset (m)',{exact:true}).fill('0.60')
    await comparison.getByLabel('Loop spacing (m)',{exact:true}).fill('0.70')
    await limit.fill('2')
    await compare.click()
    await table.waitFor()
    const older=table.getByRole('row',{name:/Older recorded ground reached/}).getByRole('cell')
    if(!(await older.nth(0).textContent()).includes('(20%)')||!(await older.nth(1).textContent()).includes('(0%)')) {
      throw new Error('Incorrect older-ground overlap for the edited work area')
    }
    await contour.waitFor()
    const firstContour=await contour.getAttribute('d')
    const contourRoute=check.getByLabel('Forward contour runs',{exact:true})
    const routeGeometry=await contourRoute.getAttribute('d')
    const overlay=comparison.getByLabel('Pattern map overlay')
    await overlay.selectOption('stripes')
    await contour.waitFor({state:'detached'})
    await stripe.waitFor()
    const rank=comparison.getByRole('checkbox',{name:'Compare alternative starts',exact:true})
    await rank.check()
    await table.waitFor({state:'detached'})
    await compare.click()
    const starts=table.getByRole('row',{name:/Highest-scoring start/}).getByRole('cell')
    const checks=table.getByRole('row',{name:/Fitted starts checked/}).getByRole('cell')
    await starts.nth(0).waitFor()
    if((await starts.allTextContents()).join('|')!=='Run 1, pass 2|Run 2, pass 1' ||
       (await checks.allTextContents()).join('|')!=='4 of 4|8 of 8') throw new Error('Wrong fitted start choices or scan counts')
    await contour.waitFor()
    if(await contour.getAttribute('d')!==firstContour) throw new Error('Ranking changed the first-start baseline')
    await overlay.selectOption('contours-ranked')
    await check.locator('[data-resume-run="1"][data-resume-pass="2"]').waitFor()
    if(await contour.getAttribute('d')===firstContour||await contourRoute.getAttribute('d')!==routeGeometry) {
      throw new Error('The ranked overlay did not preserve routes and change the early cut')
    }
    await overlay.selectOption('stripes-ranked')
    await check.locator('[data-resume-run="2"][data-resume-pass="1"]').waitFor()
    await stripe.waitFor()
    const approach=check.getByRole('region',{name:'Travel to resume starts',exact:true})
    const pick=approach.getByRole('button',{name:'Pick approach point on map',exact:true})
    const previewApproach=approach.getByRole('button',{name:'Preview approach distances',exact:true})
    const approaches=approach.getByRole('table',{name:'Modeled approach distances',exact:true})
    const svg=check.getByRole('img',{name:'Your downloaded EPOS site map',exact:true})
    async function pickPoint(x,y) {
      await pick.click()
      await approach.getByText('Select an approach point on the map.',{exact:true}).waitFor()
      await svg.scrollIntoViewIfNeeded()
      const screen=await svg.evaluate((element,p)=>{
        const at=new DOMPoint(p.x,p.y).matrixTransform(element.getScreenCTM());return {x:at.x,y:at.y}
      },{x,y})
      await check.mouse.click(screen.x,screen.y)
    }
    await pickPoint(0,0)
    await previewApproach.click()
    await approaches.waitFor()
    await approaches.getByRole('columnheader',{name:'Forward fit',exact:true}).waitFor()
    const rows=await approaches.locator('tbody tr').all()
    if(rows.length!==4) throw new Error('Missing approach candidates')
    for(const [index,row] of rows.entries()) {
      const [mapDistance,total,fit]=await row.getByRole('cell').allTextContents()
      const metric=/^\d+(\.\d+)? m$/
      if(!metric.test(mapDistance)||!metric.test(total)) throw new Error('Missing approach or combined distances')
      if(Math.abs(parseFloat(total)-parseFloat(mapDistance)-2)>.11) throw new Error('Combined travel dropped the cutting distance')
      if(index%2===0?!metric.test(fit):fit!=='No turn fit found') throw new Error('Fitted and unfit approaches were not distinguished')
    }
    const stripeApproach=check.locator('[data-resume-approach="stripes-ranked"]')
    const contourApproach=check.locator('[data-resume-approach="contours-ranked"]')
    const fittedApproach=check.locator('[data-resume-fit="contours-ranked"]')
    await stripeApproach.waitFor()
    if(await check.locator('[data-resume-fit]').count()) throw new Error('An unfit approach drew a fitted route')
    const stripePoints=await stripeApproach.getAttribute('points')
    await overlay.selectOption('contours-ranked')
    await stripeApproach.waitFor({state:'detached'})
    await contourApproach.waitFor()
    await fittedApproach.waitFor()
    const contourPoints=await contourApproach.getAttribute('points')
    if(contourPoints===stripePoints||contourPoints.split(' ')[0]!==stripePoints.split(' ')[0]) {
      throw new Error('Approach overlay did not preserve the common origin and switch destinations')
    }
    const fittedPoints=(await fittedApproach.getAttribute('points')).split(' ')
    if(fittedPoints.length<3||fittedPoints[0]!==contourPoints.split(' ')[0]) throw new Error('The curved fit lost its start or turn')
    const totalLimit=approach.getByLabel('Total travel limit (m)',{exact:true})
    const compareBudget=approach.getByRole('button',{name:'Compare within total travel',exact:true})
    const budget=approach.getByRole('table',{name:'Total travel budget comparison',exact:true})
    const budgetRow=name=>budget.getByRole('row',{name:new RegExp(`^${name} `)}).getByRole('cell')
    await totalLimit.fill('8')
    await compareBudget.click()
    await budget.waitFor()
    if((await budgetRow('Checked starts').allTextContents()).join('|')!=='4|8' ||
       (await budgetRow('No forward fit').allTextContents()).join('|')!=='0|2' ||
       (await budgetRow('Total travel').allTextContents()).join('|')!=='8 m|8 m') {
      throw new Error('The budget comparison did not charge the approach for all checked starts')
    }
    await budgetRow('Top checked start').nth(0).filter({hasText:'Run 1, pass 2'}).waitFor()
    await overlay.selectOption('contours-budget')
    const budgetCut=check.locator('[data-resume-budget-cut="contours"]')
    const budgetFit=check.locator('[data-resume-fit="contours-budget"]')
    await budgetCut.waitFor()
    await budgetFit.waitFor()
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone resume comparison overflow')
    if(await table.evaluate(element=>element.parentElement.scrollWidth>element.parentElement.clientWidth)) {
      throw new Error('Phone resume comparison columns require horizontal scrolling')
    }
    if(await approaches.evaluate(element=>element.parentElement.scrollWidth>element.parentElement.clientWidth)) {
      throw new Error('Phone approach comparison columns require horizontal scrolling')
    }
    if(await budget.evaluate(element=>element.parentElement.scrollWidth>element.parentElement.clientWidth)) {
      throw new Error('Phone total travel comparison columns require horizontal scrolling')
    }
    await totalLimit.fill('1')
    await budget.waitFor({state:'detached'})
    await budgetFit.waitFor({state:'detached'})
    await budgetCut.waitFor({state:'detached'})
    await approaches.waitFor()
    await compareBudget.click()
    await budget.waitFor()
    if((await budgetRow('Over limit').allTextContents()).join('|')!=='4|8') throw new Error('Too-short limit did not exclude the approaches')
    await pickPoint(-1000,-1950)
    await approaches.waitFor({state:'detached'})
    await budget.waitFor({state:'detached'})
    await contourApproach.waitFor({state:'detached'})
    await fittedApproach.waitFor({state:'detached'})
    await previewApproach.click()
    await approaches.getByText('Origin lacks clearance',{exact:true}).first().waitFor()
    if(await approaches.getByText('Origin lacks clearance',{exact:true}).count()!==4 || await check.locator('[data-resume-approach]').count()) {
      throw new Error('An unsafe origin acquired an approach or retained a stale route')
    }
    await limit.fill('5')
    await table.waitFor({state:'detached'})
    await stripe.waitFor({state:'detached'})
    await approach.waitFor({state:'detached'})
    await compare.click()
    await older.nth(0).filter({hasText:'(40%)'}).waitFor()
    coverageAt=new Date(now+1000).toISOString()
    await refresh.click()
    await table.waitFor({state:'detached'})
    await contour.waitFor({state:'detached'})
    await build.click()
    await comparison.getByText('Refresh the last-cut map for the current registration.',{exact:true}).waitFor()
    if(writes.length||errors.length||coverageReads!==startingReads+2) throw new Error(`Unexpected requests or browser errors ${JSON.stringify({writes,errors,coverageReads})}`)
    return {staleRegistrationBlocked:true,editedAreaBound:true,earlyCutOverlap:true,swathOverlaySwitches:true,
      alternativeRunAndPassScored:true,startMarkerAndSwathSwitch:true,fullRoutePreserved:true,phoneColumnsFit:true,
      commonApproachOrigin:true,approachOverlaySwitch:true,approachPlusRunSeparate:true,approachOriginClearance:true,
      forwardFitUsesFittedStarts:true,unfitRetainsGeometry:true,fitOverlayClears:true,
      sharedTravelScoresAllCheckedStarts:true,totalBudgetSwathAndFit:true,budgetChangePreservesApproaches:true,
      overBudgetStartsExplicit:true,budgetPhoneColumnsFit:true,budgetScopeClears:true,
      approachPhoneColumnsFit:true,approachInvalidation:true,
      distanceChangeRebuilds:true,coverageRefreshInvalidates:true,phoneOverflow:false,coverageReads,apiWrites:writes.length}
  } finally {await check.close()}
}
