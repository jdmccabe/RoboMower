import {buildApproachRoutes,buildDetourPreview} from './detourPreview'
import type {ApproachRoute,DetourPreview} from './detourPreview'
import {buildResumeTravelBudget} from './patternComparison'
import type {ResumeTravelBudget} from './patternComparison'

export type DetourRequest = Parameters<typeof buildDetourPreview>
export type DetourReply = {preview:DetourPreview}|{error:string}
export type ApproachRequest = {approach:Parameters<typeof buildApproachRoutes>}
export type ApproachReply = {approaches:ApproachRoute[]}|{error:string}
export type BudgetRequest = {budget:Parameters<typeof buildResumeTravelBudget>}
export type BudgetReply = {budget:ResumeTravelBudget}|{error:string}

self.onmessage = ({data}:MessageEvent<DetourRequest|ApproachRequest|BudgetRequest>)=>{
  try {
    if (Array.isArray(data)) self.postMessage({preview:buildDetourPreview(...data)} satisfies DetourReply)
    else if ('approach' in data) self.postMessage({approaches:buildApproachRoutes(...data.approach)} satisfies ApproachReply)
    else self.postMessage({budget:buildResumeTravelBudget(...data.budget)} satisfies BudgetReply)
  } catch (error) {
    self.postMessage({error:error instanceof Error ? error.message : 'Could not calculate the route preview.'} satisfies DetourReply)
  }
}
