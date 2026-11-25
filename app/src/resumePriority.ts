import {areaPaths, difference, FillRule, getBoundsPaths, intersect, rectClip} from 'clipper2-ts'
import type {Paths64, Rect64} from 'clipper2-ts'
import {prepareWorkArea} from './workAreaGeometry.ts'
import type {Bounds} from './mapGeometry'
import type {CoverageView} from './CuttingCoverage'
import type {MapFeature} from './SiteMapView'

export type CoverageGrid = Pick<CoverageView,'cell_size_mm'|'subcell_size_mm'|'cells'>
export type ResumeTarget = {
  kind:'older'|'unknown'; oldestMs:number|null; areaMm2:number; bounds:Bounds; paths:[number,number][][];
}
export type ResumePriority = {
  blockMm:number; allowedMm2:number; olderMm2:number; recentMm2:number; unknownMm2:number; targets:ResumeTarget[];
}

const CELL_MM = 250
const SQUARE_MM = 50
const BLOCK_SIZES = [2000,4000,8000,16000]
const MAX_BLOCKS = 4096
const MAX_OBSERVATIONS = 4_000_000
const MAX_OUTPUT_POINTS = 120_000
const rule = FillRule.NonZero

const box = ({left,top,right,bottom}:Rect64) => [{x:left,y:top},{x:right,y:top},{x:right,y:bottom},{x:left,y:bottom}]
const areaOf = (paths:Paths64) => Math.abs(areaPaths(paths))

function addSquare(runs:Rect64[], square:Rect64) {
  const last = runs.at(-1)
  if (last && last.top===square.top && last.right===square.left) last.right=square.right
  else runs.push({...square})
}

