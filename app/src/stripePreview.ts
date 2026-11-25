import {EndType, inflatePaths, JoinType} from 'clipper2-ts'
import type {Paths64} from 'clipper2-ts'
import type {ContourTurnOptions} from './contourRuns.ts'
import {areaClearance, MAP_ROUNDING_MARGIN_MM, RouteGeometryLimit} from './routeClearance.ts'
import {motionClear} from './routeMotion.ts'
import type {RouteArc, RouteMotion} from './routeMotion.ts'

type Span = {left:number; right:number; cross:number; row:number}
const MAX_ROWS = 512
const MAX_SCAN_EDGES = 2_000_000
const MAX_SPANS = 2_048
const MAX_TURN_PAIRS = 100_000

export function buildStripePreview(allowed:Paths64,spacingMm:number,bearingDeg:number,turns:ContourTurnOptions) {
  const margin=turns.clearanceMm+MAP_ROUNDING_MARGIN_MM
  const centerArea=inflatePaths(allowed,-(margin+3),JoinType.Round,EndType.Polygon,2,1)
  const radians=bearingDeg*Math.PI/180
  const east=Math.sin(radians), north=Math.cos(radians)
  const point=(along:number,cross:number)=>({x:along*east-cross*north,y:along*north+cross*east})
  let low=Infinity, high=-Infinity, edges=0
  const rings=centerArea.map(path=>path.map(({x,y})=>{
    const cross=-x*north+y*east
    low=Math.min(low,cross)
    high=Math.max(high,cross)
    edges++
    return {x:x*east+y*north,y:cross}
  }))
  const stride=Math.max(1,Math.ceil(2*turns.turnRadiusMm/spacingMm))
  const motion:RouteMotion[][]=[]
  let unfittedSpans=0
  if (!rings.length) return {motion,unfittedSpans,stride}
  const count=Math.ceil((high-low)/spacingMm)
  if (count>MAX_ROWS || count*edges>MAX_SCAN_EDGES) throw new RouteGeometryLimit('Stripe rows exceeded the calculation limit.')
  const first=(low+high-(count-1)*spacingMm)/2
  const geometry=areaClearance(allowed)
  const rows:Span[][]=[]
  let spanCount=0
  for (let row=0;row<count;row++) {
    const cross=first+row*spacingMm
    const hits:number[]=[]
    for (const ring of rings) {
      for (let i=0;i<ring.length;i++) {
        const a=ring[i], b=ring[(i+1)%ring.length]
        if ((a.y>cross)===(b.y>cross)) continue
        hits.push(a.x+(b.x-a.x)*(cross-a.y)/(b.y-a.y))
      }
    }
    // Half-open edge crossings give the inside intervals of the inset polygon, including holes.
    hits.sort((a,b)=>a-b)
    const spans:Span[]=[]
    for (let i=1;i<hits.length;i+=2) {
      const left=hits[i-1], right=hits[i]
      if (right-left<=1) continue
      if (++spanCount>MAX_SPANS) throw new RouteGeometryLimit('Stripe spans exceeded the calculation limit.')
      const a=point(left,cross), b=point(right,cross)
      if (geometry.inside({x:Math.round(a.x),y:Math.round(a.y)}) && geometry.clear(a,b,margin)) {
        spans.push({left,right,cross,row})
      } else unfittedSpans++
    }
    rows.push(spans)
  }

  const visited=new Set<Span>()
  let turnPairs=0
  function nextTurn(from:Span,entry:number,direction:number) {
    for (const next of rows[from.row+stride]??[]) {
      if (visited.has(next)) continue
      if (++turnPairs>MAX_TURN_PAIRS) throw new RouteGeometryLimit('Stripe turns exceeded the calculation limit.')
      const left=Math.max(from.left,next.left), right=Math.min(from.right,next.right)
      const radiusMm=(next.cross-from.cross)/2
      const end=direction>0?right:left
      // The semicircle bulges forward by one radius into the headland.
      for (const retreat of [radiusMm,2*radiusMm,3*radiusMm]) {
        const port=end-direction*retreat
        if (port<=left || port>=right || direction*(port-entry)<=1) continue
        const arc:RouteArc={kind:'arc',a:point(port,from.cross),b:point(port,next.cross),
          center:point(port,(from.cross+next.cross)/2),radiusMm,angle:direction*Math.PI}
        if (motionClear(arc,geometry.clear,margin)) return {next,port,arc}
      }
    }
    return null
  }

  for (const row of rows) {
    for (const seed of row) {
      if (visited.has(seed)) continue
      const run:RouteMotion[]=[]
      motion.push(run)
      let span=seed
      let direction=Math.floor(span.row/stride)%2===0?1:-1
      let entry=direction>0?span.left:span.right
      for (;;) {
        visited.add(span)
        const turn=nextTurn(span,entry,direction)
        const end=direction>0?span.right:span.left
        run.push({kind:'line',a:point(entry,span.cross),b:turn?.arc.a??point(end,span.cross)})
        if (!turn) break
        run.push(turn.arc)
        span=turn.next
        entry=turn.port
        direction=-direction
      }
    }
  }
  return {motion,unfittedSpans,stride}
}
