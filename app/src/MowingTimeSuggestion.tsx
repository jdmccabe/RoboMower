import {useEffect,useMemo,useState} from 'react'
import {areaPaths} from 'clipper2-ts'
import {api} from './api'
import {WEEKDAYS} from './calendar'
import type {CalendarWindow,Weekday} from './calendar'
import type {MapLocations} from './locationTypes'
import {CAPACITY_GUIDANCE,CAPACITY_SOURCE,capacityForModel,estimateMowingTime,recordedMowingProgress,reportedProgress,suggestWeeklyWindows} from './mowingTime'
import type {MowingPattern} from './mowingTime'
import type {SiteMapData} from './SiteMapView'
import type {Snapshot,WorkArea} from './types'
import {prepareWorkArea} from './workAreaGeometry'

type CachedMap = SiteMapData & {mower_id:string}
type CachedInputs = {history:Snapshot[]|null;map:CachedMap|null;location:MapLocations|null;loadedAt:number}
type Props = {snapshot:Snapshot;areaId:number|null;draft:CalendarWindow[];busy:boolean;onAdd:(windows:readonly CalendarWindow[])=>void}

const normalizeName=(name:unknown)=>typeof name==='string'?name.trim().replace(/\s+/g,' ').toLowerCase():''
const clock=(minute:number)=>`${String(Math.floor(minute/60)%24).padStart(2,'0')}:${String(minute%60).padStart(2,'0')}`
const minuteOfDay=(time:string)=>time?Number(time.slice(0,2))*60+Number(time.slice(3)):NaN
const minutesText=(value:number)=>`${value.toLocaleString()} min`

function registeredAreaSize(map:CachedMap|null,location:MapLocations|null,snapshot:Snapshot,area:WorkArea|undefined) {
  if (!area || !map || map.status!=='ready' || !Array.isArray(map.features) || map.mower_id!==snapshot.mower.id ||
      location?.status!=='ready' || location.mower_id!==map.mower_id || location.map_sha256!==map.source_sha256 ||
      location.calibration?.frame!=='native_east_north_mm_matches_export' || location.calibration.geographic_verified!==true) return null
  const name=normalizeName(area.name)
  if (!name || snapshot.work_areas.filter(value=>normalizeName(value.name)===name).length!==1) return null
  const features=map.features.filter(value=>value.kind==='work_area' && value.shape==='polygon' && normalizeName(value.label)===name)
  if (features.length!==1) return null
  try {
    const size=Math.abs(areaPaths(prepareWorkArea(features[0],map.features).allowed))/1_000_000
    return Number.isFinite(size) && size>0?size:null
  } catch {
    return null
  }
}

