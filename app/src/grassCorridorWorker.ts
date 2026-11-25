import {buildGrassCorridor} from './grassCorridor'
import type {GrassCorridor} from './grassCorridor'

export type CorridorRequest = Parameters<typeof buildGrassCorridor>
export type CorridorReply = {draft:GrassCorridor}|{error:string}

self.onmessage=({data}:MessageEvent<CorridorRequest>)=>{
  try {
    self.postMessage({draft:buildGrassCorridor(...data)} satisfies CorridorReply)
  } catch (error) {
    self.postMessage({error:error instanceof Error ? error.message : 'Could not calculate the grass corridor.'} satisfies CorridorReply)
  }
}
