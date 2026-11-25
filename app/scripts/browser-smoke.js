// Run with the Playwright tool's browser_run_code_unsafe filename option.
// Uses its own page and refuses to alter a connected live workspace.
/* eslint-disable no-unused-expressions -- Playwright evaluates this function value. */
async (page) => {
  const check = await page.context().newPage();
  const errors = [];
  check.on('pageerror', error => errors.push(error.message));
  const result = {};
  try {
    await check.setViewportSize({width:1440, height:1000});
    await check.goto('http://127.0.0.1:8321/#/overview');
    await check.getByText('EXAMPLE WORKSPACE', {exact:true}).waitFor();
    const workspace = await check.evaluate(async () => (await fetch('/api/workspace')).json());
    const catalogue = await check.evaluate(async () => (await fetch('/api/features')).json());
    const expectedFeatures = catalogue.screens.reduce((sum,screen) => sum+screen.features.length,0);
    if (workspace.mode !== 'demo') throw new Error('UI smoke requires the example workspace; live session left unchanged.');
    const nav = check.getByRole('navigation', {name:'Main navigation'});
    const names = await nav.getByRole('link').allTextContents();
    if (names.length !== catalogue.screens.length) throw new Error('Navigation differs from the screen catalogue.');
    result.screens = names;
    result.motionControlsDisabled = await check.getByRole('button', {name:'Mow',exact:true}).isDisabled();
    if (!result.motionControlsDisabled) throw new Error('Read-only Mow control must be disabled.');
    result.desktopOverflow = await check.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    if (result.desktopOverflow) throw new Error('Desktop overflows horizontally.');
    await check.screenshot({path:'F:/repos/RoboMower/app/test-results/desktop.png',fullPage:true});

    for (const name of names) {
      await nav.getByRole('link', {name:name.trim(),exact:true}).click();
      await check.getByRole('heading', {level:1, name:name.trim() === 'Overview' ? 'Overview' : name.trim(),exact:true}).waitFor();
      if (!(await check.getByText('EXAMPLE WORKSPACE', {exact:true}).isVisible())) throw new Error('Source label missing on '+name);
    }
    await check.getByRole('heading', {name:'Complete feature list',exact:true}).waitFor();
    result.catalogueFeatures = await check.locator('.feature-row').count();
    if (result.catalogueFeatures !== expectedFeatures) throw new Error('Rendered feature list differs from the server catalogue.');
    await check.getByRole('textbox', {name:'Search feature plan'}).fill('PIN');
    result.pinSearchMatches = await check.locator('.feature-row').count();
    if (result.pinSearchMatches < 2) throw new Error('PIN features not discoverable.');
    await check.getByRole('button', {name:'Clear feature search'}).click();

    await nav.getByRole('link', {name:'Overview',exact:true}).click();
    await nav.getByRole('link', {name:'History & diagnostics',exact:true}).click();
    await check.getByRole('button',{name:'Record an example',exact:true}).click();
    await check.locator('tbody tr').first().waitFor();
    await check.reload();
    await check.locator('tbody tr').first().waitFor();
    result.historySurvivesReload = true;
    const exported = await check.evaluate(async () => (await fetch('/api/export')).json());
    if (!exported.observations.length || exported.observations.some(r => r.source !== 'demo')) throw new Error('Source filtering failed in export.');
    result.exportSourceIsolation = true;

    await check.setViewportSize({width:390,height:844});
    await check.getByRole('button', {name:'Open navigation',exact:true}).click();
    await nav.getByRole('link', {name:'Overview',exact:true}).click();
    await check.getByRole('heading', {name:'Overview',exact:true}).waitFor();
    await check.waitForFunction(() => document.querySelector('.sidebar').getBoundingClientRect().right <= 0);
    result.mobileOverflow = await check.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    if (result.mobileOverflow) throw new Error('Phone layout overflows horizontally.');
    await check.screenshot({path:'F:/repos/RoboMower/app/test-results/phone.png',fullPage:true});
    await check.getByRole('button', {name:'Open navigation',exact:true}).click();
    await nav.getByRole('link', {name:'Connections',exact:true}).click();
    await check.getByLabel('Application secret', {exact:true}).waitFor();
    result.mobileNavigation = true;

    const manifest = await check.evaluate(async () => (await fetch('/manifest.webmanifest')).json());
    for (const icon of manifest.icons) {
      const response = await check.request.get('http://127.0.0.1:8321'+icon.src);
      if (!response.ok()) throw new Error('Missing PWA icon: '+icon.src);
    }
    result.manifestAndIcons = true;
    result.pageErrors = errors;
    if (errors.length) throw new Error('Browser exceptions: '+errors.join('; '));
    return result;
  } finally {
    await check.close();
  }
}
