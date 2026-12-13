export type DeliveryStatus = {
  configured:boolean;state:string;message:string;last_received_at?:string|null;
  native_sessions?:number;native_completed?:number;active_uploads?:number;last_native_failure?:string|null;
  last_native_diagnostic?:{phase:string;image_verified:boolean;hash_replies:number;requests:number;received_bytes:number;sent_bytes:number;last_operation:number[]|null}|null;
  last_native_batch?:{files:number;new_files:number;new_samples:number;duplicate_files:number;empty:boolean}|null;
}
export function CollectorDeliveryDiagnostics({status:s}:{status:DeliveryStatus}) {
  const d=s.last_native_diagnostic,b=s.last_native_batch
  if (s.native_sessions===undefined) return null
  return <details><summary>Wi-Fi delivery diagnostics</summary>
    <p className="small-note">These are PC listener observations since the service started. The last completed batch and last connection can describe different attempts. Saved file authentication is checked separately.</p>
    <dl className="definition-list">
      <dt>Connection attempts / completed</dt><dd>{s.native_sessions} / {s.native_completed??0}</dd>
      <dt>Active uploads</dt><dd>{s.active_uploads??0}</dd>
      <dt>Last connection phase</dt><dd>{d?.phase??'None observed'}</dd>
      <dt>Last failure type</dt><dd>{s.state==='blocked'?s.message:s.last_native_failure??'None recorded'}</dd>
      {d&&<><dt>Firmware block checks in that connection</dt><dd>{d.hash_replies} of 128; {d.image_verified?'matched':'not verified'}</dd>
        <dt>Last operation</dt><dd>{d.last_operation?.join(' / ')??'None'}</dd>
        <dt>Received / sent bytes</dt><dd>{d.received_bytes} / {d.sent_bytes}</dd></>}
      {b&&<><dt>Last completed batch</dt><dd>{b.new_files} new files, {b.new_samples} new samples, {b.duplicate_files} duplicate files</dd>
        <dt>Saved backlog drained</dt><dd>{b.empty?'No further closed file was reported':'Stopped at the bounded batch limit'}</dd></>}
    </dl>
  </details>
}
