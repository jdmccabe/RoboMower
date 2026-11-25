/* eslint-disable no-unused-expressions -- Function expression for isolated runner. */
async(page)=>{
 const check=await page.context().newPage(),errors=[];check.on('pageerror',e=>errors.push(e.message));
 const now=new Date().toISOString(),w={mode:'live',mowers:[],commands:[],recording:{active:false,count:0},snapshot:{source:'cloud',observed_at:now,source_timestamp:1000,connected:true,mower:{id:'fixture',name:'Fixture',model:'Fixture'},status:{state:'PAUSED',activity:'STOPPED_IN_GARDEN'},capabilities:{},positions:[],work_areas:[],calendar:[],settings:{},statistics:{cuttingBladeUsageTime:7200},planner:{}}};
 let resets=0,verifications=0,uncertain=false,expected=8000;
 await check.route('**/api/**',r=>r.fulfill({status:404,json:{detail:'Unexpected synthetic endpoint'}}));
 await check.route('**/api/workspace',r=>r.fulfill({json:w}));
 await check.route('**/api/maintenance',r=>r.fulfill({json:{source:'cloud',mower_id:'fixture',entries:[]}}));
 await check.route('**/api/refresh',r=>r.fulfill({json:w}));
 await check.route('**/api/commands',r=>{
  const b=r.request().postDataJSON();resets++;
  if(b.kind!=='ResetBladeCounter'||b.expected_mower_id!=='fixture'||b.params.expected_seconds!==expected||b.params.confirm_blades_changed!==true||Object.keys(b.params).length!==2)throw new Error('Counter reset lacks exact target/value confirmation');
  w.snapshot.source_timestamp++;
  if(!uncertain)w.snapshot.statistics.cuttingBladeUsageTime=0;
  w.commands=[{id:b.request_id,kind:b.kind,params:b.params,created_at:now,status:uncertain?'uncertain':'accepted',message:uncertain?'Synthetic outcome unknown; nothing retried.':'Accepted by Husqvarna.',verification:uncertain?null:{observed_at:now,status:w.snapshot.status,matches:true,newer_source_status:true,blade_usage_seconds:0}}];
  return r.fulfill({json:w});
 });
 await check.route('**/api/commands/*/verify',r=>{verifications++;w.commands[0].verification={observed_at:now,status:w.snapshot.status,matches:false,newer_source_status:true,blade_usage_seconds:9000};return r.fulfill({json:w})});
 await check.goto('http://127.0.0.1:8321/#/mower');
 const panel=check.locator('.blade-counter');await panel.getByRole('heading',{name:'Blade-use counter',exact:true}).waitFor();
 await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).click();
 const confirm=()=>panel.getByRole('button',{name:'Confirm blade counter reset',exact:true});
 if(!await confirm().isDisabled())throw new Error('Counter reset did not require confirmation');
 await panel.getByRole('button',{name:'Cancel counter reset',exact:true}).click();if(resets)throw new Error('Cancel sent a reset');
 await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).click();await panel.getByLabel('I changed the cutting blades',{exact:true}).check();
 w.snapshot.statistics.cuttingBladeUsageTime=8000;await check.getByRole('button',{name:'Refresh observation',exact:true}).click();
 await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).waitFor();
 await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).click();
 if(await panel.getByLabel('I changed the cutting blades',{exact:true}).isChecked())throw new Error('Changed counter retained old confirmation');
 await panel.getByLabel('I changed the cutting blades',{exact:true}).check();await confirm().click();
 await panel.getByText('A newer cloud report shows the blade-use counter at zero.',{exact:false}).waitFor();
 if(!await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).isDisabled())throw new Error('Zero counter reset remains enabled');
 uncertain=true;expected=9000;w.snapshot.statistics.cuttingBladeUsageTime=9000;await check.getByRole('button',{name:'Refresh observation',exact:true}).click();
 await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).click();await panel.getByLabel('I changed the cutting blades',{exact:true}).check();await confirm().click();
 await panel.getByText('Outcome unknown',{exact:true}).waitFor();await panel.getByRole('button',{name:'Check status',exact:true}).click();
 await panel.getByText('A newer cloud report still shows usage; the reset is not verified.',{exact:false}).waitFor();
 delete w.snapshot.statistics.cuttingBladeUsageTime;await check.getByRole('button',{name:'Refresh observation',exact:true}).click();
 await panel.getByText('This mower does not currently report a usable blade-use counter.',{exact:true}).waitFor();
 if(!await panel.getByRole('button',{name:'Prepare counter reset',exact:true}).isDisabled())throw new Error('Unavailable counter reset offered');
 await check.setViewportSize({width:390,height:844});const overflow=await check.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(errors.length||overflow||resets!==2||verifications!==1)throw new Error('Reset repeated or browser failed');
 await check.close();return {scope:'synthetic blade counter only; no owner reset',cancelSendsNothing:true,confirmationRequired:true,changedCounterClearsConfirmation:true,exactTargetAndCounter:true,newerZeroReport:true,zeroAndUnavailableDisabled:true,uncertainNotRetried:true,readOnlyVerification:true,phoneOverflow:overflow,pageErrors:errors};
}
