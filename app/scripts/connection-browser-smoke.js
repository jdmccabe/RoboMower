// Synthetic connection outcomes only; never submits guesses to Husqvarna.
/* eslint-disable no-unused-expressions -- Playwright evaluates this function value. */
async (page) => {
  const check = await page.context().newPage();
  let attempt = 0;
  const workspace = {mode:'demo',mowers:[],env_credentials_available:false,recording:{active:false,count:0},
    connection:{state:'disconnected',message:'Not connected',active:false,saved_credentials:false,connected_at:null},
    snapshot:{source:'demo',mower:{id:'fixture',name:'Test mower',model:'Fixture'},status:{},work_areas:[],positions:[],calendar:[],statistics:{},settings:{},capabilities:{}}};
  await check.route('**/api/workspace', route => route.fulfill({json:workspace}));
  await check.route('**/api/epos-status', route => route.fulfill({json:{status:'needs_read',mower_id:'fixture'}}));
  await check.route('**/api/connect', async route => {
    attempt++;
    if(attempt===1){workspace.connection.state='failed';workspace.connection.message='Synthetic connection failed.';await route.fulfill({status:502,json:{detail:'Synthetic connection failed.'}});}
    else {workspace.mode='live';workspace.connection={state:'connected',message:'Connected to Husqvarna',active:true,saved_credentials:true,connected_at:new Date().toISOString()};await route.fulfill({json:workspace});}
  });
  try {
    await check.goto('http://127.0.0.1:8321/#/connections');
    await check.getByLabel('Application key',{exact:true}).fill('fixture-key');
    await check.getByLabel('Application secret',{exact:true}).fill('fixture-secret');
    await check.getByRole('button',{name:'Connect account',exact:true}).click();
    await check.locator('.connection-result.failure').waitFor();
    if(attempt!==1)throw new Error('A failed login must not retry automatically');
    await check.getByRole('button',{name:'Connect account',exact:true}).click();
    await check.locator('.connection-result.success').waitFor();
    await check.getByRole('region',{name:'Current connection',exact:true}).getByText('Account connection established',{exact:true}).waitFor();
    await check.getByText('Login saved on this PC. Leave the fields empty to use it.',{exact:true}).waitFor();
    if(await check.getByLabel('Application secret',{exact:true}).inputValue())throw new Error('Successful login did not clear the secret field');
    await check.setViewportSize({width:390,height:844});
    if(await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw new Error('Phone connection layout overflows');
    return {scope:'synthetic browser',failedAttemptVisible:true,successVisible:true,currentConnectionChanged:true,savedLoginVisible:true,secretClearedAfterSuccess:true,noAutomaticRetry:true,mobileOverflow:false};
  } finally {await check.close();}
}
