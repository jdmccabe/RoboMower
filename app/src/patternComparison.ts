import {areaPaths, EndType, FillRule, inflatePaths, intersect, JoinType, union} from 'clipper2-ts'
import type {Path64, Paths64, Point64} from 'clipper2-ts'
import type {ContourRunPlan, ContourTurnOptions} from './contourRuns.ts'
import type {ResumePriority} from './resumePriority.ts'
import {length, RouteGeometryLimit, samePoint} from './routeClearance.ts'
import {motionChords,motionDirection} from './routeMotion.ts'
import type {RouteMotion} from './routeMotion.ts'
import {buildStripePreview} from './stripePreview.ts'
import {buildApproachRoutes} from './detourPreview.ts'
import type {ApproachRoute} from './detourPreview'
import {prepareWorkArea} from './workAreaGeometry.ts'
import type {MapFeature} from './SiteMapView'

type ResumeOptions = {plan:ResumePriority; budgetMm:number; rankStarts?:boolean}
export type ComparisonOptions = {cutWidthMm:number; stripeBearingDeg:number; resume?:ResumeOptions}
type PatternStats = {passes:number; runs:number; links:number; travelMm:number; cutMm2:number; repeatMm2:number; swath:Paths64}
type FittedEntry = {run:number; pass:number; offset:number}
export type ResumeStart = FittedEntry & {point:Point64;heading:Point64|null}
type ResumeScore = {travelMm:number; olderMm2:number; swath:Paths64; start:ResumeStart|null}
export type ResumeStats = ResumeScore & {unknownMm2:number|null}
type StartRanking = {best:ResumeStats; checked:number; available:number; starts:ResumeStart[]}
type ResumeRanking = {status:'ready'; contours:StartRanking; stripes:StartRanking} | {status:'limited'; reason:string}
export type ReadyResumeComparison = {status:'ready'; budgetMm:number; clearanceMm:number; turnRadiusMm:number; cutWidthMm:number; olderTargetMm2:number;
  contours:ResumeStats; stripes:ResumeStats; ranking?:ResumeRanking}
type ResumeComparison = ReadyResumeComparison | {status:'limited'; reason:string}
export type ReadyComparison = {status:'ready'; targetMm2:number; outsideLevelLoops:number;
  contours:PatternStats; stripes:PatternStats; stripeMotion:RouteMotion[][]; stripeStride:number; unfittedStripeSpans:number;
  resume?:ResumeComparison}
export type PatternComparison = ReadyComparison | {status:'limited'; reason:string}
type PatternSet<T> = {contours:T;stripes:T}
export type ResumePatternRuns = PatternSet<RouteMotion[][]>
type ResumeBudgetOptions = ContourTurnOptions & {starts:PatternSet<ResumeStart[]>;cutWidthMm:number;limitMm:number}
type BudgetStart = {approach:ApproachRoute;approachMm:number;cut:ResumeStats}
type BudgetPattern = {checked:number;noFit:number;overBudget:number;limited:number;best:BudgetStart|null}
export type ResumeTravelBudget = PatternSet<BudgetPattern> & {limitMm:number;olderTargetMm2:number}

const MAX_STROKE_POINTS = 60_000
const MAX_SWATH_POINTS = 90_000
const MAX_RESUME_STARTS = 12

export function validCutWidth(cutWidthMm:number,clearanceMm:number) {
  return Number.isInteger(cutWidthMm) && cutWidthMm>=50 && cutWidthMm<=1000 && cutWidthMm<=2*clearanceMm
}

function checkCutWidth(cutWidthMm:number,clearanceMm:number) {
  if (!validCutWidth(cutWidthMm,clearanceMm)) {
    throw new Error('Use a cutter width of 0.05–1 m that fits within the footprint clearance diameter.')
  }
}