export function buildResumePriority(
  workArea:MapFeature, features:MapFeature[], history:CoverageGrid, asOfMs:number, recentHours:number, includeUnknown:boolean,
):ResumePriority {
  if (!Number.isInteger(recentHours) || recentHours<1 || recentHours>720 || !Number.isSafeInteger(asOfMs) || asOfMs<=0) {
    throw new Error('Use a recent-cut window of 1–720 hours and a valid preview time.')
  }
  if (history.cell_size_mm!==CELL_MM || history.subcell_size_mm!==SQUARE_MM) {
    throw new Error('The saved coverage grid uses unsupported tile dimensions.')
  }
  const {allowed,originX,originY} = prepareWorkArea(workArea,features)
  const result:ResumePriority = {blockMm:BLOCK_SIZES[0],allowedMm2:0,olderMm2:0,recentMm2:0,unknownMm2:0,targets:[]}
  if (!allowed.length) return result
  const local = getBoundsPaths(allowed)
  const left = local.left+originX, top = local.top+originY, right = local.right+originX, bottom = local.bottom+originY
  const block = BLOCK_SIZES.find(size=>
    (Math.ceil(right/size)-Math.floor(left/size))*(Math.ceil(bottom/size)-Math.floor(top/size))<=MAX_BLOCKS,
  )
  if (!block) throw new Error('This work area exceeds the resume preview size limit.')
  result.blockMm = block

  const perSide = block/SQUARE_MM
  const byBlock = new Map<string,Map<number,number>>()
  let observations = 0
  for (const cell of history.cells) {
    const {x_mm:x0,y_mm:y0} = cell
    if (!Number.isSafeInteger(x0) || !Number.isSafeInteger(y0) || x0%CELL_MM || y0%CELL_MM) {
      throw new Error('The saved coverage grid contains an invalid tile.')
    }
    if (x0>=right || y0>=bottom || x0+CELL_MM<=left || y0+CELL_MM<=top) continue
    for (const [index,when] of cell.subcells) {
      if (!Number.isInteger(index) || index<0 || index>=25 || !Number.isSafeInteger(when) || when<=0) {
        throw new Error('The saved coverage grid contains an invalid observation.')
      }
      if (when>asOfMs) continue
      const x = x0+(index%5)*SQUARE_MM, y = y0+Math.floor(index/5)*SQUARE_MM
      if (x>=right || y>=bottom || x+SQUARE_MM<=left || y+SQUARE_MM<=top) continue
      if (++observations>MAX_OBSERVATIONS) throw new Error('This work area exceeds the saved coverage preview limit.')
      const blockX = Math.floor(x/block)*block, blockY = Math.floor(y/block)*block
      const key = `${blockX}:${blockY}`
      const entries = byBlock.get(key) ?? new Map<number,number>()
      const position = (y-blockY)/SQUARE_MM*perSide+(x-blockX)/SQUARE_MM
      entries.set(position,Math.max(entries.get(position)??0,when))
      byBlock.set(key,entries)
    }
  }

  const cutoff = asOfMs-recentHours*3_600_000
  let vertices = 0
  function addTarget(kind:ResumeTarget['kind'],paths:Paths64,areaMm2:number,oldestMs:number|null) {
    vertices += paths.reduce((sum,path)=>sum+path.length,0)
    if (vertices>MAX_OUTPUT_POINTS) throw new Error('The resume preview has too many boundaries to display.')
    const extent = getBoundsPaths(paths)
    result.targets.push({
      kind,oldestMs,areaMm2,bounds:[extent.left+originX,extent.top+originY,extent.right+originX,extent.bottom+originY],
      paths:paths.map(path=>path.map(({x,y})=>[x+originX,y+originY])),
    })
  }

  for (let y=Math.floor(top/block)*block;y<bottom;y+=block) {
    for (let x=Math.floor(left/block)*block;x<right;x+=block) {
      const bx = x-originX, by = y-originY
      const grass = intersect(allowed,[box({left:bx,top:by,right:bx+block,bottom:by+block})],rule)
      const allowedMm2 = areaOf(grass)
      if (!allowedMm2) continue
      result.allowedMm2 += allowedMm2
      const older: {rect:Rect64;when:number}[] = [], olderRuns:Rect64[] = [], recentRuns:Rect64[] = []
      const entries = [...(byBlock.get(`${x}:${y}`) ?? [])].sort(([a],[b])=>a-b)
      for (const [position,when] of entries) {
        const sx = bx+(position%perSide)*SQUARE_MM, sy = by+Math.floor(position/perSide)*SQUARE_MM
        const rect = {left:sx,top:sy,right:sx+SQUARE_MM,bottom:sy+SQUARE_MM}
        if (when>=cutoff) addSquare(recentRuns,rect)
        else {older.push({rect,when});addSquare(olderRuns,rect)}
      }
      const olderSquares = olderRuns.map(box), recent = recentRuns.map(box)
      const oldPaths = olderRuns.length ? intersect(grass,olderSquares,rule) : []
      const olderMm2 = areaOf(oldPaths)
      const recentMm2 = recent.length ? areaOf(intersect(grass,recent,rule)) : 0
      const unknownPaths = older.length || recent.length ? difference(grass,[...olderSquares,...recent],rule) : grass
      const unknownMm2 = areaOf(unknownPaths)
      result.olderMm2 += olderMm2
      result.recentMm2 += recentMm2
      result.unknownMm2 += unknownMm2
      if (olderMm2) {
        older.sort((a,b)=>a.when-b.when)
        const oldest = older.find(item=>areaOf(rectClip(item.rect,grass))>0)
        if (!oldest) throw new Error('The saved cut overlaps could not be verified.')
        addTarget('older',oldPaths,olderMm2,oldest.when)
      }
      if (includeUnknown && unknownMm2) addTarget('unknown',unknownPaths,unknownMm2,null)
    }
  }

  result.targets.sort((a,b)=>(a.oldestMs??Infinity)-(b.oldestMs??Infinity) ||
    b.areaMm2-a.areaMm2 || a.bounds[1]-b.bounds[1] || a.bounds[0]-b.bounds[0])
  return result
}
