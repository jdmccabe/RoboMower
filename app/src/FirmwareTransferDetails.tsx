export type TransferDiagnostics={
  storage?:{total:number;used:number;blocks:number;free_blocks:number;allocated_pages:number;deleted_pages:number;retval:number}
  write_limit?:{native_bytes:number;used_bytes:number}
  last_write?:{offset:number;requested_bytes:number;response_received:boolean;native_result:number|null;
    reply_bytes:number|null;returned_length:number|null;acknowledged:boolean}
}

export default function FirmwareTransferDetails({report}:{report?:TransferDiagnostics}) {
  if(!report)return null
  const write=report.last_write,storage=report.storage,limit=report.write_limit
  const count=(value:number)=>value.toLocaleString()
  return <details className="firmware-reference"><summary>Transfer details</summary>
    {write&&<>
      <p>{!write.response_received?'No write reply was received. The amount written is unknown.':
        write.acknowledged?'The last write was acknowledged.':'The last write was refused or returned a different length.'}</p>
      <dl className="definition-list"><dt>Write position</dt><dd>{count(write.offset)} bytes</dd>
        <dt>Requested length</dt><dd>{count(write.requested_bytes)} bytes</dd>
        <dt>Native write result</dt><dd>{write.native_result??'No reply'}</dd>
        <dt>Returned length</dt><dd>{write.returned_length===null?'Unknown':`${count(write.returned_length)} bytes`}</dd>
      </dl>
    </>}
    {storage&&<dl className="definition-list"><dt>Logical free space before transfer</dt><dd>{count(storage.total-storage.used)} bytes</dd>
      <dt>Free storage blocks</dt><dd>{count(storage.free_blocks)} / {count(storage.blocks)}</dd></dl>}
    {limit&&<p className="small-note">Write chunks: {count(limit.used_bytes)} bytes; reported maximum: {count(limit.native_bytes)} bytes.</p>}
    <p className="small-note">These are saved transfer observations. They do not confirm cleanup or resolve the firmware job.</p>
  </details>
}