export function MowingTimeSuggestion({snapshot,areaId,draft,busy,onAdd}:Props) {
  const [inputs,setInputs]=useState<CachedInputs|null>(null)
  const [areaInput,setAreaInput]=useState('')
  const [patternInput,setPatternInput]=useState<MowingPattern|null>(null)
  const [measurement,setMeasurement]=useState('')
  const [passes,setPasses]=useState('1')
  const [days,setDays]=useState<Weekday[]>([...WEEKDAYS])
  const [from,setFrom]=useState('08:00'),[through,setThrough]=useState('18:00')
  const [added,setAdded]=useState(0)
  const matches=snapshot.work_areas.filter(area=>area.workAreaId===areaId)
  const area=matches.length===1?matches[0]:undefined
  const blocked=areaId!==null && (!area || area.enabled===false || area.schedulable===false)
  const reportedPattern=area?.type==='SYSTEMATIC'?'systematic':area?.type==='RANDOM'?'irregular':null
  const unsupportedPattern=!!area?.type && !reportedPattern
  const pattern=reportedPattern??patternInput
  const mowerId=snapshot.mower.id
  const capacity=capacityForModel(snapshot.mower.model)
  const needsArea=pattern==='irregular' && capacity!==null

  useEffect(()=>{
    let active=true
    void Promise.allSettled([
      api<{observations:Snapshot[]}>('history'),
      areaId===null?Promise.resolve(null):api<CachedMap>('site-map'),
      areaId===null?Promise.resolve(null):api<MapLocations>('map-locations'),
    ]).then(([history,map,location])=>{
      if (!active) return
      setInputs({
        history:history.status==='fulfilled' && Array.isArray(history.value?.observations)?history.value.observations:null,
        map:map.status==='fulfilled'?map.value:null,
        location:location.status==='fulfilled'?location.value:null,
        loadedAt:Date.now(),
      })
    })
    return()=>{active=false}
  },[mowerId,areaId])

  const mappedSize=useMemo(()=>registeredAreaSize(inputs?.map??null,inputs?.location??null,snapshot,area),[inputs,snapshot,area])
  const evidence=useMemo(()=>recordedMowingProgress(inputs?.history??[],snapshot,areaId??-1,inputs?.loadedAt??0),[inputs,snapshot,areaId])
  const progress=reportedProgress(area?.progress)
  const estimate=estimateMowingTime({model:snapshot.mower.model,pattern,areaM2:areaInput===''?mappedSize:Number(areaInput),
    progress,passesPerWeek:Number(passes),measuredMinutes:measurement===''?null:Number(measurement),evidence})
  const suggestion=estimate.status==='ready'?suggestWeeklyWindows({draft,reported:snapshot.calendar,areaId,from:minuteOfDay(from),
    through:minuteOfDay(through),days,requiredMinutes:estimate.weeklyMinutes}):null
  if (blocked) return <p>The selected work area is missing, disabled or unavailable for scheduling.</p>
  if (unsupportedPattern) return <p>The reported {area?.type} pattern has no mowing-time estimate.</p>

  return <div className="schedule-suggestion">
    <p>Estimate the operating time for {area?.name??'this mower'} and fill unused calendar time. A preview uses saved PC data.</p>
    {capacity&&<p className="small-note">The 440 iQ is rated for up to 1 acre irregular or 2 acres systematic, with up to 24 hours of scheduled operation per day. <a href={CAPACITY_SOURCE} target="_blank" rel="noreferrer">Model specifications</a> · <a href={CAPACITY_GUIDANCE} target="_blank" rel="noreferrer">Capacity guidance</a></p>}
    {reportedPattern&&<p>The mower reports {reportedPattern} mowing.</p>}
    <div className="editor-fields">
      {!reportedPattern&&<label>Mowing pattern<select value={patternInput??''} onChange={event=>{setPatternInput((event.target.value||null) as MowingPattern|null);setMeasurement('')}}>
        <option value="">Choose pattern</option><option value="systematic">Systematic</option><option value="irregular">Irregular</option>
      </select></label>}
      {needsArea&&<label>Area (m²)<input type="number" min="0.01" max="1000000" step="any" placeholder={mappedSize===null?'Enter measured area':mappedSize.toFixed(1)} value={areaInput} onChange={event=>setAreaInput(event.target.value)}/></label>}
      {pattern==='systematic'&&<label>Full passes per week<input type="number" min="1" max="14" value={passes} onChange={event=>setPasses(event.target.value)}/></label>}
      {pattern&&<label>{pattern==='systematic'?'Measured full pass (minutes)':'Measured daily operating time (minutes)'}<input type="number" min="1" max={pattern==='systematic'?10080:1440} step="any" value={measurement} onChange={event=>setMeasurement(event.target.value)}/></label>}
    </div>
    <p className="small-note">{mappedSize!==null?`Registered map area: ${mappedSize.toLocaleString(undefined,{maximumFractionDigits:1})} m² after exclusions.`:
      inputs?'No uniquely matched registered map area is available.':'Reading saved map and observations…'}
      {needsArea&&(mappedSize!==null?' You can override this area for the preview.':' Enter the measured area for a capacity estimate.')}
      {pattern&&' Include charging and travel time in a measured duration.'}
    </p>
    {pattern==='systematic'&&<p className="small-note">{progress!==null?`Latest reported pass progress: ${progress}%. `:''}
      {inputs?.history? `Saved mowing reports span ${minutesText(Math.round(evidence.mowingMinutes))} and ${evidence.progressPoints} percentage points of progress for this area.`:
        inputs?'Saved progress history is unavailable.':''}</p>}
    {estimate.status==='needs_pattern'&&<p>Choose the mowing pattern to estimate operating time.</p>}
    {estimate.status==='needs_area'&&<p>Enter a positive area in square metres.</p>}
    {estimate.status==='invalid_passes'&&<p>Enter a whole number from 1 to 14 for passes per week.</p>}
    {estimate.status==='invalid_measurement'&&<p>Enter measured minutes within the allowed range.</p>}
    {estimate.status==='needs_measurement'&&<p>{pattern==='systematic'?'There is insufficient saved progress for a full-pass estimate. Enter a measured full-pass time.':'No published capacity is available for this model. Enter measured daily operating time.'}</p>}
    {estimate.status==='ready'&&<>
      <p><strong>{minutesText(estimate.weeklyMinutes)} per week</strong> · {minutesText(estimate.operatingMinutes)} {pattern==='systematic'?'per full pass':'per day'}.
        {estimate.remainingMinutes!==null&&` About ${minutesText(estimate.remainingMinutes)} remain on the reported pass.`}</p>
      <p className="small-note">{estimate.basis==='observed'?'Extrapolated from recorded progress with a typical charging allowance.':estimate.basis==='capacity'?
        'Scaled by area against the published daily operating allowance at rated irregular capacity.':'Based on the measured operating time you entered.'} Actual pass time can vary.</p>
    </>}
    <fieldset className="schedule-task"><legend>Available time in the mower’s local clock</legend>
      <div className="editor-fields">
        <label>Available from<input type="time" value={from} onChange={event=>setFrom(event.target.value)}/></label>
        <label>Available until<input type="time" value={through} onChange={event=>setThrough(event.target.value)}/></label>
      </div>
      <div className="weekday-options">{WEEKDAYS.map(day=><label key={day}><input type="checkbox" aria-label={`Available ${day}`} checked={days.includes(day)} onChange={event=>setDays(values=>event.target.checked?[...values,day]:values.filter(value=>value!==day))}/>{day.slice(0,3)}</label>)}</div>
    </fieldset>
    {suggestion?.status==='needs_availability'&&<p>Select days and distinct start and end times.</p>}
    {suggestion?.status==='invalid_draft'&&<p>Correct invalid times in the schedule draft before adding windows.</p>}
    {suggestion?.status==='calendar_unavailable'&&<p>The reported weekly calendar is unavailable for checking conflicts. Refresh mower data before adding windows.</p>}
    {suggestion?.status==='ready'&&<>
      <p>{minutesText(suggestion.scheduledMinutes)} per week already in this draft.
        {suggestion.overlapMinutes>0&&` ${minutesText(suggestion.overlapMinutes)} shared with another reported window are excluded.`}
        {suggestion.addedMinutes>0&&` Preview adds ${minutesText(suggestion.addedMinutes)}.`}
        {suggestion.missingMinutes>0&&` ${minutesText(suggestion.missingMinutes)} still need a slot.`}</p>
      {suggestion.additions.length>0&&<ul className="condition-list" aria-label="Suggested schedule windows">{suggestion.additions.map(window=><li key={`${window.start}-${window.duration}`}>
        {WEEKDAYS.filter(day=>window[day]).map(day=>day.slice(0,3)).join(', ')} · {clock(window.start)}–{clock(window.start+window.duration)}{window.start+window.duration>=1440?' (+1 day)':''}
      </li>)}</ul>}
      <button type="button" className="button secondary" disabled={busy||!suggestion.additions.length} onClick={()=>{onAdd(suggestion.additions);setAdded(suggestion.additions.length)}}>Add suggested windows to draft</button>
    </>}
    {added>0&&<p role="status">Added {added} {added===1?'window':'windows'} to the local draft. Review it below and save when ready.</p>}
  </div>
}
