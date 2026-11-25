import {EndType, inflatePaths, JoinType} from 'clipper2-ts'
import {prepareWorkArea} from './workAreaGeometry.ts'
import {buildContourRuns} from './contourRuns.ts'
import type {ContourRing, ContourRunPlan, ContourTurnOptions} from './contourRuns.ts'
import {comparePatterns} from './patternComparison.ts'
import type {ComparisonOptions, PatternComparison} from './patternComparison.ts'
import type {MapFeature} from './SiteMapView'

type Point = [number, number]
type ForwardOptions = ContourTurnOptions & {firstLevel?:number; levelCount?:number; compare?:ComparisonOptions}
export type ContourPreview = {loops: Point[][]; lengthMm: number; limited: boolean;
  forward?:ContourRunPlan & {firstLevel:number; lastLevel:number}; comparison?:PatternComparison}

const MAX_OUTPUT_POINTS = 80_000
const MAX_LEVELS = 256
const MAX_ROUTE_LEVELS = 12

export function buildContourPreview(area: MapFeature, features: MapFeature[], insetMm: number, spacingMm: number,
    turns?:ForwardOptions): ContourPreview {
  if (!Number.isInteger(insetMm) || insetMm < 50 || insetMm > 10_000 ||
      !Number.isInteger(spacingMm) || spacingMm < 50 || spacingMm > 2_000) {
    throw new Error('Use a first loop inset of 0.05–10 m and spacing of 0.05–2 m.')
  }
  const firstLevel=turns?.firstLevel??1, levelCount=turns?.levelCount??4
  if (!Number.isInteger(firstLevel) || firstLevel<1 || firstLevel>MAX_LEVELS ||
      !Number.isInteger(levelCount) || levelCount<1 || levelCount>MAX_ROUTE_LEVELS) {
    throw new Error('Select 1–12 route levels starting at level 1–256.')
  }
  const lastLevel=Math.min(MAX_LEVELS,firstLevel+levelCount-1)
  const {allowed,originX,originY} = prepareWorkArea(area,features)
  const result: ContourPreview = {loops:[], lengthMm:0, limited:false}
  const contourRings:ContourRing[]=[]
  let pointCount = 0
  let level = 0
  for (; level < MAX_LEVELS; level++) {
    const rings = inflatePaths(allowed, -(insetMm + level * spacingMm), JoinType.Round, EndType.Polygon, 2, 1)
    if (!rings.length) break
    const nextCount = pointCount + rings.reduce((count, ring) => count + ring.length, 0)
    if (nextCount > MAX_OUTPUT_POINTS) {
      result.limited=true
      break
    }
    for (const ring of rings) {
      for (let i = 0; i < ring.length; i++) {
        const a = ring[i], b = ring[(i + 1) % ring.length]
        result.lengthMm += Math.hypot(a.x - b.x, a.y - b.y)
      }
      result.loops.push(ring.map(({x,y}) => [x + originX, y + originY]))
      if (turns && level+1>=firstLevel && level+1<=lastLevel) contourRings.push({level,points:ring})
    }
    pointCount = nextCount
  }
  result.limited ||= level===MAX_LEVELS
  if (turns) {
    const plan=buildContourRuns(allowed,contourRings,spacingMm,{x:originX,y:originY},turns)
    result.forward={...plan,firstLevel,lastLevel}
    if (turns.compare) result.comparison=comparePatterns(allowed,plan,spacingMm,turns,result.loops.length-contourRings.length,turns.compare)
  }
  return result
}
