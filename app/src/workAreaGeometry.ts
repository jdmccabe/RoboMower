import {difference, FillRule, union} from 'clipper2-ts'
import {includePoints} from './mapGeometry.ts'
import type {MapFeature} from './SiteMapView'

const MAX_INPUT_POINTS = 4_000
const MAX_EXTENT_MM = 10_000_000

function bounds(points:MapFeature['points']) {
  return includePoints([Infinity, Infinity, -Infinity, -Infinity],points)
}

export function prepareWorkArea(area:MapFeature, features:MapFeature[]) {
  if (area.kind!=='work_area' || area.shape!=='polygon') throw new Error('Select a polygon work area.')
  const [left,top,right,bottom] = bounds(area.points)
  const relevant = features.filter(feature=>{
    if (feature.kind!=='stay_out' && feature.kind!=='other_boundary') return false
    const [x1,y1,x2,y2] = bounds(feature.points)
    return x1<=right && x2>=left && y1<=bottom && y2>=top
  })
  if (relevant.some(feature=>feature.kind==='other_boundary')) {
    throw new Error('An unclassified boundary overlaps this work area. A planning preview is unavailable.')
  }
  if (area.points.length+relevant.reduce((count,feature)=>count+feature.points.length,0)>MAX_INPUT_POINTS) {
    throw new Error('This work area and its exclusions exceed the preview complexity limit.')
  }
  const originX = Math.round(left), originY = Math.round(top)
  function normalize(feature:MapFeature) {
    const path = feature.points.map(([x,y])=>({x:Math.round(x)-originX,y:Math.round(y)-originY}))
    if (path.some(p=>!(Math.abs(p.x)<=MAX_EXTENT_MM && Math.abs(p.y)<=MAX_EXTENT_MM))) {
      throw new Error('This geometry is outside the supported preview extent.')
    }
    // Normalize each polygon separately so overlapping exclusions stay excluded.
    const polygons = union([path],FillRule.EvenOdd)
    if (!polygons.length) throw new Error('The work area or an exclusion has no polygon interior.')
    return polygons
  }
  return {allowed:difference(normalize(area),relevant.flatMap(normalize),FillRule.NonZero),originX,originY}
}
