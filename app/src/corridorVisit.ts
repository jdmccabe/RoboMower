import {areaPaths,FillRule,union} from 'clipper2-ts'
import type {Paths64,Point64} from 'clipper2-ts'
import type {ApproachRoute,FittedApproach} from './detourPreview'
import {measureCutSwaths} from './patternComparison.ts'
import {length} from './routeClearance.ts'
import {motionDirection} from './routeMotion.ts'
import type {RouteMotion} from './routeMotion'

type Point = [number,number]
export type CorridorEnd = 'start'|'end'
export type CorridorApproachSearch = (origin:Point,heading:Point64,starts:(RouteMotion|null)[])=>ApproachRoute[]
type Chain = {order:number[];transfers:FittedApproach[];transferMm:number}
type RunCut = {swath:Paths64;travelMm:number}
type Score = Chain & {swath:Paths64;cutMm2:number;travelMm:number;reservedEnds:boolean}
type ExitScore = {score:Score;transfer:FittedApproach}
type FitBudget = {points:number;limited:boolean}
export type CorridorVisitPlan = Omit<Score,'swath'> & {status:'ready';swath:Point[][];remainingMm2:number;limited:boolean}
type VisitExit = {status:'ready';end:CorridorEnd;plan:CorridorVisitPlan;transfer:FittedApproach} |
  {status:'no_fit'|'exit_clearance'|'search_limit';end:CorridorEnd}
export type CorridorVisit = (CorridorVisitPlan & {exit?:VisitExit}) | {status:'no_entry'|'search_limit'}
export type CorridorExitTarget = {end:CorridorEnd;target:RouteMotion|null}
type VisitInput = {
  allowed:Paths64;areaMm2:number;runs:RouteMotion[][];entries:ApproachRoute[];
  origin:Point;heading:Point64;search:CorridorApproachSearch;cutWidthMm:number;turnRadiusMm:number;
  world:(point:Point64)=>Point;exit?:CorridorExitTarget;
}

const MAX_TRANSFER_POINTS=24_000
const MAX_SWATH_WORK=250_000

function reserveEnds(run:RouteMotion[],insetMm:number):RouteMotion[] {
  const first=run[0],last=run[run.length-1]
  if (first.kind!=='line' || last.kind!=='line') return run
  function inset(a:Point64,b:Point64) {
    const portion=Math.min(1/3,insetMm/length(a,b))
    return {x:a.x+(b.x-a.x)*portion,y:a.y+(b.y-a.y)*portion}
  }
  const a=inset(first.a,first.b),b=inset(last.b,last.a)
  if (first===last) return [{...first,a,b}]
  return [{...first,a},...run.slice(1,-1),{...last,b}]
}

