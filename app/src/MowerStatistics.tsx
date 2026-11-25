import type {Snapshot} from './types'
import {useDisplay} from './preferenceContext'

const fields:[string,string,string][]=[['cuttingBladeUsageTime','Blade use since reset','s'],['numberOfChargingCycles','Charging cycles',''],['numberOfCollisions','Reported collisions',''],['totalRunningTime','Wheel running time','s'],['totalCuttingTime','Cutting time','s'],['totalChargingTime','Charging time','s'],['totalSearchingTime','Searching time','s'],['totalDriveDistance','Estimated driving distance','m'],['upTime','Cloud connected time','s'],['downTime','Cloud disconnected time','s']]
export function MowerStatistics({snapshot:s}:{snapshot:Snapshot}) {
  const display=useDisplay()
  return <section className="panel"><span className="eyebrow">REPORTED OPERATING TOTALS</span><h3>Mowing and charging statistics</h3><dl className="definition-list">
    {fields.map(([key,label,unit])=>{const value=s.statistics[key];return <div key={key} className="definition-pair"><dt>{label}</dt><dd>{typeof value==='number'&&Number.isFinite(value)?unit==='m'?display.distance(value):unit==='s'?`${(value/3600).toLocaleString(undefined,{maximumFractionDigits:1})} h`: `${value.toLocaleString()}${unit?' '+unit:''}`:'Not reported'}</dd></div>})}
  </dl><p className="small-note">Totals are supplied by the mower. Distance is its estimate; collisions are not geolocated incidents. Missing values remain unknown.</p></section>
}
