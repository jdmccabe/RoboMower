export type NativeSetting={id:string;label:string;value:boolean|number|null;display:string;kind:'boolean'|'enum';
  availability:'reported'|'unavailable'|'unknown_code';choices:{value:number;label:string}[]}
export type NativeSettingsReport={status:'not_connected'}|{status:'needs_read';mower_id:string}|{
  status:'ready';mower_id:string;main_version:string;freshness:'recent'|'stale'|'clock_mismatch';fresh_for_ms:number;
  capture:{started_at:string;finished_at:string;sha256:string};
  groups:{id:string;label:string;available:boolean|null;availability_source:'flag'|'getter';read_at:string|null;settings:NativeSetting[]}[]
}
