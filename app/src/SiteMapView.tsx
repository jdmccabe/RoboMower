import {lazy,Suspense,useEffect,useRef,useState} from 'react'
import type {KeyboardEvent, PointerEvent, ReactNode} from 'react'
import {Check, Download, Layers, MapPin, Maximize, Minus, Plus, RefreshCw, X} from 'lucide-react'
import {api} from './api'
import {useDisplay} from './preferenceContext'
import {useGroundNotes} from './useGroundNotes'
import {GroundNotesPanel} from './GroundNotes'
import {useFaultReports} from './useFaultReports'
import {useNativeTelemetry} from './useNativeTelemetry'
import {NativeSensorLayer,NativeSensorPanel} from './NativeSensorPanel'
import {SavedCollectorPanel} from './SavedCollectorPanel'
import {TerrainLayer,TerrainPanel} from './TerrainSurvey'
import {useTerrainSurvey} from './useTerrainSurvey'
import {CuttingCoverageLayer,CuttingCoveragePanel,CuttingAgeLegend,CuttingDateReadout} from './CuttingCoverage'
import type {CoverageView,CoverageReference} from './CuttingCoverage'
import type {PublishedCutComparison} from './CuttingCoverageComparison'
import {useNativeMapLayer} from './useNativeMapLayer'
import {ResumePriorityLayer,ResumePriorityPanel} from './ResumePriorityPanel'
import type {ResumePriority} from './resumePriority'
import {FaultReportLayer,FaultReportPanel} from './FaultReportView'
import {FaultEpisodeLayer,FaultEpisodePanel} from './FaultEpisodeMap'
import {useFaultEpisodeMap} from './useFaultEpisodeMap'
import {SatelliteSearchLayer,SatelliteSearchPanel} from './SatelliteSearchMap'
import {useSatelliteSearchMap} from './useSatelliteSearchMap'
import type {DetourEndpoint,DetourEndpoints} from './DetourPreviewPanel'
import type {DetourPreview} from './detourPreview'
import type {MotionReplayView,ReplayRun} from './DeadReckoningPanel'
import type {ContourPreview} from './contourPreview'
import type {PatternOverlay} from './ContourPreviewPanel'
import type {ResumeApproaches} from './ResumeApproachPanel'
import type {ResumeTravelBudget} from './patternComparison'
import type {CorridorOverlay,GrassCorridor} from './grassCorridor'
import {fitBounds, includePoints, zoomCamera} from './mapGeometry'
import type {Bounds, Camera} from './mapGeometry'
import type {Snapshot,Workspace} from './types'
import type {Action} from './CommandPanel'
import {MapObjects} from './MapObjects'
import {workAreaForObject} from './mapObjectModel'
import {MapLocationPanel,MapMarkerLayer} from './MapLocations'
import {useMapLocations} from './useMapLocations'
import type {LocationMarker} from './locationTypes'
import {locationAge,locationSource} from './locationTypes'
import './site-map.css'

export type MapKind = 'work_area' | 'stay_out' | 'transport_path' | 'connection' | 'other_boundary'
export type MapFeature = {id: string; source_id?:string; label: string; kind: MapKind; shape: 'polygon' | 'polyline'; points: [number, number][]}
export type SiteMapData = {
  status: 'ready'; features: MapFeature[]; bounds: Bounds; counts: Partial<Record<MapKind, number>>;
  downloaded_at: string; source_sha256: string; geometry_count: number; point_count: number;
}
type MapResponse = SiteMapData | {status: 'not_downloaded' | 'not_connected' | 'profile_refresh_required'}
const labels: Record<MapKind, string> = {
  work_area: 'Work areas', stay_out: 'Stay-out zones', transport_path: 'Transport paths',
  connection: 'Other connections', other_boundary: 'Other boundaries',
}
const kinds: MapKind[] = ['work_area', 'stay_out', 'transport_path', 'connection', 'other_boundary']
const allLayers = Object.fromEntries(kinds.map(k => [k, true])) as Record<MapKind, boolean>
const errorText = (error: unknown) => error instanceof Error ? error.message : 'Map download failed.'
const ContourPreviewPanel=lazy(()=>import('./ContourPreviewPanel').then(module=>({default:module.ContourPreviewPanel})))
const ContourLayer=lazy(()=>import('./ContourPreviewPanel').then(module=>({default:module.ContourLayer})))
const ResumeApproachPanel=lazy(()=>import('./ResumeApproachPanel').then(module=>({default:module.ResumeApproachPanel})))
const ResumeApproachLayer=lazy(()=>import('./ResumeApproachPanel').then(module=>({default:module.ResumeApproachLayer})))
const GrassCorridorPanel=lazy(()=>import('./GrassCorridorPanel').then(module=>({default:module.GrassCorridorPanel})))
const GrassCorridorLayer=lazy(()=>import('./GrassCorridorPanel').then(module=>({default:module.GrassCorridorLayer})))
const CuttingCoverageComparison=lazy(()=>import('./CuttingCoverageComparison').then(module=>({default:module.CuttingCoverageComparison})))
const CutComparisonLayer=lazy(()=>import('./CuttingCoverageComparison').then(module=>({default:module.CutComparisonLayer})))
const DetourPreviewPanel=lazy(()=>import('./DetourPreviewPanel').then(module=>({default:module.DetourPreviewPanel})))
const DetourPreviewLayer=lazy(()=>import('./DetourPreviewPanel').then(module=>({default:module.DetourPreviewLayer})))
const DeadReckoningPanel=lazy(()=>import('./DeadReckoningPanel').then(module=>({default:module.DeadReckoningPanel})))
const DeadReckoningLayer=lazy(()=>import('./DeadReckoningPanel').then(module=>({default:module.DeadReckoningLayer})))

function featureBounds(feature: MapFeature): Bounds {
  return feature.points.reduce<Bounds>((b, [x,y]) => [Math.min(b[0],x),Math.min(b[1],y),Math.max(b[2],x),Math.max(b[3],y)], [Infinity,Infinity,-Infinity,-Infinity])
}