export function measureCutSwaths(allowed:Paths64,runs:RouteMotion[][],linkKind:RouteMotion['kind']|null,widthMm:number,maxTravelMm=Infinity):PatternStats {
  let travelMm=0, passes=0, links=0, sumMm2=0, strokePoints=0, swathPoints=0
  const cut:Paths64=[]
  let stroke:Path64=[]
  function finishPass() {
    if (stroke.length>=2) {
      const closed=samePoint(stroke[0],stroke[stroke.length-1])
      const swept=inflatePaths([stroke],widthMm/2,JoinType.Round,closed?EndType.Joined:EndType.Round,2,1)
      const clipped=intersect(swept,allowed,FillRule.NonZero)
      swathPoints+=clipped.reduce((sum,path)=>sum+path.length,0)
      if (swathPoints>MAX_SWATH_POINTS) throw new RouteGeometryLimit('The cutter swaths exceeded the calculation limit.')
      sumMm2+=Math.abs(areaPaths(clipped))
      cut.push(...clipped)
      passes++
    }
    stroke=[]
  }
  function appendPoint({x,y}:Point64) {
    const point={x:Math.round(x),y:Math.round(y)}
    if (stroke.length && samePoint(stroke[stroke.length-1],point)) return
    if (++strokePoints>MAX_STROKE_POINTS) throw new RouteGeometryLimit('The cutting passes exceeded the calculation limit.')
    stroke.push(point)
  }
  for (const run of runs) {
    for (const motion of run) {
      if (travelMm>=maxTravelMm) break
      const {points}=motionChords(motion)
      const arcStep=motion.kind==='arc'?motion.radiusMm*Math.abs(motion.angle)/(points.length-1):null
      const cutting=motion.kind!==linkKind
      if (cutting) appendPoint(points[0])
      else {
        links++
        finishPass()
      }
      for (let i=1;i<points.length;i++) {
        const a=points[i-1],b=points[i]
        const distance=arcStep??length(a,b),remaining=maxTravelMm-travelMm
        const taken=Math.min(distance,remaining)
        travelMm=taken===remaining?maxTravelMm:travelMm+taken
        if (cutting) {
          const fraction=taken<distance?taken/distance:1
          appendPoint(fraction===1?b:{x:a.x+(b.x-a.x)*fraction,y:a.y+(b.y-a.y)*fraction})
        }
        if (travelMm>=maxTravelMm) break
      }
    }
    finishPass()
  }
  const swath=union(cut,FillRule.NonZero)
  const cutMm2=Math.abs(areaPaths(swath))
  return {passes,runs:runs.length,links,travelMm,cutMm2,repeatMm2:Math.max(0,sumMm2-cutMm2),swath}
}

function resumeScorer(allowed:Paths64,origin:Point64,plan:ResumePriority,widthMm:number) {
  const older:Paths64=[],unknown:Paths64=[]
  for (const target of plan.targets) {
    const group=target.kind==='older'?older:unknown
    for (const path of target.paths) group.push(path.map(([x,y])=>({x:x-origin.x,y:y-origin.y})))
  }
  const overlap=(swath:Paths64,targets:Paths64)=>Math.abs(areaPaths(intersect(swath,targets,FillRule.NonZero)))
  function score(runs:RouteMotion[][],linkKind:RouteMotion['kind'],start:ResumeStart|null,budgetMm:number):ResumeScore {
    const motions=start?[runs[start.run-1].slice(start.offset)]:[]
    const {travelMm,swath}=measureCutSwaths(allowed,motions,linkKind,widthMm,budgetMm)
    return {travelMm,swath,olderMm2:overlap(swath,older),start}
  }
  function withUnknown(sample:ResumeScore):ResumeStats {
    return {...sample,unknownMm2:unknown.length || plan.unknownMm2===0 ? overlap(sample.swath,unknown) : null}
  }
  return {score,withUnknown}
}

function describeStart(runs:RouteMotion[][],entry:FittedEntry):ResumeStart {
  const initial=runs[entry.run-1][entry.offset]
  return {...entry,point:initial.a,heading:motionDirection(initial)}
}

function measureResume(allowed:Paths64,origin:Point64,contours:RouteMotion[][],stripes:RouteMotion[][],
    widthMm:number,{clearanceMm,turnRadiusMm}:ContourTurnOptions,{plan,budgetMm,rankStarts}:ResumeOptions):ResumeComparison {
  const {score,withUnknown}=resumeScorer(allowed,origin,plan,widthMm)
  function firstRun(runs:RouteMotion[][],linkKind:RouteMotion['kind']):ResumeStats {
    const start=runs.length?describeStart(runs,{run:1,pass:1,offset:0}):null
    return withUnknown(score(runs,linkKind,start,budgetMm))
  }
  function rank(runs:RouteMotion[][],linkKind:RouteMotion['kind'],first:ResumeStats):StartRanking {
    const entries:FittedEntry[]=runs.slice(0,MAX_RESUME_STARTS).map((_,index)=>({run:index+1,pass:1,offset:0}))
    let available=runs.length
    for (const [index,run] of runs.entries()) {
      let pass=1
      for (let offset=1;offset<run.length;offset++) {
        if (run[offset-1].kind!==linkKind || run[offset].kind===linkKind) continue
        pass++
        available++
        if (entries.length<MAX_RESUME_STARTS) entries.push({run:index+1,pass,offset})
      }
    }
    let best:ResumeScore=first
    const starts=entries.map(entry=>describeStart(runs,entry))
    for (const start of starts.slice(1)) {
      const candidate=score(runs,linkKind,start,budgetMm)
      if (candidate.olderMm2>best.olderMm2) best=candidate
    }
    return {best:best===first?first:withUnknown(best),checked:starts.length,available,starts}
  }
  try {
    const result:ReadyResumeComparison={status:'ready',budgetMm,clearanceMm,turnRadiusMm,cutWidthMm:widthMm,olderTargetMm2:plan.olderMm2,
      contours:firstRun(contours,'link'),stripes:firstRun(stripes,'arc')}
    if (rankStarts) {
      try {
        result.ranking={status:'ready',contours:rank(contours,'link',result.contours),stripes:rank(stripes,'arc',result.stripes)}
      } catch (error) {
        if (!(error instanceof RouteGeometryLimit)) throw error
        result.ranking={status:'limited',reason:error.message}
      }
    }
    return result
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return {status:'limited',reason:error.message}
    throw error
  }
}

