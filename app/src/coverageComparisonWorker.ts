import {compareCutCoverage} from './coverageComparison'
import type {CutComparison} from './coverageComparison'

export type ComparisonRequest = Parameters<typeof compareCutCoverage>
export type ComparisonReply = {result:CutComparison}|{error:string}
self.onmessage=({data}:MessageEvent<ComparisonRequest>)=>{
  try {
    self.postMessage({result:compareCutCoverage(...data)} satisfies ComparisonReply)
  } catch (error) {
    self.postMessage({error:error instanceof Error?error.message:'Could not compare the saved cutting evidence.'} satisfies ComparisonReply)
  }
}