function MapCanvas({map, snapshot,compact,showTerrain,showCoverage,showNativeTelemetry,showLawnPlanning,mapRefreshing,phone,
  dashboard,workspace,act,busy,extraTools,initialLayer,initialToolsOpen}: {
  map: SiteMapData; snapshot:Snapshot; compact:boolean; showTerrain:boolean; showCoverage:boolean; showNativeTelemetry:boolean;
  showLawnPlanning:boolean; mapRefreshing:boolean; phone:boolean;
  dashboard:boolean;workspace?:Workspace;act?:Action;busy:boolean;extraTools?:ReactNode;initialLayer?:string;initialToolsOpen:boolean;
}) {
  const areas=snapshot.work_areas
  const [showIncidents,setShowIncidents]=useState(!dashboard||initialLayer==='incidents'||initialLayer==='terrain')
  const positions=useMapLocations(snapshot.mower.id,map.source_sha256)
  const notes=useGroundNotes(snapshot.mower.id,map.source_sha256,map.bounds)
  const telemetry=useNativeTelemetry(snapshot.mower.id,map.source_sha256,showNativeTelemetry)
  const faults=useFaultReports(snapshot.mower.id,map.source_sha256,showIncidents,positions.data?.captured_at??null)
  const terrain=useTerrainSurvey(snapshot.mower.id,map.source_sha256,showTerrain,telemetry.data?.capture_count??0,positions.data?.captured_at??null,
    !dashboard||initialLayer==='terrain')
  const replayRegistration=positions.data?.captured_at??null
  const headingRevision=terrain.current && terrain.data?.direction_ready ? terrain.data.calibration?.revision??null : null
  const motion=useNativeMapLayer<MotionReplayView,never>('motion-replay-windows',snapshot.mower.id,map.source_sha256,
    showTerrain&&headingRevision!==null,telemetry.data?.capture_count??0,replayRegistration,
    headingRevision?new URLSearchParams({expected_revision:headingRevision}).toString():'')
  const satelliteSearches=useSatelliteSearchMap(snapshot.mower.id,map.source_sha256,showIncidents,
    telemetry.data?.capture_count??0,positions.data?.captured_at??null)
  const faultEpisodes=useFaultEpisodeMap(snapshot.mower.id,map.source_sha256,showIncidents,
    telemetry.data?.capture_count??0,positions.data?.captured_at??null)
  const coverage=useNativeMapLayer<CoverageView,CoverageReference>('coverage',snapshot.mower.id,map.source_sha256,
    showCoverage,telemetry.data?.capture_count??0,positions.data?.captured_at??null,'',!dashboard||initialLayer==='coverage')
  const noteMarkers:LocationMarker[]=notes.visible.map(n=>({id:`note:${n.id}`,label:n.text,point:n.point,available:true,source:'ground_note',read_at:n.updated_at,accuracy_mm:null,radius_mm:n.radius_mm,stale:n.expired,note:n.text}))
  if(notes.draft.point)noteMarkers.push({id:'note-draft',label:'Unsaved ground note',point:notes.draft.point,available:true,source:'ground_note',read_at:null,accuracy_mm:null,radius_mm:notes.draft.radius_mm,stale:false,note:'Unsaved'})
  const [showCloud,setShowCloud]=useState(false)
  const [showLastRtk,setShowLastRtk]=useState(false)
  const [toolsOpen,setToolsOpen]=useState(initialToolsOpen)
  type ToolSection='terrain'|'positions'|'coverage'|'sensors'
  const [toolsTarget,setToolsTarget]=useState<{section:ToolSection}|null>(null)
  const terrainTools=useRef<HTMLDivElement>(null),positionTools=useRef<HTMLDivElement>(null)
  const coverageTools=useRef<HTMLDivElement>(null),sensorTools=useRef<HTMLDivElement>(null)
  function openTools(target:ToolSection){setToolsOpen(true);setToolsTarget({section:target})}
  useEffect(()=>{
    if(!toolsOpen||!toolsTarget)return
    const target={terrain:terrainTools,positions:positionTools,coverage:coverageTools,sensors:sensorTools}[toolsTarget.section].current
    target?.scrollIntoView({block:'start',behavior:'instant'})
    target?.focus({preventScroll:true})
  },[toolsOpen,toolsTarget])
  const markers=positions.data?.status==='map_changed'?[]:positions.data?.markers??[]
  const [camera, setCamera] = useState(() => fitBounds(map.bounds))
  const [layers, setLayers] = useState(allLayers)
  const [selected, setSelected] = useState<string | null>(null)
  const [objectStates,setObjectStates]=useState<Record<string,boolean>>({})
  const [contourResult, setContourResult] = useState<{areaId:string; preview:ContourPreview; overlay:PatternOverlay;
    resumeScope?:{plan:ResumePriority;registration:string}} | null>(null)
  const [approachState,setApproachState]=useState<{scope:ContourPreview;origin:[number,number]|null;
    picking:boolean;routes:ResumeApproaches|null;budget:ResumeTravelBudget|null}|null>(null)
  const [corridorResult,setCorridorResult]=useState<{pathId:string;stations:string;registration:string;draft:GrassCorridor;overlay:CorridorOverlay}|null>(null)
  const [resumeResult, setResumeResult] = useState<{areaId:string; history:CoverageView; plan:ResumePriority} | null>(null)
  const [cutComparison,setCutComparison]=useState<{history:CoverageView;data:PublishedCutComparison;shown:boolean}|null>(null)
  const [detourEndpoints,setDetourEndpoints]=useState<DetourEndpoints>({start:null,finish:null})
  const [detourPick,setDetourPick]=useState<DetourEndpoint|null>(null)
  const [detourResult,setDetourResult]=useState<{areaId:string;evidence:typeof satelliteSearches.data;dates:string;
    terrainEvidence:typeof terrain.data;faultEvidence:typeof faults.data;faultFilters:string;
    episodeEvidence:typeof faultEpisodes.data;episodeFilters:string;preview:DetourPreview}|null>(null)
  const [replayResult,setReplayResult]=useState<{areaId:string;anchor:[number,number]|null;registration:string|null;
    motion:MotionReplayView|null;run:ReplayRun}|null>(null)
  const [showNames, setShowNames] = useState(true)
  const svg = useRef<SVGSVGElement>(null)
  const canvasWrap=useRef<HTMLDivElement>(null)
  const drag = useRef<{x: number; y: number; camera: Camera; matrix: DOMMatrix; moved: boolean; featureId?: string | null} | null>(null)
  const wasDragged = useRef(false)
  const selectedFeature = map.features.find(f => f.id === selected)
  const matchingArea = selectedFeature && workAreaForObject(selectedFeature,map.features,areas)
  const areaFeatures = map.features.filter(f => f.kind === 'work_area')
  const transportPaths=map.features.filter(f=>f.kind==='transport_path' && f.shape==='polyline')
  const corridorPath=transportPaths.find(path=>path.id===selected)??null
  const previewArea = selectedFeature?.kind === 'work_area' ? selectedFeature : null
  const resume = !coverage.busy && resumeResult && resumeResult.areaId===previewArea?.id &&
    resumeResult.history===coverage.data ? resumeResult.plan : null
  const previewReady = positions.data?.mower_id === snapshot.mower.id && positions.data?.map_sha256 === map.source_sha256
    && positions.data?.calibration?.frame === 'native_east_north_mm_matches_export' && positions.data.status !== 'map_changed'
  const installationPoints=markers.flatMap(marker=>marker.point && marker.available &&
    (marker.id==='charging_station'||marker.id==='epos_reference')?[marker.point]:[])
  const stationKey=JSON.stringify(installationPoints)
  const mapRegistration=previewReady && !mapRefreshing && !positions.busy ? positions.data?.captured_at??null : null
  const comparisonHistory=showCoverage && mapRegistration && !coverage.busy && coverage.data?.status==='ready' &&
    coverage.data.registration_read_at===mapRegistration && coverage.data.calibration ? coverage.data : null
  const currentComparison=cutComparison && cutComparison.history===comparisonHistory?cutComparison:null
  const comparisonShown=currentComparison?.shown===true
  const resumeRegistration=coverage.data?.registration_read_at===mapRegistration ? mapRegistration : null
  const contourScope=contourResult?.resumeScope
  const contours=contourResult && contourResult.areaId===previewArea?.id && (showLawnPlanning ||
    resume && resumeRegistration && contourScope?.plan===resume && contourScope.registration===resumeRegistration)
    ? contourResult.preview : null
  const resumeComparison=showCoverage && contours?.comparison?.status==='ready' && contours.comparison.resume?.status==='ready'
    ? contours.comparison.resume : null
  const approach=resumeComparison && approachState?.scope===contours ? approachState : null
  const budget=approach?.picking?null:approach?.budget??null
  const requestedOverlay=contourResult?.overlay??'contours'
  const budgetStart=requestedOverlay==='contours-budget'?budget?.contours.best:
    requestedOverlay==='stripes-budget'?budget?.stripes.best:null
  const contourOverlay=requestedOverlay.endsWith('-budget') && !budgetStart ?
    requestedOverlay.startsWith('stripes')?'stripes':'contours' : requestedOverlay
  const corridor=mapRegistration && corridorResult && corridorResult.pathId===corridorPath?.id &&
    corridorResult.registration===mapRegistration && corridorResult.stations===stationKey ? corridorResult.draft : null
  const detourRegistered=previewReady && !mapRefreshing && !positions.busy && positions.data?.calibration?.geographic_verified===true
  const searchEvidence=satelliteSearches.data
  const detourEvidenceReady=detourRegistered && !satelliteSearches.invalidRange && !satelliteSearches.busy && searchEvidence?.status==='ready'
    && searchEvidence.registration_read_at===positions.data?.captured_at && (!searchEvidence.travel || satelliteSearches.travelReady)
  const detourDates=`${satelliteSearches.from}/${satelliteSearches.to}`
  const terrainEvidence=detourRegistered && terrain.current ? terrain.data : null
  const routeTerrain=terrainEvidence?.calibration ? {cells:terrainEvidence.cells,cellSizeMm:terrainEvidence.cell_size_mm,
    referenceDeg:terrainEvidence.calibration.reference_deg,checkErrorDeg:terrainEvidence.calibration.check_error_deg,
    directionReady:terrainEvidence.direction_ready===true} : null
  const routeFaults=detourRegistered?faults.routeInput:null
  const routeEpisodes=detourRegistered?faultEpisodes.routeInput:null
  const detour=detourEvidenceReady && detourResult && detourResult.areaId===previewArea?.id &&
    detourResult.evidence===searchEvidence && detourResult.dates===detourDates &&
    (!detourResult.faultEvidence || routeFaults && detourResult.faultEvidence===faults.data && detourResult.faultFilters===faults.routeFilterKey) &&
    (!detourResult.episodeEvidence || routeEpisodes && detourResult.episodeEvidence===faultEpisodes.data &&
      detourResult.episodeFilters===faultEpisodes.routeFilterKey) &&
    (!detourResult.terrainEvidence || detourResult.terrainEvidence===terrainEvidence) ? detourResult.preview : null
  const savedMotion=detourRegistered && headingRevision!==null && !motion.busy && motion.data?.status==='ready' &&
    motion.data.registration_read_at===replayRegistration && motion.data.calibration_revision===headingRevision ? motion.data : null
  const replay=detourRegistered && replayResult && replayResult.areaId===previewArea?.id && replayResult.registration===replayRegistration &&
    (replayResult.run.source==='saved' ? savedMotion && replayResult.motion===savedMotion : replayResult.anchor===detourEndpoints.start)
    ? replayResult.run : null
  const baseExtent = Math.max(map.bounds[2] - map.bounds[0], map.bounds[3] - map.bounds[1], 1)
  const step = baseExtent / 20

  useEffect(()=>{
    const element=canvasWrap.current
    if(!element)return
    const wheel=(event:WheelEvent)=>{
      event.preventDefault()
      if(drag.current||event.deltaY===0)return
      const matrix=svg.current?.getScreenCTM()?.inverse()
      if(!matrix)return
      const point=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix)
      const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?element.clientHeight:1)
      const factor=Math.exp(Math.max(-1,Math.min(1,delta*.002)))
      setCamera(c=>{
        const next=zoomCamera(c,factor,[point.x,point.y])
        return next.width<baseExtent/200||next.width>baseExtent*8?c:next
      })
    }
    element.addEventListener('wheel',wheel,{passive:false})
    return()=>element.removeEventListener('wheel',wheel)
  },[baseExtent])

  function pointerDown(event: PointerEvent<SVGSVGElement>) {
    if (event.button !== 0) return
    const matrix = svg.current?.getScreenCTM()?.inverse()
    if (!matrix) return
    const featureId = event.target instanceof Element ? event.target.closest('[data-map-id]')?.getAttribute('data-map-id') : null
    drag.current = {x: event.clientX, y: event.clientY, camera, matrix, moved: false, featureId}
    wasDragged.current = false
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  function pointerMove(event: PointerEvent<SVGSVGElement>) {
    const start = drag.current
    if (!start) return
    const distance = Math.hypot(event.clientX - start.x, event.clientY - start.y)
    if (distance < 3 && !start.moved) return
    start.moved = true
    wasDragged.current = true
    const a = new DOMPoint(start.x, start.y).matrixTransform(start.matrix)
    const b = new DOMPoint(event.clientX, event.clientY).matrixTransform(start.matrix)
    setCamera({...start.camera, x: start.camera.x - b.x + a.x, y: start.camera.y - b.y + a.y})
  }
  function finishDrag(event: PointerEvent<SVGSVGElement>) {
    const start = drag.current
    drag.current = null
    if(event.type==='pointerup'&&start&&!start.moved&&notes.placing){const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(start.matrix);notes.pick([p.x,p.y]);setDetourPick(null);wasDragged.current=true}
    else if (event.type==='pointerup' && start && !start.moved && approach?.picking) {
      const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(start.matrix)
      setApproachState({...approach,origin:[Math.round(p.x),Math.round(p.y)],picking:false,routes:null,budget:null})
      wasDragged.current=true
    }
    else if(event.type==='pointerup' && start && !start.moved && detourPick && detourRegistered && previewArea && showTerrain) {
      const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(start.matrix)
      setDetourEndpoints(points=>({...points,[detourPick]:[Math.round(p.x),Math.round(p.y)]}))
      setDetourPick(null)
      setDetourResult(null)
      wasDragged.current=true
    }
    else if (event.type === 'pointerup' && start && !start.moved && start.featureId) selectFeature(start.featureId)
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
  }
  function zoom(factor: number) {
    setCamera(c => {
      const next = zoomCamera(c, factor)
      return next.width < baseExtent / 200 || next.width > baseExtent * 8 ? c : next
    })
  }
  function selectFeature(id: string | null) {
    if (id !== selected) {
      setContourResult(null);setResumeResult(null);setApproachState(null)
      setCorridorResult(null)
      setDetourEndpoints({start:null,finish:null});setDetourResult(null);setDetourPick(null)
      setReplayResult(null)
    }
    setSelected(id)
  }

  function inspect(feature: MapFeature, focus = false) {
    selectFeature(feature.id)
    if (focus) {setLayers(l => ({...l, [feature.kind]: true})); setCamera(fitBounds(featureBounds(feature)))}
  }
  function locate(marker:LocationMarker) {
    if(!compact&&marker.id.startsWith('note:')){const found=notes.entries.find(n=>`note:${n.id}`===marker.id);if(found)notes.edit(found)}
    if(marker.point)setCamera(c=>({...c,x:marker.point![0]-c.width/2,y:marker.point![1]-c.height/2}))
  }
  function fitPositions(){setCamera(fitBounds(includePoints(map.bounds,markers.filter(m=>m.available&&m.point&&['mower','charging_station','epos_reference'].includes(m.id)).map(m=>m.point!))))}
  function fitFaults(){setCamera(fitBounds(includePoints(map.bounds,faults.located.map(r=>r.point!))))}

  const planningControls=<>
    {showLawnPlanning && <section className="contour-preview-panel" aria-label="Contour fill preview">
      <h4>Contour fill preview</h4>
      {previewReady ? <>
        <label>Work area for contour preview<select value={previewArea?.id ?? ''} onChange={e => {
          const area = areaFeatures.find(feature => feature.id === e.target.value)
          if (area) inspect(area, true)
          else selectFeature(null)
        }}>
          <option value="">Select a work area</option>
          {areaFeatures.map(feature => <option key={feature.id} value={feature.id}>{feature.label || feature.id}</option>)}
        </select></label>
        {previewArea && <Suspense fallback={<p>Loading contour tools…</p>}>
          <ContourPreviewPanel key={previewArea.id} area={previewArea} features={map.features} preview={contours}
            overlay={contourOverlay} onOverlay={overlay=>setContourResult(current=>current && {...current,overlay})}
            onPreview={preview => setContourResult(preview ? {areaId:previewArea.id, preview, overlay:'contours'} : null)}/>
        </Suspense>}
      </> : <p>Read nearby installation positions to verify the scale of this EPOS map.</p>}
    </section>}
    {showLawnPlanning && <Suspense fallback={<p className="contour-preview-panel">Loading corridor tools…</p>}><GrassCorridorPanel
      key={`${corridorPath?.id??'no-path'}:${stationKey}:${mapRegistration??'unregistered'}`} path={corridorPath}
      paths={transportPaths} features={map.features} mapSha={map.source_sha256} registeredAt={mapRegistration}
      installationPoints={installationPoints} draft={corridor} overlay={corridorResult?.overlay??'forward'} onPath={id=>{
        const path=transportPaths.find(feature=>feature.id===id)
        if (path) inspect(path,true)
        else selectFeature(null)
      }} onDraft={draft=>{
        const overlay=draft?.coverage?.status==='ready' && !draft.coverage.forward && draft.coverage.stripes?'stripes':'forward'
        setCorridorResult(draft && corridorPath && mapRegistration ? {pathId:corridorPath.id,stations:stationKey,registration:mapRegistration,draft,overlay} : null)
        if (draft) setCamera(fitBounds(includePoints([Infinity,Infinity,-Infinity,-Infinity],draft.boundary)))
      }} onOverlay={overlay=>{
        setCorridorResult(result=>result?.draft===corridor?{...result,overlay}:result)
      }}/></Suspense>}
    {showCoverage && <ResumePriorityPanel key={previewArea?.id??'no-area'} area={previewArea} areas={areaFeatures}
      features={map.features} history={coverage.data} sourceBusy={coverage.busy} plan={resume}
      onArea={id=>{
        const area = areaFeatures.find(feature=>feature.id===id)
        if (area) inspect(area,true)
        else selectFeature(null)
      }}
      onPlan={plan=>setResumeResult(plan && previewArea && coverage.data ? {areaId:previewArea.id,history:coverage.data,plan} : null)}
      onFocus={bounds=>{setCamera(fitBounds(bounds));svg.current?.scrollIntoView({block:'center',behavior:'instant'})}}/>}
    {showCoverage && resume && previewArea && <section className="contour-preview-panel" aria-label="Resume pattern comparison">
      <h4>Resume pattern comparison</h4>
      {!resume.olderMm2 ? <p>No older recorded cuts in this work area.</p> : resumeRegistration ?
        <Suspense fallback={<p>Loading pattern tools…</p>}>
          <ContourPreviewPanel key={`${previewArea.id}:${resumeRegistration}`} area={previewArea} features={map.features}
            resume={resume} preview={contours} overlay={contourOverlay} budget={budget}
            onOverlay={overlay=>setContourResult(current=>current && {...current,overlay})}
            onPreview={preview=>{
              setApproachState(null)
              setContourResult(preview ? {areaId:previewArea.id,preview,overlay:'contours',
                resumeScope:{plan:resume,registration:resumeRegistration}} : null)
            }}/>
        </Suspense> : <p>Refresh the last-cut map for the current registration.</p>}
    </section>}
    {resumeComparison && resume && previewArea && contours?.forward && contours.comparison?.status==='ready' && <Suspense fallback={<p>Loading approach tools…</p>}>
      <ResumeApproachPanel area={previewArea} features={map.features} offset={contours.forward.origin} comparison={resumeComparison}
        plan={resume} runs={{contours:contours.forward.runs.map(run=>run.motion),stripes:contours.comparison.stripeMotion}} budget={budget}
        origin={approach?.origin??null} picking={approach?.picking??false} approaches={approach?.picking?null:approach?.routes??null}
        onPick={picking=>{
          setApproachState({scope:contours,origin:approach?.origin??null,picking,routes:approach?.routes??null,budget:approach?.budget??null})
          if (picking) {
            notes.setPlacing(false)
            svg.current?.scrollIntoView({block:'center',behavior:'instant'})
          }
        }} onClear={()=>setApproachState(null)} onResult={routes=>setApproachState(current=>
          current?.scope===contours && current.origin===approach?.origin ? {...current,routes} : current)}
        onBudget={budget=>setApproachState(current=>
          current?.scope===contours && current.origin===approach?.origin ? {...current,budget} : current)}/>
    </Suspense>}
    {showTerrain && <Suspense fallback={<p className="contour-preview-panel">Loading detour tools…</p>}><DetourPreviewPanel
      key={previewArea?.id??'no-detour-area'} area={previewArea} areas={areaFeatures} features={map.features}
      registered={detourRegistered} evidenceReady={detourEvidenceReady} truncated={searchEvidence?.truncated??false}
      flags={[...satelliteSearches.cells.values()].map(cell=>cell.origin)} cellSizeMm={searchEvidence?.cell_size_mm??2000}
      terrain={routeTerrain} terrainMessage={terrain.busy?'Reading saved terrain…':!terrain.data?.calibration
        ? 'Add measured slope references in Terrain details before using slopes in route previews.' : 'Refresh the steepness map for the registered EPOS map.'}
      faults={routeFaults} faultTruncated={faults.data?.truncated??false}
      faultMessage={faults.busy?'Reading saved fault reports…':faults.invalidRange
        ? 'Choose a valid date range in the fault-report heat map.' : faults.error || 'Refresh saved fault reports for this map registration.'}
      episodes={routeEpisodes} episodeTruncated={faultEpisodes.data?.truncated??false}
      episodeMessage={faultEpisodes.busy?'Reading saved fault episodes…':faultEpisodes.invalidRange
        ? 'Choose a valid UTC date range in Observed fault episodes.' : faultEpisodes.error || 'Refresh saved episodes for this map registration.'}
      endpoints={detourEndpoints} pick={detourPick} preview={detour}
      onArea={id=>{
        const area=areaFeatures.find(feature=>feature.id===id)
        if (area) inspect(area,true)
        else selectFeature(null)
      }} onPick={endpoint=>{
        setDetourPick(endpoint)
        if (endpoint) {
          notes.setPlacing(false)
          svg.current?.scrollIntoView({block:'center',behavior:'instant'})
        }
      }} onPreview={preview=>setDetourResult(preview && previewArea ? {areaId:previewArea.id,evidence:searchEvidence,dates:detourDates,
        terrainEvidence:preview.terrain?terrainEvidence:null,faultEvidence:preview.faults?faults.data:null,
        faultFilters:faults.routeFilterKey,episodeEvidence:preview.episodes?faultEpisodes.data:null,
        episodeFilters:faultEpisodes.routeFilterKey,preview} : null)}/></Suspense>}
  </>
  const observationControls=<>
    {showTerrain && <Suspense fallback={<p className="contour-preview-panel">Loading replay tools…</p>}><DeadReckoningPanel
      key={previewArea?.id??'no-replay-area'} area={previewArea} features={map.features} anchor={detourEndpoints.start}
      registered={detourRegistered} run={replay} motion={savedMotion}
      motionMessage={terrain.busy?'Reading saved terrain…':!headingRevision?'Save a downhill calibration for this registered EPOS origin.'
        : savedMotion?'No saved motion windows meet the timing, pose and wheel-reading checks.'
          : motion.error || (motion.busy?'Reading saved motion…':'Refresh saved motion for this map and heading calibration.')}
      onReadMotion={headingRevision && !motion.busy ? ()=>void motion.read() : undefined}
      onReplay={value=>setReplayResult(value && previewArea ? {areaId:previewArea.id,anchor:detourEndpoints.start,
        registration:replayRegistration,motion:savedMotion,run:value} : null)}/></Suspense>}
    <div ref={positionTools} tabIndex={-1}><MapLocationPanel {...positions} onRead={phone?undefined:positions.read} onLocate={locate} onFit={fitPositions} compact={compact}
      showCloud={showCloud} setShowCloud={setShowCloud} showLastRtk={showLastRtk} setShowLastRtk={setShowLastRtk}/></div>
    {showNativeTelemetry&&<div ref={sensorTools} tabIndex={-1}><NativeSensorPanel telemetry={telemetry} mowerId={snapshot.mower.id} allowCapture={!phone}/></div>}
    {showCoverage&&<div ref={coverageTools} tabIndex={-1}><CuttingCoveragePanel coverage={coverage} allowCalibration={!phone}/></div>}
    {showCoverage && <Suspense fallback={null}><CuttingCoverageComparison history={comparisonHistory} map={map}
      data={currentComparison?.data??null} shown={comparisonShown}
      onResult={data=>setCutComparison(data && comparisonHistory?{history:comparisonHistory,data,shown:true}:null)}
      onShown={shown=>setCutComparison(previous=>previous && {...previous,shown})}/></Suspense>}
    <GroundNotesPanel notes={notes} compact={compact} focusMap={()=>{
      if (approach?.picking) setApproachState({...approach,picking:false})
      svg.current?.scrollIntoView({block:'center',behavior:'instant'})
    }}/>
    {showTerrain&&<><div ref={terrainTools} tabIndex={-1}><TerrainPanel survey={terrain} allowCalibration={!phone}
      onShowSensors={showNativeTelemetry?()=>openTools('sensors'):undefined}/></div>
      <FaultReportPanel faults={faults} onFit={fitFaults} onLocate={point=>setCamera(c=>({...c,x:point[0]-c.width/2,y:point[1]-c.height/2}))}/>
      <FaultEpisodePanel incidents={faultEpisodes} onLocate={([x,y])=>{
        setCamera(fitBounds([x-2000,y-2000,x+2000,y+2000]))
        svg.current?.scrollIntoView({block:'center',behavior:'instant'})
      }}/>
      <SatelliteSearchPanel searches={satelliteSearches} onLocate={([x,y])=>{
        setCamera(fitBounds([x-2000,y-2000,x+2000,y+2000]))
        svg.current?.scrollIntoView({block:'center',behavior:'instant'})
      }}/></>}
  </>

  return <>
    <div className="epos-layer-bar" aria-label="Map layers">
      {kinds.filter(k => k!=='other_boundary'||map.counts[k]).map(kind => <label key={kind} className={`layer-toggle kind-${kind}`}>
        <input type="checkbox" checked={layers[kind]} disabled={!map.counts[kind]} onChange={e => setLayers(l => ({...l, [kind]: e.target.checked}))}/>
        <span className="layer-swatch"/>{labels[kind]}<small>{map.counts[kind]}</small>
      </label>)}
      <label className="map-label-toggle"><input type="checkbox" checked={showNames} onChange={e => setShowNames(e.target.checked)}/>Names</label>
    </div>
    {dashboard&&<div className="map-overlay-bar" aria-label="Map overlays">
      <label><input type="checkbox" checked={coverage.showCells} onChange={e=>coverage.setShowCells(e.target.checked)}/>Cutting coverage</label>
      <label><input type="checkbox" checked={terrain.showCells} onChange={e=>terrain.setShowCells(e.target.checked)}/>Terrain / steepness</label>
      <label><input type="checkbox" checked={showIncidents} onChange={e=>setShowIncidents(e.target.checked)}/>Incidents</label>
      <label title="A saved, time-ordered cutting trace is not available."><input type="checkbox" checked={false} disabled/>Cutting path <small>unavailable</small></label>
    </div>}
    {dashboard&&<div className="map-overlay-status" role="status">
      {coverage.showCells&&(coverage.busy&&!coverage.data?<p>Loading cutting coverage…</p>:coverage.error?<p>{coverage.error}</p>:
        coverage.data?.estimated_last_cut?.status==='ready'?<><p>Estimated last-cut strips · automatic updates every 30 seconds. Gaps remain unknown.</p><CuttingAgeLegend/><CuttingDateReadout data={coverage.data} mapRef={svg}/></>:
        coverage.data?.recorded_activity?.cells.length?<p>Saved blade-on samples have no verified cut dates yet; those locations remain gray.</p>:
        coverage.data?.status==='needs_calibration'?<p>Cutting coverage needs a measured cut reference. <button type="button" className="button secondary" onClick={()=>openTools('coverage')}>Set up cutting coverage</button></p>:
        coverage.data?.status==='needs_registration'?<p>Cutting coverage needs the saved installation positions. <button type="button" className="button secondary" onClick={()=>openTools('positions')}>Open position tools</button></p>:
        coverage.data?.status==='ready'&&!coverage.data.cells.length?<p>No saved cutting coverage for this map.</p>:null)}
      {terrain.showCells&&<div>
        <p>Incline tiles: white high side → dark low side. At 45° the low side is black. Directions are estimated; dashed uniform-gray tiles have no qualified slope direction.</p>
        {coverage.showCells&&<p>Terrain is above the cut-age colors. Hide Terrain to inspect cutting coverage.</p>}
        {terrain.busy?<p>Loading terrain…</p>:terrain.error?<p>{terrain.error}</p>:
          terrain.data?.status==='needs_registration'?<p>Terrain needs verified installation positions for this map.</p>:
          terrain.data?.status==='needs_calibration'?<p>No app calibration is required for mower-reported slope. Refresh terrain in the details.</p>:
          terrain.current&&terrain.data?.historical_tilt?.survey?<p>{terrain.data.historical_tilt.survey.measured} steady-travel cells · {terrain.data.historical_tilt.survey.gaps.length} missing. Open Terrain details for confidence and gaps.</p>:
          terrain.data?.status==='ready'&&!terrain.data.cells.length?<p>{terrain.data.capture_count===0?
            'No usable terrain samples are saved yet. Calibration is not required.':
            'No saved readings have usable positions and stable slope for this map.'}</p>:
          terrain.data?.measurement_source==='mower_reported'?<p>Showing mower-reported incline; reference calibration is optional.</p>:null}
        <button type="button" className="button secondary" onClick={()=>openTools(terrain.data?.status==='needs_registration'?'positions':'terrain')}>
          {terrain.data?.status==='needs_registration'?'Open position tools':'Terrain details'}
        </button>
      </div>}
      {markers.find(marker=>marker.id==='mower'&&marker.available)&&<p className="position-update-status" role="status">Mower position: {locationSource(markers.find(marker=>marker.id==='mower')!)} · report received {locationAge(markers.find(marker=>marker.id==='mower')!.read_at)}. Position display refreshes automatically every 10 seconds.</p>}
      {showIncidents&&(faults.error||faultEpisodes.error||satelliteSearches.error)&&<p>{faults.error||faultEpisodes.error||satelliteSearches.error}</p>}
    </div>}
    {!dashboard&&planningControls}
    {!dashboard&&coverage.showCells&&<><CuttingAgeLegend/><CuttingDateReadout data={coverage.data} mapRef={svg}/></>}
    <div className={dashboard?'dashboard-map-grid':undefined}>
    <div className="epos-canvas-wrap" ref={canvasWrap}>
      <svg ref={svg} className={`epos-canvas${!notes.placing && (detourPick && detourRegistered || approach?.picking)?' detour-picking':''}`} viewBox={`${camera.x} ${camera.y} ${camera.width} ${camera.height}`}
        role="img" aria-label="Your downloaded EPOS site map" onPointerDown={pointerDown} onPointerMove={pointerMove}
        onPointerUp={finishDrag} onPointerCancel={finishDrag}>
        <defs><pattern id="epos-grid" x={map.bounds[0]} y={map.bounds[1]} width={step} height={step} patternUnits="userSpaceOnUse">
          <path d={`M${step} 0H0V${step}`} fill="none" stroke="#d9e1d3" strokeWidth=".5" vectorEffect="non-scaling-stroke"/>
        </pattern></defs>
        <rect x={camera.x} y={camera.y} width={camera.width} height={camera.height} fill="url(#epos-grid)"/>
        {map.features.filter(f => layers[f.kind]).sort((a,b) => kinds.indexOf(a.kind) - kinds.indexOf(b.kind)).map(feature => {
          const props = {
            points: feature.points.map(p => p.join(',')).join(' '),
            className: `epos-shape kind-${feature.kind}${selected === feature.id ? ' selected' : ''}${(objectStates[feature.id]??workAreaForObject(feature,map.features,areas)?.enabled)===false?' disabled-object':''}`,
            'data-map-kind': feature.kind, 'data-map-id': feature.id,
            vectorEffect: 'non-scaling-stroke', tabIndex: 0, role: 'button',
            'aria-label': feature.label || labels[feature.kind],
            onClick: () => {if (!wasDragged.current) inspect(feature)},
            onKeyDown: (event: KeyboardEvent<SVGElement>) => {
              if (event.key === 'Enter' || event.key === ' ') {event.preventDefault(); inspect(feature)}
            },
          }
          return feature.shape === 'polygon'
            ? <polygon key={feature.id} {...props}><title>{feature.label || labels[feature.kind]}</title></polygon>
            : <polyline key={feature.id} {...props}><title>{feature.label || labels[feature.kind]}</title></polyline>
        })}
        {showCoverage && (comparisonShown ? <Suspense fallback={null}><CutComparisonLayer data={currentComparison.data}/></Suspense> :
          <CuttingCoverageLayer coverage={coverage} map={map}/>)}
        {showTerrain&&<TerrainLayer survey={terrain}/>}
        {showCoverage && resume && !comparisonShown && <ResumePriorityLayer plan={resume}/>}
        {showNativeTelemetry&&<NativeSensorLayer telemetry={telemetry} camera={camera}/>}
        {showIncidents&&<FaultReportLayer faults={faults} camera={camera}/>}
        {showIncidents&&<FaultEpisodeLayer incidents={faultEpisodes}/>}
        {showIncidents&&<SatelliteSearchLayer searches={satelliteSearches} camera={camera}/>}
        {showTerrain && detourRegistered && previewArea && <Suspense fallback={null}>
          <DetourPreviewLayer preview={detour} endpoints={detourEndpoints} camera={camera}/>
        </Suspense>}
        {showTerrain && replay && <Suspense fallback={null}><DeadReckoningLayer run={replay} camera={camera}/></Suspense>}
        {previewReady && contours && (contours.loops.length > 0 || contours.comparison?.status==='ready') && <Suspense fallback={null}>
          <ContourLayer preview={contours} overlay={contourOverlay} budgetCut={budgetStart?.cut}/>
        </Suspense>}
        {approach?.origin && <Suspense fallback={null}><ResumeApproachLayer origin={approach.origin} camera={camera}
          overlay={contourOverlay} route={approach.picking?undefined:budgetStart?.approach??approach.routes?.[contourOverlay]}/></Suspense>}
        {showLawnPlanning && mapRegistration && corridorPath && <Suspense fallback={null}>
          <GrassCorridorLayer path={corridorPath} draft={corridor} camera={camera} overlay={corridorResult?.overlay??'forward'}/>
        </Suspense>}
        {showNames && layers.work_area && areaFeatures.map(feature => {
          const [x,y,right,bottom] = featureBounds(feature)
          return <text key={feature.id} className="epos-area-label" x={(x+right)/2} y={(y+bottom)/2}
            transform={`translate(0 ${y+bottom}) scale(1 -1)`}
            fontSize={baseExtent/48} textAnchor="middle">{feature.label || 'Work area'}</text>
        })}
      </svg>
      <MapMarkerLayer markers={[...markers.filter(m=>(m.id!=='cloud_gps'||showCloud)&&(m.id!=='last_rtk'||showLastRtk)),...noteMarkers]} camera={camera} onLocate={marker=>{if(notes.placing&&marker.point)notes.pick(marker.point);else locate(marker)}}/>
      {positions.data?.calibration?.geographic_verified&&<span className="map-north" title="North">N ↑</span>}
      <div className="map-camera-tools">
        <button className="icon-button" aria-label="Zoom in" onClick={() => zoom(.7)}><Plus size={18}/></button>
        <button className="icon-button" aria-label="Zoom out" onClick={() => zoom(1/.7)}><Minus size={18}/></button>
        <button className="icon-button" aria-label="Fit all map objects" onClick={() => setCamera(fitBounds(map.bounds))}><Maximize size={17}/></button>
      </div>
      <span className="map-source">EPOS map · drag to pan · scroll to zoom</span>
      {selectedFeature && <div className="map-inspector">
        <button className="icon-button" aria-label="Close map selection" onClick={() => selectFeature(null)}><X size={16}/></button>
        <span className="eyebrow">{labels[selectedFeature.kind]}</span><h3>{selectedFeature.label || 'Unnamed connection'}</h3>
        {matchingArea && <p>{typeof matchingArea.progress === 'number' ? `${matchingArea.progress}% reported progress` : 'Progress not reported'} · {matchingArea.enabled === false ? 'Disabled' : matchingArea.enabled === true ? 'Enabled' : 'Enable state unknown'}</p>}
        <small>{dashboard?'Use Map objects to enable or disable a supported object.':'View only'}</small>
      </div>}
    </div>
    {dashboard&&workspace&&act&&<MapObjects features={map.features} selected={selected} onSelect={feature=>inspect(feature,true)} workspace={workspace} act={act} busy={busy} onStates={setObjectStates}/>}
    </div>
    {dashboard?<details className="map-tools" open={toolsOpen} onToggle={event=>setToolsOpen(event.currentTarget.open)}>
      <summary>Map tools, calibration &amp; planning</summary>
      {toolsOpen&&<>{planningControls}{observationControls}{extraTools}</>}
    </details>:observationControls}
    {!dashboard&&<div className="epos-area-buttons" aria-label="Focus a work area">
      <span>Work areas</span>{areaFeatures.map(feature => <button key={feature.id} className={selected === feature.id ? 'active' : ''}
        onClick={() => inspect(feature, true)}><MapPin size={13}/>{feature.label || 'Unnamed area'}</button>)}
    </div>}
    {!dashboard&&<div className="map-explanation"><Check size={17}/><p>All {map.geometry_count} exported objects are loaded. {positions.data?.calibration?'Positions use the verified map coordinates, with source, quality and time shown above.':'Nearby positions are shown after matching the installation to this map.'}</p></div>}
  </>
}

