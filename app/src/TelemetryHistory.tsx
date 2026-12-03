import {useEffect,useState} from 'react'
import {api} from './api'
import {eposStateLabels} from './eposLabels'
import {useDisplay} from './preferenceContext'
import {chartRuns} from './telemetryChart'
import type {ChartClock,ChartSeries,ChartView,HistoryChartData,OnboardSampling} from './telemetryChart'
import type {Workspace} from './types'
import './telemetry.css'
import {NativeRunQuality} from './NativeRunQuality'

const clockNames:Record<ChartClock,string> = {
  pc_receipt:'PC observation receipt', getter_receipt:'PC getter receipt',
  native_elapsed:'Elapsed native time in this file window', record_order:'Record order in this file',
  boot_elapsed:'Elapsed in this boot window', boot_record_order:'Record order in this boot window',
}
const viewNotes:Record<ChartView,string> = {
  battery:'Saved battery reports use PC receipt time. Limited points show older, repeated or offline reports.',
  nearby:'Each measurement uses its own getter receipt. Reported position accuracy describes the mowerâ€™s estimate.',
  epos:'Each point is a separate nearby capture. The charts use getter receipt times and show the GPS receiver fix time when available.',
  collector:'One verified file at a time. Lines require consecutive records and ordered native ticks.',
  onboard:'One boot at a time. Dashed markers show unreceived sequences. The reading inspector shows boot ticks and first PC receipts separately.',
  native_logs:'Saved onboard readings delivered over authenticated Wi-Fi, joined by native boot and cycle counters. Gaps and clock resets break the lines. Native ticks and PC receipt dates use separate clocks.',
}
const qualityNames={recorded:'Recorded',limited:'Limited evidence',missing:'Unavailable'}
const digits=(value:number)=>value.toLocaleString(undefined,{maximumFractionDigits:2})

function SeriesPlot({series,clock}:{series:ChartSeries;clock:ChartClock}) {
  const display=useDisplay(),{points,states}=series
  const [inspected,setInspected]=useState(points.length-1)
  const activeIndex=Math.min(inspected,points.length-1), active=points[activeIndex]
  const values=points.flatMap(point=>point.value===null?[]:[point.value])
  if (!active || !values.length) return <p>No saved readings for {series.label.toLowerCase()}{points.length?` (${points.length} unavailable)`:''}.</p>
  const minX=Math.min(...points.map(point=>point.x)),maxX=Math.max(...points.map(point=>point.x))
  const low=Math.min(...values),high=Math.max(...values),pad=Math.max(Math.abs(low)*.05,.5)
  const minY=series.unit==='%'?0:low===high?low-pad:low
  const maxY=series.unit==='%'?100:low===high?high+pad:high
  const left=states?238:58, right=698
  const x=(time:number)=>minX===maxX?(left+right)/2:left+(right-left)*(time-minX)/(maxX-minX)
  const ticks=states?[...new Set(values)].sort((a,b)=>a-b):[minY,(minY+maxY)/2,maxY]
  const y=(value:number)=>states
    ?ticks.length===1?101:178-154*ticks.indexOf(value)/(ticks.length-1)
    :178-154*(value-minY)/(maxY-minY)
  const formatX=(value:number)=>clock==='native_elapsed'||clock==='boot_elapsed'?`${digits(value/1000)} s`:
    clock==='record_order'||clock==='boot_record_order'?
    `Record ${value}`:display.date(new Date(value).toISOString())
  const pcTime=clock==='pc_receipt'||clock==='getter_receipt'
  const unit=series.unit==='%'||series.unit==='Â°'?series.unit:` ${series.unit}`
  const runs=states?[]:chartRuns(points)
  const stateName=(value:number)=>eposStateLabels[series.key]?.[states?.[value]??'']??'Unrecognized'
  return <div className="telemetry-plot">
    <svg viewBox="0 0 720 201" role="img" aria-label={`${series.label} chart`}>
      <desc>{series.label}{states?' categories':` in ${series.unit}`}. {clockNames[clock]}. Gaps separate readings with limited timing or missing data.</desc>
      {ticks.map(tick=>{
        const name=states?stateName(tick):digits(tick)
        const shortName=name.length>23?`${name.slice(0,22)}â€¦`:name
        return <g key={tick} className="telemetry-grid">
          <line x1={left} y1={y(tick)} x2={right} y2={y(tick)}/>
          <text x={left-6} y={y(tick)+4} textAnchor="end">{shortName}{shortName!==name&&<title>{name}</title>}</text>
        </g>
      })}
      {points.map((point,index)=>{
        const missing=point.missing_sequences_before
        if (!missing) return null
        const gapX=x(index===0?point.x:(points[index-1].x+point.x)/2)
        return <line key={index} data-sequence-gap={missing} className="telemetry-sequence-gap"
          x1={gapX} x2={gapX} y1={17} y2={186} vectorEffect="non-scaling-stroke">
          <title>{missing} unreceived {missing==='1'?'sequence':'sequences'} before sequence {point.sequence}</title>
        </line>
      })}
      <line className="telemetry-cursor" x1={x(active.x)} x2={x(active.x)} y1={17} y2={186}/>
      {runs.map(run=><polyline key={run[0]} className="telemetry-run"
        points={run.map(index=>`${x(points[index].x)},${y(points[index].value!)}`).join(' ')}/>)}
      {points.map((point,index)=>point.value!==null && <circle key={index} className={`telemetry-point ${point.quality}`}
        cx={x(point.x)} cy={y(point.value)} r={index===activeIndex?5:3.2}/>)}
    </svg>
    <div className="telemetry-axis"><span>{formatX(minX)}</span><span>{clockNames[clock]}</span>{minX!==maxX&&<span>{formatX(maxX)}</span>}</div>
    <p className="small-note">{series.label}{states?'':` (${series.unit})`} Â· {values.length} readings Â· {points.filter(point=>point.quality==='limited').length} limited Â· {points.length-values.length} unavailable</p>
    <label className="telemetry-inspect">Inspect reading <span>{activeIndex+1} of {points.length}</span>
      <input type="range" min={0} max={points.length-1} value={activeIndex} disabled={points.length===1}
        aria-valuetext={`${activeIndex+1} of ${points.length}`} onChange={event=>setInspected(event.target.valueAsNumber)}/>
    </label>
    <dl className="definition-list" aria-label="Selected reading">
      <dt>Time or record</dt><dd>{pcTime?new Date(active.x).toISOString():formatX(active.x)}</dd>
      <dt>{series.label}</dt><dd>{active.value===null?'Unavailable':states?stateName(active.value):`${digits(active.value)}${unit}`}</dd>
      <dt>Evidence</dt><dd>{qualityNames[active.quality]}. {active.detail}</dd>
      {active.source_time_ms!==undefined && <><dt>Mower status time</dt><dd>{active.source_time_ms===null?'Unknown':new Date(active.source_time_ms).toISOString()}</dd></>}
      {active.receiver_fix_time_ms!==undefined && <><dt>Receiver fix time (UTC)</dt><dd>{active.receiver_fix_time_ms===null?'Unavailable':new Date(active.receiver_fix_time_ms).toISOString()}</dd></>}
      {active.raw_time_ms!==undefined && <><dt>Native tick</dt><dd>{active.raw_time_ms===null?'Unknown':`${digits(active.raw_time_ms)} ms`}</dd></>}
      {active.sequence!==undefined && <><dt>Boot sequence</dt><dd>{active.sequence}</dd></>}
      {active.boot_tick_ms!==undefined && <><dt>Boot tick</dt><dd>{active.boot_tick_ms} ms</dd></>}
      {active.first_received_at && <><dt>First PC receipt (UTC)</dt><dd>{active.first_received_at}</dd></>}
      {active.missing_sequences_before && <><dt>Unreceived sequences before this reading</dt><dd>{active.missing_sequences_before}</dd></>}
    </dl>
  </div>
}

