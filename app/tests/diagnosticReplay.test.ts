import {strict as assert} from 'node:assert'
import {test} from 'node:test'
import {parseDiagnosticFile} from '../src/diagnosticReplay.ts'
function payload(){return {schema_version:1,created_at:'2026-11-03T15:00:00Z',source:'cloud',mower_alias:'mower-1',model_family:'440 iQ',
 observations:[{observed_at:'2026-11-03T14:00:00Z',source_timestamp:12345,connected:true,battery_percent:77,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',inactive_reason:'NONE',error_code:25,error_confirmable:true,area_alias:'area-1'},areas:[{alias:'area-1',progress:50}]}],
 events:[],commands:[],messages:[{code:25,time:123456,severity:'WARNING'}],redaction:{identifiers:'pseudonyms',coordinates:'excluded',free_text:'excluded',credentials:'excluded',timestamps:'preserved'},limits:{observations:500,events:200,commands:100,messages:100,observations_truncated:false,events_truncated:false,commands_truncated:false,messages_truncated:false}}}
async function envelope(value:unknown){const payload_json=JSON.stringify(value);const sha256=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(payload_json)))].map(v=>v.toString(16).padStart(2,'0')).join('');return JSON.stringify({format:'robomower-diagnostic-v1',payload_json,sha256})}
test('replay validates integrity and preserves source clocks without creating a live workspace',async()=>{
 const result=await parseDiagnosticFile(await envelope(payload()));assert.equal(result.observations[0].source_timestamp,12345);assert.equal(result.messages[0].time,123456);assert.equal(result.source,'cloud')
 const broken=JSON.parse(await envelope(payload()));broken.payload_json=broken.payload_json.replace('77','78');await assert.rejects(parseDiagnosticFile(JSON.stringify(broken)),/checksum/)
})
test('replay rejects privileged extra fields, invalid shape and oversized files',async()=>{
 await assert.rejects(parseDiagnosticFile(await envelope({...payload(),credentials:{secret:'forbidden'}})),/unsupported/)
 const bad=payload();bad.observations[0].observed_at='2026-11-03T14:00:00';await assert.rejects(parseDiagnosticFile(await envelope(bad)),/unsupported/)
 await assert.rejects(parseDiagnosticFile(' '.repeat(4*1024*1024+1)),/4 MiB/)
})