export function SiteMapView({snapshot, compact = false,showTerrain=false,showCoverage=false,showNativeTelemetry=false,showLawnPlanning=false,phone=false,
  dashboard=false,workspace,act,busy:commandBusy=false,extraTools,initialLayer,initialToolsOpen=false}: {
  snapshot:Snapshot; compact?:boolean; showTerrain?:boolean; showCoverage?:boolean; showNativeTelemetry?:boolean; showLawnPlanning?:boolean; phone?:boolean;
  dashboard?:boolean;workspace?:Workspace;act?:Action;busy?:boolean;extraTools?:ReactNode;initialLayer?:string;initialToolsOpen?:boolean;
}) {
  const display=useDisplay()
  const [map, setMap] = useState<SiteMapData | null>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void api<MapResponse>('site-map').then(async result => {
      if (!active) return
      if (result.status === 'not_downloaded') result = await api<MapResponse>('site-map/download', {})
      if (!active) return
      if (result.status === 'ready') setMap(result)
      else if (result.status === 'profile_refresh_required') setError('Download the map for the current profile. Prior exports are available in Map revisions.')
      else setError('Connect the cloud account before downloading the EPOS map.')
    }).catch(error => {if (active) setError(errorText(error))}).finally(() => {if (active) setBusy(false)})
    return () => {active = false}
  }, [])

  async function download() {
    setBusy(true); setError('')
    try {
      if (act && snapshot.source==='cloud') await act('refresh',{})
      const result = await api<MapResponse>('site-map/download', {})
      if (result.status !== 'ready') throw new Error('Connect the cloud account before downloading the EPOS map.')
      setMap(result)
    } catch (error) {setError(errorText(error))}
    finally {setBusy(false)}
  }

  return <section className={`panel full-map epos-panel${compact ? ' compact-site-map' : ''}${dashboard?' dashboard-map':''}`}>
    <div className="panel-heading"><div>{!dashboard&&<span className="eyebrow">YOUR SAVED INSTALLATION</span>}<h3>EPOS site map</h3>
      <p className="map-downloaded-at">{map ? `Downloaded ${display.date(map.downloaded_at)}` : 'Work areas, exclusions and connecting routes'}</p>
    </div><button className="button secondary" disabled={busy || commandBusy} onClick={() => void download()}>
      {busy ? <RefreshCw size={15} className="map-loading-icon"/> : <Download size={15}/>}{busy ? 'Loading map…' : map ? 'Refresh map' : 'Download map'}
    </button></div>
    {error && <div className="epos-error notice error" role="alert">{error}{map && ' The previously downloaded map remains visible.'}</div>}
    {map ? <MapCanvas key={`${snapshot.mower.id}:${map.source_sha256}`} map={map} snapshot={snapshot} compact={compact}
      showTerrain={showTerrain||dashboard} showCoverage={showCoverage||dashboard} showNativeTelemetry={showNativeTelemetry||dashboard}
      showLawnPlanning={showLawnPlanning||dashboard} mapRefreshing={busy} phone={phone} dashboard={dashboard} workspace={workspace} act={act}
      busy={commandBusy} initialLayer={initialLayer} initialToolsOpen={initialToolsOpen}
      extraTools={<>{extraTools}{dashboard&&<SavedCollectorPanel key={snapshot.mower.id} mowerId={snapshot.mower.id}/>}</>}/> : <div className="map-empty"><Layers size={30}/>
      <h3>{busy ? 'Downloading your EPOS installation' : 'The EPOS map has not loaded'}</h3>
      <p>{busy ? 'Reading the site-map export from your Husqvarna account.' : 'Use Download map to try again after checking the connection. No example geometry is substituted.'}</p>
    </div>}
    {!dashboard&&showNativeTelemetry&&<SavedCollectorPanel key={snapshot.mower.id} mowerId={snapshot.mower.id}/>}
  </section>
}
