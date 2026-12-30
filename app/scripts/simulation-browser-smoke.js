/* eslint-disable no-unused-expressions -- Loaded by run-browser-check.mjs */
async(page)=>{
  const lab=await page.context().newPage(),unexpected=[],errors=[];
  lab.on('pageerror',e=>errors.push(e.message));
  const yard={features:[{kind:'work_area',shape:'polygon',label:'Fixture',id:'a',
    points:[[0,0],[20000,0],[20000,12000],[0,12000]]}],revision:7,speed:250,samples:2,cell_mm:1000,
    tracks:[[[400,400,0],[1100,400,2500]]],tiles:[]};
  let runs=0,saved=false,resumed=false;
  await lab.route('**/api/**',route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(path==='/api/simulation/yard'&&request.method()==='GET')return route.fulfill({json:yard});
    if(path==='/api/simulation/save'){
      const data=request.postDataJSON();
      saved=data.trial_id==='trial'&&data.until_ms===2000;
      return route.fulfill({json:{progress:1}});
    }
    if(path==='/api/simulation/run'&&request.method()==='POST'){
      const data=request.postDataJSON();
      if(data.history==='fresh'&&data.area==='a'&&['stripes','contours'].includes(data.pattern)&&data.revision===7&&data.runs.length>0&&data.speed===250&&data.estimates===false)runs++;
      if(data.history==='resume'){
        resumed=saved&&data.progress===1&&data.keepout?.length===2&&data.optimized;
        return route.fulfill({json:{complete:true,trace:[],saved_m2:42}});
      }
      return route.fulfill({json:{trial_id:'trial',trace:[[0,4000,400,400,1400,400,900,250,null,7]],duration_ms:4000,distance_mm:1000,
        unknown_mm:1000,runs:1,pivot_ms:0,turn_tenths:0}});
    }
    unexpected.push(path);
    return route.abort();
  });
  try{
    await lab.goto('http://127.0.0.1:8321/#/simulation');
    const border=lab.locator('.border-trial')
    await border.locator('summary').click()
    const decision=border.getByRole('status')
    await decision.filter({hasText:/position unbounded.*0 cm simulated/}).waitFor()
    await border.getByLabel('Evidence').selectOption('outside')
    await decision.filter({hasText:/outside boundary.*0 cm simulated/}).waitFor()
    await border.getByLabel('Evidence').selectOption('clear')
    await decision.filter({hasText:/Inside.*45 cm simulated/}).waitFor()
    await border.locator('summary').click()
    const signal=lab.locator('.recovery-lab').filter({has:lab.getByLabel('Signal or motion scenario')})
    await signal.locator('summary').click()
    await signal.getByText('Charging confirmed',{exact:true}).first().waitFor()
    await signal.getByText('Still searching',{exact:true}).waitFor()
    await signal.getByLabel('Signal or motion scenario').selectOption('blindSpin')
    await signal.getByText(/No verified fix/).first().waitFor()
    await signal.getByLabel('Signal or motion scenario').selectOption('bias')
    await signal.getByText('Fix conflicts with measured ground travel',{exact:true}).first().waitFor()
    await signal.getByLabel('Signal or motion scenario').selectOption('homeLost')
    const outcome=signal.locator('.recovery-comparison strong').first()
    await outcome.filter({hasText:'EPOS lost again'}).waitFor()
    await signal.getByLabel('Signal or motion scenario').selectOption('homePoor')
    await outcome.filter({hasText:'insufficient fix accuracy'}).waitFor()
    await signal.getByLabel('Signal or motion scenario').selectOption('homeReserve')
    await outcome.filter({hasText:'Preserve docking reserve'}).waitFor()
    await signal.getByLabel('Signal or motion scenario').selectOption('clear')
    await signal.getByLabel('Interrupted task').selectOption('Mow')
    await signal.getByText('Ready to resume Mow',{exact:true}).first().waitFor()
    await signal.getByRole('slider').press('End')
    await signal.getByText(/position or heading too uncertain/).first().waitFor()
    await signal.locator('summary').click()
    if(await lab.getByRole('combobox',{name:'Route',exact:true}).inputValue()!=='fresh')throw Error('Wrong default route')
    for(const [i,kind] of ['stripes','contours','recorded'].entries()){
      await lab.locator('form select').nth(1).selectOption(kind);
      await lab.locator('form button[type=submit]').click();
      await lab.locator('tbody tr:visible').nth(i).waitFor();
      await lab.getByLabel('Playback speed').selectOption('3600');
      await lab.getByRole('button',{name:'Play',exact:true}).click();
      await lab.getByText(/^Finished/).waitFor();
      await lab.getByLabel('Simulation layer').selectOption('visits');
      await lab.locator('[data-sim-age]').first().waitFor({state:'attached'});
      await lab.getByRole('button',{name:'Reset'}).click();
      if(await lab.getByLabel('Simulation time').inputValue()!=='0')throw Error('Reset failed');
    }
    await lab.locator('form select').nth(1).selectOption('contours');
    await lab.locator('tbody button:visible').nth(1).click();
    await lab.getByLabel('Simulation time').press('Home');
    for(let i=0;i<5;i++)await lab.getByLabel('Simulation time').press('PageUp');
    await lab.getByText('Save progress here').click();
    await lab.getByText(/Saved through/).waitFor();
    await lab.getByText('Place test keep-out').click();
    await lab.getByLabel('Simulated yard').click();
    await lab.getByText('Remove test keep-out').waitFor();
    await lab.locator('form button[type=submit]').click();
    await lab.getByText(/No new trip needed/).waitFor();
    await lab.getByText('Remove test keep-out').click();
    if(!resumed||runs!==2||errors.length||unexpected.length)throw Error(JSON.stringify({runs,errors,unexpected}));
    return {planned:runs,saved,resumed,recorded:1,speed:3600,unexpected,errors};
  }finally{await lab.close()}
}