function BootSampling({sampling:s}:{sampling:OnboardSampling}) {
  const interval=(value:number|null)=>value===null?'Unavailable':`${digits(value)} ms`
  const pauseSeconds=digits(s.pause_threshold_ms/1000)
  return <section className="telemetry-sampling" aria-label="Onboard sampling summary">
    <h4>Sampling in this boot window</h4>
    <p className="small-note">Cadence uses consecutive sequences with advancing boot ticks up to {pauseSeconds} s apart. Map data quality is checked separately.</p>
    <dl className="definition-list">
      <dt>Intervals used</dt><dd>{s.cadence_pairs} of {s.adjacent_pairs} pairs</dd>
      <dt>Median interval</dt><dd>{interval(s.median_interval_ms)}</dd>
      <dt>Slowest interval</dt><dd>{interval(s.slowest_interval_ms)}</dd>
      <dt>Longest continuous stretch</dt><dd>{interval(s.longest_run_ms)}</dd>
      <dt>Unreceived sequences between readings</dt><dd>{s.unreceived_sequences} in {s.sequence_gaps} {s.sequence_gaps===1?'gap':'gaps'}</dd>
      <dt>Clock breaks in consecutive readings</dt><dd>{s.clock_breaks}</dd>
      <dt>Pauses over {pauseSeconds} s in consecutive readings</dt><dd>{s.pause_count}{s.longest_pause_ms!==null&&` Â· longest ${s.longest_pause_ms} ms`}</dd>
    </dl>
  </section>
}

