import {buildContourPreview} from './contourPreview'
import type {ContourPreview} from './contourPreview'

export type ContourRequest = Parameters<typeof buildContourPreview>
export type ContourReply = {preview: ContourPreview} | {error: string}

self.onmessage = ({data}: MessageEvent<ContourRequest>) => {
  let reply: ContourReply
  try {
    reply = {preview:buildContourPreview(...data)}
  } catch (error) {
    reply = {error:error instanceof Error ? error.message : 'Contour calculation failed.'}
  }
  self.postMessage(reply)
}
