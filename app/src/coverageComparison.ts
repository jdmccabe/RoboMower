import {areaPaths,difference,FillRule,intersect,union} from 'clipper2-ts'
import type {Paths64} from 'clipper2-ts'
import {prepareWorkArea} from './workAreaGeometry.ts'
import type {CoverageView} from './CuttingCoverage'
import type {MapFeature} from './SiteMapView'

export type CutGrid = Pick<CoverageView,'cell_size_mm'|'subcell_size_mm'|'cells'>
type Point = [number,number]
const rule=FillRule.NonZero
const CELL_MM=250
const SQUARE_MM=50
const MAX_INPUT_POINTS=12_000
const MAX_WORK_AREAS=64
const MAX_SQUARES=250_000
const MAX_OUTPUT_POINTS=120_000
const area=(paths:Paths64)=>Math.abs(areaPaths(paths))

function mowingBoundary(features:MapFeature[]) {
  const relevant=features.filter(feature=>['work_area','stay_out','other_boundary'].includes(feature.kind))
  const areas=relevant.filter(feature=>feature.kind==='work_area')
  if (!areas.length) throw new Error('This map has no work areas for a cut comparison.')
  if (areas.length>MAX_WORK_AREAS || relevant.reduce((sum,feature)=>sum+feature.points.length,0)>MAX_INPUT_POINTS) {
    throw new Error('This map has too many boundaries for a cut comparison.')
  }
  return union(areas.flatMap(workArea=>{
    const {allowed,originX,originY}=prepareWorkArea(workArea,relevant)
    return allowed.map(path=>path.map(({x,y})=>({x:x+originX,y:y+originY})))
  }),rule)
}

function clippedEvidence(grid:CutGrid,grass:Paths64) {
  if (grid.cell_size_mm!==CELL_MM || grid.subcell_size_mm!==SQUARE_MM) {
    throw new Error('The comparison grid uses unsupported tile dimensions.')
  }
  const rows=new Map<number,Set<number>>()
  let observations=0
  for (const cell of grid.cells) {
    const {x_mm:x,y_mm:y}=cell
    if (!Number.isSafeInteger(x)||!Number.isSafeInteger(y)||x%CELL_MM||y%CELL_MM) {
      throw new Error('The comparison grid has an invalid tile.')
    }
    for (const [index,when] of cell.subcells) {
      if (!Number.isInteger(index)||index<0||index>=25||!Number.isSafeInteger(when)||when<=0) {
        throw new Error('The comparison grid has an invalid observation.')
      }
      if (++observations>MAX_SQUARES) throw new Error('The comparison grid exceeds its observation limit.')
      const row=y+Math.floor(index/5)*SQUARE_MM
      const columns=rows.get(row)??new Set<number>()
      columns.add(x+index%5*SQUARE_MM)
      rows.set(row,columns)
    }
  }
  const spans:Paths64=[]
  for (const [y,columns] of rows) {
    let left:number|undefined,right=0
    function saveSpan() {
      if (left!==undefined) spans.push([{x:left,y},{x:right,y},{x:right,y:y+SQUARE_MM},{x:left,y:y+SQUARE_MM}])
    }
    for (const x of [...columns].sort((a,b)=>a-b)) {
      if (left===undefined||x!==right) {saveSpan();left=x}
      right=x+SQUARE_MM
    }
    saveSpan()
  }
  return intersect(spans,grass,rule)
}

export function compareCutCoverage(earlier:CutGrid,earlierMap:MapFeature[],later:CutGrid,currentMap:MapFeature[]) {
  const current=mowingBoundary(currentMap)
  const before=earlierMap===currentMap?current:mowingBoundary(earlierMap)
  const a=clippedEvidence(earlier,before),b=clippedEvidence(later,current)
  const retained=intersect(a,current,rule),both=intersect(retained,b,rule)
  const parts=[
    {kind:'earlier' as const,paths:difference(retained,b,rule)},
    {kind:'both' as const,paths:both},
    {kind:'later' as const,paths:difference(b,retained,rule)},
  ]
  const vertices=parts.reduce((sum,part)=>sum+part.paths.reduce((points,ring)=>points+ring.length,0),0)
  if (vertices>MAX_OUTPUT_POINTS) throw new Error('The comparison has too many boundaries to draw. Choose shorter windows.')
  const layers=parts.map(({kind,paths})=>({kind,areaMm2:area(paths),paths:paths.map(path=>path.map(({x,y}):Point=>[x,y]))}))
  const earlierMm2=area(a),retainedMm2=area(retained)
  return {layers,areas:{earlierMm2,laterMm2:area(b),retainedMm2,outsideMm2:Math.max(0,earlierMm2-retainedMm2),
    unknownMm2:Math.max(0,area(current)-layers.reduce((sum,layer)=>sum+layer.areaMm2,0))}}
}

export type CutComparison = ReturnType<typeof compareCutCoverage>
