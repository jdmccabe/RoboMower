import {replayDeadReckoning} from './deadReckoningReplay'
import type {DeadReckoningReplay,ReplayInput} from './deadReckoningReplay'

export type ReplayReply = {result:DeadReckoningReplay}|{error:string}

self.onmessage=({data}:MessageEvent<ReplayInput>)=>{
  try {
    self.postMessage({result:replayDeadReckoning(data)} satisfies ReplayReply)
  } catch (error) {
    self.postMessage({error:error instanceof Error ? error.message : 'The motion replay could not run.'} satisfies ReplayReply)
  }
}