export default function TelemetryHistory({workspace:w}:{workspace:Workspace}) {
  const display=useDisplay(),source=w.snapshot.source,mowerId=w.snapshot.mower.id
  const [view,setView]=useState<ChartView>('battery'),[channel,setChannel]=useState(''),[selection,setSelection]=useState('')
  const [data,setData]=useState<HistoryChartData|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(true)
  const [refresh,setRefresh]=useState(0)
  const records=view==='battery'?w.recording.count:0
  useEffect(()=>{
    let active=true
    const query=new URLSearchParams({expected_source:source,expected_mower_id:mowerId,view})
    if (view==='collector' && selection) query.set('file_sha256',selection)
    if ((view==='onboard'||view==='native_logs') && selection) query.set('boot_session',selection)
    api<HistoryChartData>(`telemetry-history?${query}`).then(result=>{
      const selectedArchive=view==='onboard'||view==='native_logs'?result.boot_session:result.file_sha256
      if (result.source!==source || result.mower_id!==mowerId || result.view!==view || (selection && selectedArchive!==selection)) {
        throw new Error('The selected mower or telemetry source changed. Reload the chart.')
      }
      if (active) {setData(result);setError('')}
    }).catch(failure=>{
      if (active) {setData(null);setError(failure instanceof Error?failure.message:'Could not load saved measurements.')}
    }).finally(()=>{if (active) setBusy(false)})
    return ()=>{active=false}
  },[source,mowerId,view,selection,refresh,records])
  const selected=data?.series.find(series=>series.key===channel)??data?.series[0]
  const bootInfo=data?.boot_info
  return <section className="panel telemetry-history" aria-label="Sensor and health charts">
    <div className="panel-heading">
      <div><span className="eyebrow">{source==='demo'?'EXAMPLE DATA':'SAVED MEASUREMENTS'}</span><h3>Sensor and health charts</h3></div>
      <button className="button secondary" disabled={busy} onClick={()=>{setBusy(true);setRefresh(n=>n+1)}}>Refresh saved chart</button>
    </div>
    <div className="editor-fields">
      <label>Telemetry source<select aria-label="Telemetry source" value={view} onChange={event=>{
        setView(event.target.value as ChartView);setSelection('');setChannel('');setData(null);setError('');setBusy(true)
      }}>
        <option value="battery">{source==='demo'?'Example battery':'Cloud battery'}</option>
        {source==='cloud'&&<><option value="nearby">Nearby sensor captures</option><option value="epos">EPOS positioning and corrections</option><option value="collector">Wi-Fi collector file</option>
          <option value="native_logs">Onboard Wi-Fi runs</option><option value="onboard">Portable logger uploads</option></>}
      </select></label>
      {!!data?.files?.length && <label>Saved collector file<select disabled={busy} value={selection||data.file_sha256||''} onChange={event=>{
        setSelection(event.target.value);setBusy(true)
      }}>
        {data.files.map(entry=><option key={entry.sha256} value={entry.sha256}>{display.date(entry.imported_at)} Â· {entry.sample_count} readings Â· {entry.sha256.slice(0,8)}</option>)}
      </select></label>}
      {!!data?.boot_sessions?.length && <label>Saved recording session<select disabled={busy} value={selection||data.boot_session||''} onChange={event=>{
        setSelection(event.target.value);setBusy(true)
      }}>
        {data.boot_sessions.map(entry=><option key={entry.id} value={entry.id}>
          {display.date(entry.last_upload_at)} Â· boot {entry.application_restarts??entry.id.slice(-8)}
        </option>)}
      </select></label>}
      {data && data.series.length>1 && <label>Measurement<select disabled={busy} value={selected?.key} onChange={event=>setChannel(event.target.value)}>
        {data.series.map(series=><option key={series.key} value={series.key}>{series.label}</option>)}
      </select></label>}
    </div>
    <p>{source==='demo'?'Saved examples use their PC receipt times.':viewNotes[view]}</p>
    {error && <p className="notice error" role="alert">{error}</p>}
    {busy && <p role="status">Loading saved measurementsâ€¦</p>}
    {!busy && data && (selected?
      <SeriesPlot key={`${view}:${data.boot_session??data.file_sha256}:${selected.key}:${selected.points.length}:${selected.points.at(-1)?.x}`} series={selected} clock={data.clock}/>:
      <p>{view==='onboard'?'No saved onboard uploads yet.':'No verified measurements are available for this source.'}</p>)}
    {!busy && data?.run_quality && <NativeRunQuality summary={data.run_quality}/>}
    {!busy && data?.boot_sampling && <BootSampling sampling={data.boot_sampling}/>}
    {!busy && data?.delivery && <p className="small-note">{data.delivery.samples_in_window} saved readings from {data.delivery.files_in_window} files in this window.
      {data.delivery.incomplete_samples>0&&` ${data.delivery.incomplete_samples} incomplete readings.`} Receipt dates show when this PC saved the data; absolute sample times are not yet calibrated.</p>}
    {!busy && bootInfo && <p className="small-note">Source reported at least {bootInfo.source_lost_lower_bound} lost {bootInfo.source_lost_lower_bound==='1'?'record':'records'}.
      {' '}{bootInfo.unreceived_tail} unreceived sequence slots follow the last saved record up to the reported next sequence of {bootInfo.source_next_lower_bound}.
      {bootInfo.counter_uncertainty_seen&&' The source marked its counters uncertain.'}
    </p>}
    {data?.truncated && <p className="small-note">Showing the recent archive window.</p>}
  </section>
}
