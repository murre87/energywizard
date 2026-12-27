from pathlib import Path
import shutil
import subprocess
import pytest


@pytest.mark.skipif(shutil.which('node') is None,reason='Node.js required')
def test_settings_controls_save_and_restore_rejected_values_in_translated_card():
    root=Path(__file__).resolve().parents[1]
    script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const source=fs.readFileSync('webdashboard/static/app.js','utf8');
const elements=Object.fromEntries(['batplancard','batstyle','batstyledesc','batexport','batsupportarbitrage','batnormalmax','batreservebuffer','batwearore','batfullcharge','batfullstatus'].map(k=>[k,{}]));
const sent=[];let reject=false;
const ctx={window:{},document:{getElementById:k=>elements[k],querySelectorAll:()=>[]},
  BAT_STYLES:{balanced:['Balanced','desc']},esc:x=>x,toast:()=>{},userErr:e=>String((e&&e.message)||e),
  api:async()=>({has_battery:true,style:'balanced',styles:['balanced'],allow_export:false,support_arbitrage:false,normal_max_soc:90,discharge_buffer_soc:2,wear_ore_per_kwh:null,wear_default_ore_per_kwh:30,full_charge:{interval_days:0,last_full_at:null,next_due_at:null}}),
  postJSON:async(path,body)=>{if(reject)throw Error('synthetic');sent.push(body);return body;}};
vm.createContext(ctx);
vm.runInContext(source.slice(source.indexOf('async function mountBatteryPlanSettings('),source.indexOf('function mountLangSelect(')),ctx);
(async()=>{
 await ctx.mountBatteryPlanSettings();assert.equal(elements.batnormalmax.value,90);assert.equal(elements.batreservebuffer.value,2);
 elements.batnormalmax.value='85';await elements.batnormalmax.onchange();assert.equal(sent[0].normal_max_soc,85);
 elements.batreservebuffer.value='';await elements.batreservebuffer.onchange();assert.equal(elements.batreservebuffer.value,2);assert.equal(sent.length,1);
 reject=true;elements.batnormalmax.value='101';await elements.batnormalmax.onchange();assert.equal(elements.batnormalmax.value,85);
 reject=false;
 assert.equal(elements.batsupportarbitrage.checked,false);assert.equal(elements.batsupportarbitrage.disabled,true);
 elements.batexport.checked=true;await elements.batexport.onchange();
 assert.equal(elements.batsupportarbitrage.disabled,false);
 elements.batsupportarbitrage.checked=true;await elements.batsupportarbitrage.onchange();
 assert.equal(sent.at(-1).support_arbitrage,true);
 reject=true;elements.batsupportarbitrage.checked=false;await elements.batsupportarbitrage.onchange();
 assert.equal(elements.batsupportarbitrage.checked,true);
 reject=false;
 assert.equal(elements.batfullcharge.value,'0');
 elements.batfullcharge.value='30';await elements.batfullcharge.onchange();assert.equal(sent.at(-1).full_charge_interval_days,30);
 reject=true;elements.batfullcharge.value='14';await elements.batfullcharge.onchange();assert.equal(elements.batfullcharge.value,'30');reject=false;
 assert.equal(elements.batwearore.value,'');assert.equal(elements.batwearore.placeholder,30);  // #801 tomt = standard
 elements.batwearore.value='25';await elements.batwearore.onchange();assert.equal(sent.at(-1).wear_ore_per_kwh,25);assert.equal(elements.batwearore.value,25);
 reject=true;elements.batwearore.value='999';await elements.batwearore.onchange();assert.equal(elements.batwearore.value,25);reject=false;
 elements.batwearore.value='';await elements.batwearore.onchange();assert.equal(sent.at(-1).wear_ore_per_kwh,null);assert.equal(elements.batwearore.value,'');
 for(const lang of ['en','cs']){
  const dict=JSON.parse(fs.readFileSync('smartbox/i18n/'+lang+'.json','utf8'));
  for(const key of ['Normal laddgräns (%)','Marginal över reservnivån (%)','Ogiltiga batterigränser','Slitagekostnad (öre/kWh genom batteriet)','Slitagekostnaden ska vara 0–500 öre/kWh'])assert(dict[key]);
 }
})().catch(e=>{console.error(e);process.exitCode=1});
'''
    subprocess.run(['node','-e',script],cwd=root,check=True,capture_output=True,text=True)
