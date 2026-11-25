/* eslint-disable no-unused-expressions -- Function expression consumed by the isolated runner. */
async (page,baseUrl='http://127.0.0.1:8321')=>{
  const check=await page.context().newPage(),writes=[],errors=[]
  check.on('pageerror',error=>errors.push(error.message))
  const mower={id:'cut-comparison-fixture',name:'Cut comparison fixture',model:'440 iQ'}
  const beforeSha='a'.repeat(64),currentSha='b'.repeat(64),unverifiedSha='c'.repeat(64),revision='d'.repeat(64)
  const registration='2026-11-05T12:00:00Z'
  const rect=(id,kind,left,right)=>({id,label:id,kind,shape:'polygon',points:[[left,-500],[right,-500],[right,500],[left,500]]})
  const before=[rect('Original area','work_area',-1000,1500)]
  const features=[rect('Edited area','work_area',0,2000),rect('Stay out','stay_out',1000,1250)]
  const map={status:'ready',source_sha256:currentSha,downloaded_at:registration,bounds:[0,-500,2000,500],features,
    geometry_count:2,point_count:8,counts:{work_area:1,stay_out:1}}
  const snapshot={source:'cloud',mower,status:{},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{},planner:{}}
  const aDay='2026-11-03',bDay='2026-11-04'
  function grid(spans,day){
    const tiles=new Map()
    for(const [left,right] of spans) for(let x=left;x<right;x+=50) for(let y=0;y<500;y+=50){
      const tx=Math.floor(x/250)*250,ty=Math.floor(y/250)*250,key=`${tx},${ty}`
      if(!tiles.has(key)) tiles.set(key,{x_mm:tx,y_mm:ty,subcells:[]})
      tiles.get(key).subcells.push([(y-ty)/50*5+(x-tx)/50,Date.parse(`${day}T12:00:00Z`)])
    }
    return [...tiles.values()]
  }
  const earlier=grid([[-500,1500]],aDay),later=grid([[0,500],[1000,2000]],bDay)
  const base={mower_id:mower.id,map_sha256:currentSha,registration_read_at:registration}
  let comparisons=0,coverageReads=0
  await check.route('**/api/**',route=>{
    const request=route.request(),url=new URL(request.url())
    if(request.method()!=='GET') writes.push(url.pathname)
    if(url.pathname==='/api/workspace') return route.fulfill({json:{mode:'live',snapshot,mowers:[mower],commands:[],recording:{active:false,count:0}}})
    if(url.pathname==='/api/site-map') return route.fulfill({json:map})
    if(url.pathname==='/api/map-locations') return route.fulfill({json:{...base,status:'ready',captured_at:registration,
      markers:[],calibration:{frame:'native_east_north_mm_matches_export',geographic_verified:true}}})
    if(url.pathname==='/api/site-map/revisions') return route.fulfill({json:{status:'ready',mower_id:mower.id,current_sha256:currentSha,
      versions:[currentSha,beforeSha,unverifiedSha].map(source_sha256=>({source_sha256,downloaded_at:registration}))}})
    if(url.pathname==='/api/coverage') {
      coverageReads++
      return route.fulfill({json:{...base,status:'ready',cell_size_mm:250,subcell_size_mm:50,
        candidates:[],calibration:{revision,width_mm:240,margin_mm:20},cells:later}})
    }
    if(url.pathname==='/api/coverage/comparison') {
      comparisons++
      const params=url.searchParams,aMap=params.get('a_map_sha256')
      for(const [key,value] of Object.entries({expected_mower_id:mower.id,expected_map_sha256:currentSha,
        a_from:aDay,a_through:aDay,b_from:bDay,b_through:bDay})) {
        if(params.get(key)!==value) throw new Error(`Wrong coverage comparison parameter ${key}`)
      }
      if(aMap===unverifiedSha) return route.fulfill({json:{...base,status:'unverified_revision',earlier_map_sha256:aMap}})
      if(aMap!==beforeSha) throw new Error('The comparison used the wrong saved revision')
      return route.fulfill({json:{...base,status:'ready',earlier_map_sha256:aMap,earlier_features:before,
        calibration_revision:revision,cell_size_mm:250,subcell_size_mm:50,
        windows:{a:{map_sha256:aMap,from_day:aDay,through_day:aDay,cells:earlier},
          b:{map_sha256:currentSha,from_day:bDay,through_day:bDay,cells:later}}}})
    }
    if(url.pathname==='/api/ground-notes') return route.fulfill({json:{source:'cloud',mower_id:mower.id,map_sha256:currentSha,entries:[]}})
    if(url.pathname==='/api/native-telemetry') return route.fulfill({json:{status:'needs_read',mower_id:mower.id,map_sha256:currentSha,
      capture_count:0,sample_count:0,configured:false,busy:false,samples:[]}})
    return route.fulfill({status:404,json:{detail:'Unused fixture endpoint'}})
  })
  try {
    await check.goto(`${baseUrl}/#/coverage`)
    const lastCut=check.locator('[data-cutting-age]')
    await lastCut.first().waitFor()
    const panel=check.getByRole('region',{name:'Cut coverage comparison',exact:true})
    await panel.getByText('Compare saved cut coverage',{exact:true}).click()
    const boundaries=panel.getByLabel('Window A boundaries',{exact:true})
    const compare=panel.getByRole('button',{name:'Compare saved cuts',exact:true})
    const download=panel.getByRole('button',{name:'Download cut comparison',exact:true})
    const layers=check.locator('[data-cut-comparison]')
    await panel.getByLabel('Window A start',{exact:true}).fill(aDay)
    await panel.getByLabel('Window A end',{exact:true}).fill(aDay)
    await panel.getByLabel('Window B start',{exact:true}).fill(bDay)
    await panel.getByLabel('Window B end',{exact:true}).fill(bDay)
    await boundaries.selectOption(unverifiedSha)
    await compare.click()
    await panel.getByRole('alert').filter({hasText:/no unambiguous match/}).waitFor()
    if(await layers.count()||await download.count()) throw new Error('The unverified revision gained an overlay or download')
    await boundaries.selectOption(beforeSha)
    await compare.click()
    const totals=panel.getByRole('table',{name:'Cut history comparison totals',exact:true})
    await totals.waitFor()
    await layers.last().waitFor()
    if(await layers.count()!==3||await lastCut.count()) throw new Error('The three evidence layers did not replace the last-cut overlay')
    const values=(await totals.getByRole('cell').allTextContents()).map(Number)
    if(values.join()!=='1,0.625,0.625,0.375,0.875') throw new Error(`Unexpected clipped cut totals ${values}`)
    await panel.getByText('Inspect coverage evidence',{exact:true}).click()
    await panel.getByText(/window A has 400 qualified squares/).waitFor()
    const [file]=await Promise.all([check.waitForEvent('download'),download.click()])
    const chunks=[]
    for await (const chunk of await file.createReadStream()) chunks.push(chunk)
    const exported=JSON.parse(Buffer.concat(chunks).toString('utf8'))
    if(file.suggestedFilename()!=='robomower-cut-comparison.json'||exported.format!=='robomower-cut-comparison-v1'||
      exported.windows.a.map_sha256!==beforeSha||exported.windows.b.map_sha256!==currentSha||exported.areas.retainedMm2!==625000||
      exported.areas.unknownMm2!==875000||exported.qualification.calibration_revision!==revision||
      exported.qualification.window_a_squares!==400||exported.qualification.window_b_squares!==300||
      exported.windows.a.cells||exported.mower_id) throw new Error('The derived export has the wrong scope or areas')
    const show=panel.getByRole('checkbox',{name:'Show cut comparison on map',exact:true})
    await show.uncheck();await layers.first().waitFor({state:'detached'});await lastCut.first().waitFor()
    await show.check();await layers.last().waitFor()
    await check.setViewportSize({width:390,height:844})
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw new Error('Phone cut comparison overflows')
    await panel.getByLabel('Window B end',{exact:true}).fill('2026-11-05')
    await layers.first().waitFor({state:'detached'});await download.waitFor({state:'detached'})
    await panel.getByLabel('Window B end',{exact:true}).fill(bDay)
    await compare.click();await layers.last().waitFor()
    await check.getByRole('button',{name:'Refresh last-cut map',exact:true}).click()
    await layers.first().waitFor({state:'detached'});await download.waitFor({state:'detached'})
    if(writes.length||errors.length||comparisons!==3||coverageReads<2) throw new Error(`Unexpected requests or browser errors ${JSON.stringify({writes,errors,comparisons,coverageReads})}`)
    return {unverifiedRevisionBlocked:true,layerCount:3,clippedAreaValues:values,downloadScopeVerified:true,evidenceVisible:true,
      restoredLastCut:true,dateChangeClearsComparison:true,coverageRefreshClearsComparison:true,phoneOverflow:false,comparisons,apiWrites:writes.length}
  } finally {await check.close()}
}
