/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page, baseUrl = 'http://127.0.0.1:8321') => {
  const check = await page.context().newPage()
  const errors = []
  const writes = []
  check.on('pageerror', error => errors.push(error.message))
  const rectangle = (id, kind, label, x, y, w, h) => ({id,kind,label,shape:'polygon',points:[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]})
  const map = {status:'ready', source_sha256:'contour-map', downloaded_at:new Date().toISOString(), geometry_count:3,
    point_count:12, bounds:[-10000,-10000,26000,10000], counts:{work_area:2,stay_out:1}, features:[
      rectangle('first','work_area','First lawn',-10000,-10000,20000,20000),
      rectangle('second','work_area','Second lawn',14000,1000,12000,6500),
      rectangle('exclusion','stay_out','Exclusion',-2000,-2000,4000,4000),
    ]}
  const workspace = {mode:'live',mowers:[],recording:{active:false,count:0},snapshot:{source:'cloud',
    mower:{id:'contour-fixture',name:'Fixture',model:'Fixture'},status:{},capabilities:{},positions:[],
    work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}}
  let registered = false
  await check.route('**/api/**', route => {
    const request = route.request()
    const endpoint = new URL(request.url()).pathname
    if (request.method() !== 'GET') writes.push(endpoint)
    if (endpoint === '/api/workspace') return route.fulfill({json:workspace})
    if (endpoint === '/api/site-map') return route.fulfill({json:map})
    if (endpoint === '/api/ground-notes') return route.fulfill({json:{source:'cloud',mower_id:'contour-fixture',map_sha256:map.source_sha256,entries:[]}})
    if (endpoint === '/api/map-locations') return route.fulfill({json:{status:'ready',mower_id:'contour-fixture',
      map_sha256:registered ? map.source_sha256 : 'stale-map', markers:[],
      calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}}})
    return route.fulfill({status:404,json:{detail:'Unexpected fixture endpoint'}})
  })
  try {
    await check.goto(`${baseUrl}/#/lawn`)
    const panel = check.getByRole('region',{name:'Contour fill preview',exact:true})
    await check.getByText(/saved map changed/i).first().waitFor()
    if (await panel.getByRole('combobox').count()) throw new Error('Preview offered for a stale registration')
    registered = true
    await check.reload()
    const area = panel.getByRole('combobox',{name:'Work area for contour preview'})
    const layer = check.locator('.contour-preview-layer')
    await area.selectOption('first')
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await panel.getByRole('status').getByText(/closed loops/).waitFor()
    const path = await layer.getAttribute('d')
    if ((path.match(/M/g) ?? []).length < 2) throw new Error('Preview did not draw multiple loops')
    await area.selectOption('second')
    await layer.waitFor({state:'detached'})
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await layer.waitFor()
    await panel.getByRole('checkbox',{name:'Connect passes with forward turns'}).check()
    await layer.waitFor({state:'detached'})
    await panel.getByLabel('First loop inset (m)').fill('0.60')
    await panel.getByLabel('Loop spacing (m)').fill('0.70')
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await panel.getByText(/Rounded passes 4 · Forward runs 1 · Links 3/).waitFor()
    const forward = check.locator('.contour-forward-layer')
    const links = check.locator('.contour-forward-link')
    const forwardPath=await forward.getAttribute('d')
    if (!forwardPath.includes('A') || (forwardPath.match(/C/g) ?? []).length!==3) throw new Error('Rounded runs or links are missing')
    if (await forward.locator('xpath=..').getAttribute('transform')!=='translate(14000 1000)') throw new Error('Forward route origin is wrong')
    await panel.getByLabel('First route level').fill('2')
    await panel.getByLabel('Levels to route').fill('2')
    await forward.waitFor({state:'detached'})
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await panel.getByText(/Route levels 2–3\. Rounded passes 2 · Forward runs 1 · Links 1/).waitFor()
    await links.waitFor()
    await panel.getByLabel('Footprint clearance (m)').fill('3.00')
    await forward.waitFor({state:'detached'})
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await panel.getByText(/Unfitted loops 2/).waitFor()
    await layer.waitFor()
    if (await links.count()) throw new Error('A route appeared with insufficient clearance')
    await panel.getByLabel('Footprint clearance (m)').fill('0.45')
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await links.waitFor()
    await panel.getByRole('checkbox',{name:'Compare with stripes'}).check()
    await forward.waitFor({state:'detached'})
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    const table=panel.getByRole('table',{name:'Modeled contour and stripe comparison'})
    await table.waitFor()
    const passes=await table.getByRole('row',{name:/Cutting passes/}).getByRole('cell').allTextContents()
    if (passes.join(',')!=='2,8') throw new Error(`Unexpected pass counts ${passes}`)
    await panel.getByText(/Loops outside the selected contour levels 2/).waitFor()
    const contourSwath=check.locator('[aria-label="Modeled contour cut swath"]')
    const stripeSwath=check.locator('[aria-label="Modeled stripe cut swath"]')
    const stripeLayer=check.locator('.stripe-forward-layer')
    await contourSwath.waitFor()
    const overlay=panel.getByLabel('Pattern map overlay')
    await overlay.selectOption('stripes')
    await contourSwath.waitFor({state:'detached'})
    await stripeSwath.waitFor()
    if (!(await stripeLayer.getAttribute('d')).includes('A')) throw new Error('Stripe turns were not drawn')
    await check.setViewportSize({width:390,height:844})
    if (await check.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error('Phone comparison overflow')
    await panel.getByLabel('Stripe bearing (° from north)').fill('32')
    await stripeLayer.waitFor({state:'detached'})
    await table.waitFor({state:'detached'})
    await panel.getByRole('button',{name:'Preview contours',exact:true}).click()
    await table.waitFor()
    await contourSwath.waitFor()
    await overlay.selectOption('stripes')
    await stripeLayer.waitFor()
    await panel.getByRole('button',{name:'Clear preview',exact:true}).click()
    await layer.waitFor({state:'detached'})
    await forward.waitFor({state:'detached'})
    await stripeLayer.waitFor({state:'detached'})
    if (writes.length || errors.length) throw new Error(`Unexpected browser errors or writes: ${JSON.stringify({errors,writes})}`)
    return {staleMapBlocked:true, workerRendered:true, areaChangeCleared:true, roundedRunsRendered:true, levelWindowApplied:true,
      inputChangeCleared:true, insufficientClearanceHidden:true, comparisonAndScopeVisible:true, swathOverlaySwitches:true,
      bearingChangeClearsAndRebuilds:true, mobileOverflow:false, clearWorks:true, mowerRequests:0}
  } finally {
    await check.close()
  }
}
