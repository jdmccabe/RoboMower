/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],errors=[]
  check.on('pageerror',error=>errors.push(error.message))
  const mower={id:'corridor-fixture',name:'Corridor fixture',model:'440 iQ'}
  const map={status:'ready',source_sha256:'a'.repeat(64),downloaded_at:new Date().toISOString(),geometry_count:4,
    point_count:13,bounds:[0,-2000,27500,4000],counts:{transport_path:3,stay_out:1},features:[
      {id:'straight',kind:'transport_path',shape:'polyline',label:'Straight path',points:[[0,0],[10000,0]]},
      {id:'bend',kind:'transport_path',shape:'polyline',label:'Bent path',points:[[14000,-2000],[18000,-2000],[18000,2000]]},
      {id:'hook',kind:'transport_path',shape:'polyline',label:'Hook path',points:[[23000,-2000],[26000,-2000],[27500,0],[27500,4000]]},
      {id:'island',kind:'stay_out',shape:'polygon',label:'Island',points:[[7600,300],[8500,300],[8500,1100],[7600,1100]]},
    ]}
  const snapshot={source:'cloud',mower,status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}
  let registered=false,positionReads=0
  let registeredAt=new Date().toISOString()
  const positions=()=>({status:'ready',mower_id:mower.id,configured:true,
    map_sha256:registered?map.source_sha256:'stale',captured_at:registeredAt,markers:[],
    calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}})
  await check.route('**/api/**',route=>{
    const request=route.request(),url=new URL(request.url())
    if(url.pathname==='/api/map-locations/read') {
      if(request.method()!=='POST'||request.postDataJSON().expected_mower_id!==mower.id) throw new Error('Wrong fixture position read')
      positionReads++
      registeredAt=new Date(Date.parse(registeredAt)+1000).toISOString()
      return route.fulfill({json:positions()})
    }
    if(request.method()!=='GET') writes.push(url.pathname)
    if(url.pathname==='/api/workspace') return route.fulfill({json:{mode:'live',snapshot,mowers:[mower],commands:[],recording:{active:false,count:0}}})
    if(url.pathname==='/api/site-map') return route.fulfill({json:map})
    if(url.pathname==='/api/map-locations') return route.fulfill({json:positions()})
    if(url.pathname==='/api/ground-notes') return route.fulfill({json:{source:'cloud',mower_id:mower.id,map_sha256:map.source_sha256,entries:[]}})
    return route.fulfill({status:404,json:{detail:'Unused fixture endpoint'}})
  })
  try {
    await check.goto(`${baseUrl}/#/lawn`)
    const panel=check.getByRole('region',{name:'Grass corridor draft',exact:true})
    const path=panel.getByLabel('Transport path for grass corridor',{exact:true})
    await panel.getByText('Read nearby installation positions to register this EPOS map.',{exact:true}).waitFor()
    if(await path.count()) throw new Error('A stale registration offered a corridor draft')
    registered=true
    await check.reload()
    const generate=panel.getByRole('button',{name:'Preview grass corridor',exact:true})
    const from=panel.getByLabel('From path start (m)',{exact:true})
    const through=panel.getByLabel('Through distance (m)',{exact:true})
    const width=panel.getByLabel('Corridor width (m)',{exact:true})
    const radius=panel.getByLabel('Minimum turn radius (m)',{exact:true})
    const clearance=panel.getByLabel('Footprint clearance (m)',{exact:true})
    const fit=check.locator('[data-grass-corridor="forward-fit"]')
    const boundary=check.locator('[data-grass-corridor="boundary"]')
    const compare=panel.getByRole('checkbox',{name:'Compare cut coverage',exact:true})
    const entry=panel.getByRole('combobox',{name:'Check approaches from',exact:true})
    const estimate=panel.getByRole('checkbox',{name:'Estimate one visit',exact:true})
    const finish=panel.getByRole('combobox',{name:'Finish visit at',exact:true})
    const visitTable=panel.getByRole('table',{name:'Stripe coverage in one visit',exact:true})
    const visitTransfer=check.locator('[data-grass-corridor="visit-transfer"]')
    const visitExit=check.locator('[data-grass-corridor="visit-exit"]')
    const approaches=panel.getByRole('table',{name:'Corridor approach results',exact:true})
    const entryMarker=check.locator('[data-grass-corridor="approach-origin"]')
    const approachRoute=check.locator('[data-grass-corridor="approach"]')
    const swath=check.locator('[data-grass-corridor="cut-swath"]')
    const stripeStarts=check.locator('[data-grass-corridor="stripe-start"]')
    const download=panel.getByRole('button',{name:'Download work-area draft',exact:true})
    await path.selectOption('straight')
    await from.fill('1');await through.fill('6')
    await radius.fill('0.40');await clearance.fill('0.45')
    await generate.click()
    await panel.getByText(/Forward pass fits.*0 turns/).waitFor()
    await fit.waitFor({state:'attached'})
    if(!await fit.evaluate(line=>{
      const style=getComputedStyle(line)
      return style.stroke!=='none'&&parseFloat(style.strokeWidth)>0&&style.visibility==='visible'
    })) throw new Error('The straight fitted route has no visible stroke')
    if((await fit.getAttribute('points'))!=='1453,0 5547,0') throw new Error('Flat ends were not inset in the fitted map route')
    if(await download.isEnabled()) throw new Error('The draft skipped grass confirmation')
    await panel.getByRole('checkbox',{name:'I checked that the whole proposed area is grass.',exact:true}).check()
    const [file]=await Promise.all([check.waitForEvent('download'),download.click()])
    if(file.suggestedFilename()!=='robomower-grass-corridor-draft.json') throw new Error('The boundary draft export was lost')
    await compare.check()
    await boundary.waitFor({state:'detached'})
    await entry.selectOption('start')
    await generate.click()
    const table=panel.getByRole('table',{name:'Modeled corridor cut coverage',exact:true})
    await table.waitFor()
    const forward=table.getByRole('row',{name:/Centerline/}).getByRole('cell')
    const stripes=table.getByRole('row',{name:/Stripes/}).getByRole('cell')
    const values=async cells=>(await cells.allTextContents()).map(value=>parseFloat(value))
    const [oneCut,oneRemaining,onePass,oneRun]=await values(forward)
    const [stripeCut,stripeRemaining,stripePasses,stripeRuns]=await values(stripes)
    if(!(oneCut>0&&oneRemaining>0&&onePass===1&&oneRun===1&&stripeCut>oneCut&&stripeRemaining<oneRemaining&&stripePasses>=stripeRuns&&stripeRuns>1)) {
      throw new Error('The comparison did not report cut, remaining grass and separate runs')
    }
    await swath.waitFor()
    const centerSwath=await swath.getAttribute('d')
    await approaches.getByRole('row',{name:/Centerline.*Already aligned/}).waitFor()
    if(await entryMarker.getAttribute('cx')!=='1453'||await approachRoute.count()) throw new Error('Aligned centerline gained travel or the entry moved')
    if(await approaches.getByRole('row',{name:/Stripe run .*Forward approach fits/}).count()!==1 ||
       await approaches.getByRole('row',{name:/Stripe run .*No forward approach found/}).count()!==3) {
      throw new Error('The stripe results did not distinguish a fitted approach from no fit')
    }
    await panel.getByLabel('Corridor coverage overlay',{exact:true}).selectOption('stripes')
    await stripeStarts.first().waitFor()
    await approachRoute.waitFor({state:'attached'})
    if(await stripeStarts.count()!==stripeRuns||await swath.getAttribute('d')===centerSwath) throw new Error('The stripe overlay did not show its coverage and starts')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone coverage comparison overflows')
    await check.setViewportSize({width:1440,height:900})
    await entry.selectOption('end')
    await entryMarker.waitFor({state:'detached'});await approachRoute.waitFor({state:'detached'})
    await generate.click()
    await approaches.getByRole('row',{name:/Centerline.*No forward approach found/}).waitFor()
    if(await entryMarker.getAttribute('cx')!=='5547') throw new Error('The far entry did not replace the near entry')
    await width.fill('0.80')
    await boundary.waitFor({state:'detached'});await fit.waitFor({state:'detached'})
    await swath.waitFor({state:'detached'})
    await generate.click()
    await panel.getByText('The corridor is narrower than the selected footprint.',{exact:true}).waitFor()
    if(await fit.count()) throw new Error('The narrow draft drew a fitted route')

    await path.selectOption('bend')
    await compare.check()
    await entry.selectOption('start')
    await panel.getByRole('button',{name:'Use path end',exact:true}).click()
    await generate.click()
    await panel.getByText(/Forward pass fits.*1 turn\b/).waitFor()
    await fit.waitFor()
    if((await fit.getAttribute('points')).split(' ').length<4) throw new Error('The fitted bend is missing its arc')
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone corridor controls overflow')
    await check.getByRole('button',{name:'Read nearby positions',exact:true}).click()
    await fit.waitFor({state:'detached'})
    await swath.waitFor({state:'detached'})
    await entryMarker.waitFor({state:'detached'})
    await radius.waitFor()
    if(await boundary.count()) throw new Error('The new registration kept the old draft')
    await panel.getByRole('button',{name:'Use path end',exact:true}).click()
    await radius.fill('3.00');await width.fill('1.00')
    await fit.waitFor({state:'detached'})
    await generate.click()
    await panel.getByText('The modeled pass lacks clearance at the boundary.',{exact:true}).waitFor()

    await path.selectOption('hook')
    await compare.check()
    await entry.selectOption('start')
    await width.fill('2.60')
    await panel.getByLabel('Stripe bearing (°)',{exact:true}).fill('75')
    await panel.getByRole('button',{name:'Use path end',exact:true}).click()
    await estimate.check()
    await generate.click()
    const hookResult=approaches.getByRole('row',{name:/Stripe run 1.*Forward approach fits/})
    await hookResult.waitFor()
    const hookDistance=parseFloat(await hookResult.getByRole('cell').last().textContent())
    await panel.getByLabel('Corridor coverage overlay',{exact:true}).selectOption('stripes')
    const hookRoute=approachRoute.filter({visible:true}).first()
    await hookRoute.waitFor()
    if(hookDistance<=3||(await hookRoute.getAttribute('points')).split(' ').length<4) throw new Error('The turned approach was not drawn')
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone approach results overflow')

    await visitTable.waitFor()
    const visitOrder=(await visitTable.getByRole('row',{name:/Run order/}).getByRole('cell').textContent()).match(/\d+/g).map(Number)
    const visitCut=parseFloat(await visitTable.getByRole('row',{name:/Modeled cut/}).getByRole('cell').textContent())
    if(visitOrder.length<2||new Set(visitOrder).size!==visitOrder.length||visitCut<=0) throw new Error('The visit did not join distinct runs')
    const independentSwath=await swath.getAttribute('d')
    await panel.getByLabel('Corridor coverage overlay',{exact:true}).selectOption('visit')
    await visitTransfer.last().waitFor()
    if(await swath.getAttribute('d')===independentSwath||await visitTransfer.count()!==visitOrder.length) throw new Error('The visit reused the independent cut or omitted a transfer')
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone visit results overflow')
    await finish.selectOption('end')
    await visitTable.waitFor({state:'detached'});await visitTransfer.last().waitFor({state:'detached'})
    await generate.click()
    await visitTable.getByRole('columnheader',{name:'Exit at section end',exact:true}).waitFor()
    const [openOrder,exitOrder]=(await visitTable.getByRole('row',{name:/Run order/}).getByRole('cell').allTextContents()).map(value=>value.match(/\d+/g).map(Number))
    const [openCut,exitCut]=(await visitTable.getByRole('row',{name:/Modeled cut/}).getByRole('cell').allTextContents()).map(Number)
    if(openOrder.join()!==visitOrder.join()||openCut!==visitCut||exitOrder.at(-1)!==5||exitCut>=openCut||exitCut<=0) throw new Error('The exit comparison did not preserve the open visit and choose an eligible last run')
    await panel.getByLabel('Corridor coverage overlay',{exact:true}).selectOption('visit-exit')
    await visitExit.waitFor()
    if(!(await visitExit.getAttribute('points')).endsWith('27500,3547')) throw new Error('The visit did not rejoin the selected end of the transport section')
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone exit comparison overflows')
    await entry.selectOption('end')
    await visitTable.waitFor({state:'detached'});await visitTransfer.last().waitFor({state:'detached'})
    await visitExit.waitFor({state:'detached'})

    await path.selectOption('straight')
    await compare.check()
    await entry.selectOption('start')
    await from.fill('7');await through.fill('10');await generate.click()
    await panel.getByText('Draft conflicts prevent the forward check.',{exact:true}).waitFor()
    await panel.getByText('Resolve the draft conflicts to compare cut coverage.',{exact:true}).waitFor()
    if(await fit.count()||await swath.count()||await entryMarker.count()||await download.isEnabled()) throw new Error('The conflicting corridor acquired a fit, coverage, approach or export')
    if(writes.length||errors.length||positionReads!==1) throw new Error(`Unexpected requests or browser errors ${JSON.stringify({writes,errors,positionReads})}`)
    return {staleRegistrationBlocked:true,flatEndsInset:true,confirmedDraftDownloads:true,inputChangeClearsFit:true,
      narrowFitWithheld:true,roundedBendDrawn:true,boundaryClearanceReported:true,conflictBlocksFitAndExport:true,
      sameMapRegistrationChangeClearsDraft:true,coverageComparison:true,stripeRunMarkers:stripeRuns,phoneOverflow:false,
      alignedEntry:true,stripeApproachChecks:4,stripeApproachesFitted:1,reversingEntryClearsPreview:true,farEntryDoesNotReverseCenterline:true,
      turnedStripeApproachM:hookDistance,
      visitOrder,visitCut,visitOverlayClearedOnEntryChange:true,
      exitOrder,exitCut,exitOverlayClearedOnEntryChange:true,
      modeledCutM2:{centerline:oneCut,stripes:stripeCut},remainingM2:{centerline:oneRemaining,stripes:stripeRemaining},
      fixturePositionReads:positionReads,apiWrites:writes.length}
  } finally {await check.close()}
}