export function buildResumeTravelBudget(area:MapFeature,features:MapFeature[],origin:[number,number],plan:ResumePriority,
    runs:ResumePatternRuns,{starts,limitMm,cutWidthMm,clearanceMm,turnRadiusMm}:ResumeBudgetOptions):ResumeTravelBudget {
  if (!Number.isInteger(limitMm) || limitMm<1000 || limitMm>500_000) throw new Error('Use a total travel limit from 1 to 500 m.')
  checkCutWidth(cutWidthMm,clearanceMm)
  if (starts.contours.length>MAX_RESUME_STARTS || starts.stripes.length>MAX_RESUME_STARTS) {
    throw new Error('Use up to 12 checked starts per pattern.')
  }
  const {allowed,originX,originY}=prepareWorkArea(area,features)
  const {score,withUnknown}=resumeScorer(allowed,{x:originX,y:originY},plan,cutWidthMm)
  const entries=[...starts.contours,...starts.stripes]
  const finishes=entries.map(({point}):[number,number]=>[point.x+originX,point.y+originY])
  const approaches=buildApproachRoutes(area,features,origin,finishes,clearanceMm,
    {turnRadiusMm,headings:entries.map(start=>start.heading)},limitMm)

  function compare(pattern:keyof PatternSet<unknown>,offset:number,linkKind:RouteMotion['kind']):BudgetPattern {
    const checked=starts[pattern]
    const result:BudgetPattern={checked:checked.length,noFit:0,overBudget:0,limited:0,best:null}
    let best:{approach:ApproachRoute;approachMm:number;cut:ResumeScore}|null=null
    for (const [index,start] of checked.entries()) {
      const approach=approaches[offset+index]
      const fit=approach.status==='clear'?approach.fit:undefined
      if (approach.status==='search_limit' || fit?.status==='search_limit') result.limited++
      else if (approach.status==='over_budget' || fit?.status==='fitted' && fit.lengthMm>limitMm) result.overBudget++
      else if (fit?.status!=='fitted') result.noFit++
      else {
        try {
          const cut=score(runs[pattern],linkKind,start,limitMm-fit.lengthMm)
          if (!best || cut.olderMm2>best.cut.olderMm2) best={approach,approachMm:fit.lengthMm,cut}
        } catch (error) {
          if (!(error instanceof RouteGeometryLimit)) throw error
          result.limited++
        }
      }
    }
    if (best) result.best={...best,cut:withUnknown(best.cut)}
    return result
  }
  return {limitMm,olderTargetMm2:plan.olderMm2,contours:compare('contours',0,'link'),
    stripes:compare('stripes',starts.contours.length,'arc')}
}

export function comparePatterns(allowed:Paths64,plan:ContourRunPlan,spacingMm:number,turns:ContourTurnOptions,
    outsideLevelLoops:number,{cutWidthMm,stripeBearingDeg,resume}:ComparisonOptions):PatternComparison {
  checkCutWidth(cutWidthMm,turns.clearanceMm)
  if (!Number.isFinite(stripeBearingDeg) || stripeBearingDeg<0 || stripeBearingDeg>=360) {
    throw new Error('Use a stripe bearing from 0° up to 360°.')
  }
  if (resume && (!Number.isInteger(resume.budgetMm) || resume.budgetMm<1000 || resume.budgetMm>500_000)) {
    throw new Error('Use a resume comparison distance from 1 to 500 m.')
  }
  if (plan.limited) return {status:'limited',reason:'The contour turns exceeded the calculation limit.'}
  try {
    const stripe=buildStripePreview(allowed,spacingMm,stripeBearingDeg,turns)
    const contourMotion=plan.runs.map(run=>run.motion)
    const contours=measureCutSwaths(allowed,contourMotion,'link',cutWidthMm)
    const stripes=measureCutSwaths(allowed,stripe.motion,'arc',cutWidthMm)
    return {status:'ready',targetMm2:Math.abs(areaPaths(allowed)),outsideLevelLoops,contours,stripes,
      stripeMotion:stripe.motion,stripeStride:stripe.stride,unfittedStripeSpans:stripe.unfittedSpans,
      resume:resume?measureResume(allowed,plan.origin,contourMotion,stripe.motion,cutWidthMm,turns,resume):undefined}
  } catch (error) {
    if (error instanceof RouteGeometryLimit) return {status:'limited',reason:error.message||'The pattern comparison exceeded the calculation limit.'}
    throw error
  }
}
