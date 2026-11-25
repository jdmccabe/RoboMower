type ClockField='milliseconds'|'message'
// Message.time prose says ms, but the vendor example and owner reports use s.
// Accept either only within a modern mower clock range; never shift through PC TZ.
function clockDate(value:number,field:ClockField) {
  if(!Number.isFinite(value)||value<=0||value>8.64e15)return null
  if(field==='message'){
    const min=Date.UTC(2000,0,1),max=Date.UTC(2101,0,1)
    if(value>=min/1000&&value<max/1000)value*=1000
    else if(value<min||value>=max)return null
  }
  return new Date(value)
}
export function mowerClock(value:number,field:ClockField='milliseconds') {
  const date=clockDate(value,field)
  return date?date.toISOString().slice(0,19).replace('T',' '):field==='message'&&Number.isFinite(value)&&value>0?`Raw clock ${value} (unit unknown)`:'Not reported'
}
export function mowerClockDay(value:number,field:ClockField='milliseconds') {
  return clockDate(value,field)?.toISOString().slice(0,10)??''
}
