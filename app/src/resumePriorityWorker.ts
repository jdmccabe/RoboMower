import {buildResumePriority} from './resumePriority'
import type {ResumePriority} from './resumePriority'

export type ResumeRequest = Parameters<typeof buildResumePriority>
export type ResumeReply = {plan:ResumePriority}|{error:string}

self.onmessage = ({data}:MessageEvent<ResumeRequest>) => {
  try {
    self.postMessage({plan:buildResumePriority(...data)} satisfies ResumeReply)
  } catch (error) {
    self.postMessage({error:error instanceof Error ? error.message : 'Could not calculate resume priorities.'} satisfies ResumeReply)
  }
}
