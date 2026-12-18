/* eslint-disable no-unused-expressions -- Loaded by run-browser-check.mjs */
async(page)=>{
  const lab=await page.context().newPage(),unexpected=[],errors=[];
  lab.on('pageerror',e=>errors.push(e.message));
  const yard={features:[{kind:'work_area',shape:'polygon',label:'Fixture',id:'a',
    points:[[0,0],[20000,0],[20000,12000],[0,12000]]}],revision:7,speed:250,samples:2,cell_mm:1000,
    tracks:[[[400,400,0],[1100,400,2500]]],tiles:[]};
  let runs=0;
  await lab.route('**/api/**',route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(path==='/api/simulation/yard'&&request.method()==='GET')return route.fulfill({json:yard});
    if(path==='/api/simulation/run'&&request.method()==='POST'){
      const data=request.postDataJSON();
      if(data.area==='a'&&['stripes','contours'].includes(data.pattern)&&data.revision===7&&data.runs.length>0&&data.speed===250&&data.estimates===false)runs++;
      return route.fulfill({json:{trace:[[0,4000,400,400,1400,400,900,250,null,7]],duration_ms:4000,distance_mm:1000,
        unknown_mm:1000,runs:1,pivot_ms:0,turn_tenths:0}});
    }
    unexpected.push(path);
    return route.abort();
  });
  try{
    await lab.goto('http://127.0.0.1:8321/#/simulation');
    for(const [i,kind] of ['stripes','contours','recorded'].entries()){
      await lab.locator('form select').nth(1).selectOption(kind);
      await lab.locator('form button').click();
      await lab.locator('tbody tr').nth(i).waitFor();
      await lab.getByLabel('Playback speed').selectOption('3600');
      await lab.getByRole('button',{name:'Play',exact:true}).click();
      await lab.getByText(/^Finished/).waitFor();
      await lab.getByLabel('Simulation layer').selectOption('visits');
      await lab.locator('[data-sim-age]').first().waitFor({state:'attached'});
      await lab.getByRole('button',{name:'Reset'}).click();
      if(await lab.locator('input[type=range]').inputValue()!=='0')throw Error('Reset failed');
    }
    if(runs!==2||errors.length||unexpected.length)throw Error(JSON.stringify({runs,errors,unexpected}));
    return {planned:runs,recorded:1,speed:3600,unexpected,errors};
  }finally{await lab.close()}
}