export function estimateCorridorVisit({allowed,areaMm2,runs,entries,origin,heading,search,cutWidthMm,turnRadiusMm,world,exit}:VisitInput):CorridorVisit {
  const transferBudget:FitBudget={points:0,limited:false},exitBudget:FitBudget={points:0,limited:false}
  let swathWork=0,swathLimited=false
  function fitted(route:ApproachRoute,budget:FitBudget) {
    if (route.status==='search_limit' || route.status==='clear' && route.fit?.status==='search_limit') budget.limited=true
    if (route.status!=='clear' || route.fit?.status!=='fitted') return null
    if (budget.points+route.fit.points.length>MAX_TRANSFER_POINTS) {
      budget.limited=true
      return null
    }
    budget.points+=route.fit.points.length
    return route.fit
  }
  function start(index:number,transfer:FittedApproach):Chain {
    return {order:[index],transfers:[transfer],transferMm:transfer.lengthMm}
  }
  const measure=(run:RouteMotion[])=>measureCutSwaths(allowed,[run],'arc',cutWidthMm)
  const singles=entries.map((route,index)=>{
    const transfer=fitted(route,transferBudget)
    return transfer?start(index,transfer):null
  })

  const trimmed=runs.map(run=>reserveEnds(run,turnRadiusMm))
  const starts=trimmed.map(run=>run[0])
  const states=Array.from({length:1<<trimmed.length},()=>new Map<number,Chain>())
  const trimmedCuts=trimmed.map(measure)
  search(origin,heading,starts).forEach((route,index)=>{
    const transfer=fitted(route,transferBudget)
    if (transfer) states[1<<index].set(index,start(index,transfer))
  })
  const connections=new Map<number,(FittedApproach|null)[]>()
  function connectionsFrom(index:number) {
    const saved=connections.get(index)
    if (saved) return saved
    const exit=trimmed[index][trimmed[index].length-1]
    const leaving=motionDirection(exit,'end')
    const routes=leaving?search(world(exit.b),leaving,starts.map((start,target)=>target===index?null:start))
      .map(route=>fitted(route,transferBudget)):[]
    connections.set(index,routes)
    return routes
  }

  // A subset has the same cut for every order. Keep the cheapest path to each final run in that subset.
  for (const [mask,byEnd] of states.entries()) {
    if (mask===states.length-1) break
    for (const [last,chain] of byEnd) {
      connectionsFrom(last).forEach((transfer,next)=>{
        if (!transfer || mask&(1<<next)) return
        const nextState=states[mask|(1<<next)],travel=chain.transferMm+transfer.lengthMm
        const previous=nextState.get(next)
        if (!previous || travel<previous.transferMm) {
          nextState.set(next,{order:[...chain.order,next],transfers:[...chain.transfers,transfer],transferMm:travel})
        }
      })
    }
  }

  const fullExits=new Map<number,FittedApproach|null>(),trimmedExits=new Map<number,FittedApproach|null>()
  function exitFrom(index:number,reservedEnds:boolean) {
    if (!exit?.target) return null
    const cache=reservedEnds?trimmedExits:fullExits
    if (cache.has(index)) return cache.get(index)??null
    const run=(reservedEnds?trimmed:runs)[index]
    const last=run[run.length-1],leaving=motionDirection(last,'end')
    const fit=leaving?fitted(search(world(last.b),leaving,[exit.target])[0],exitBudget):null
    cache.set(index,fit)
    return fit
  }
  const best:{open:Score|null;withExit:ExitScore|null}={open:null,withExit:null}
  function better(next:Score,previous:Score|null) {
    return !previous || next.cutMm2>previous.cutMm2 || next.cutMm2===previous.cutMm2 && next.travelMm<previous.travelMm
  }
  function rank(candidates:ReadonlyMap<number,Chain>,cuts:RunCut[],reservedEnds:boolean) {
    const rings=cuts.flatMap(cut=>cut.swath)
    if (cuts.length>1) {
      const points=rings.reduce((sum,ring)=>sum+ring.length,0)
      if (swathWork+points>MAX_SWATH_WORK) {
        swathLimited=true
        return
      }
      swathWork+=points
    }
    const swath=cuts.length===1?rings:union(rings,FillRule.NonZero)
    const cutMm2=Math.abs(areaPaths(swath))
    if (!cutMm2) return
    const mowingMm=cuts.reduce((sum,cut)=>sum+cut.travelMm,0)
    for (const [last,chain] of candidates) {
      const score={...chain,swath,cutMm2,reservedEnds,travelMm:mowingMm+chain.transferMm}
      if (better(score,best.open)) best.open=score
      if (best.withExit && cutMm2<best.withExit.score.cutMm2) continue
      const transfer=exitFrom(last,reservedEnds)
      if (!transfer) continue
      const withExit={...score,travelMm:score.travelMm+transfer.lengthMm}
      if (better(withExit,best.withExit?.score??null)) best.withExit={score:withExit,transfer}
    }
  }
  singles.forEach((chain,index)=>{
    if (chain) rank(new Map([[index,chain]]),[measure(runs[index])],false)
  })
  for (const byEnd of states) {
    const first=byEnd.values().next().value
    if (first) rank(byEnd,first.order.map(index=>trimmedCuts[index]),true)
  }

  function publish(score:Score,limited:boolean):CorridorVisitPlan {
    return {...score,status:'ready',limited,order:score.order.map(index=>index+1),
      swath:score.swath.map(ring=>ring.map(world)),remainingMm2:Math.max(0,areaMm2-score.cutMm2)}
  }
  const limited=transferBudget.limited||swathLimited
  if (!best.open) return {status:limited?'search_limit':'no_entry'}
  const result:CorridorVisit=publish(best.open,limited)
  if (exit) {
    const exitLimited=limited||exitBudget.limited
    result.exit=best.withExit?{status:'ready',end:exit.end,plan:publish(best.withExit.score,exitLimited),transfer:best.withExit.transfer}:
      {status:!exit.target?'exit_clearance':exitLimited?'search_limit':'no_fit',end:exit.end}
  }
  return result
}
