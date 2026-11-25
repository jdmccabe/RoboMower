export type Bounds = [number, number, number, number]
export type Camera = {x: number; y: number; width: number; height: number}

export function fitBounds(bounds: Bounds): Camera {
  const [left, top, right, bottom] = bounds
  const width = right - left, height = bottom - top
  const pad = Math.max(width, height, 1) * 0.06
  return {x: left - pad, y: top - pad, width: width + 2 * pad, height: height + 2 * pad}
}

export function zoomCamera(camera: Camera, factor: number, anchor?:[number,number]): Camera {
  const width = camera.width * factor, height = camera.height * factor
  if(anchor)return {...camera,x:anchor[0]-(anchor[0]-camera.x)*factor,
    y:anchor[1]-(anchor[1]-camera.y)*factor,width,height}
  return {...camera, x: camera.x + (camera.width - width) / 2,
    y: camera.y + (camera.height - height) / 2, width, height}
}

export function projectPoint(point:[number,number], camera:Camera, width:number, height:number) {
  const scale=Math.min(width/camera.width,height/camera.height)
  // Native EPOS y increases north. Match the SVG's north-up screen reflection.
  return {x:(point[0]-camera.x)*scale+(width-camera.width*scale)/2,
    y:height-((point[1]-camera.y)*scale+(height-camera.height*scale)/2)}
}

export function includePoints(bounds:Bounds, points:[number,number][]):Bounds {
  return points.reduce<Bounds>((b,[x,y])=>[Math.min(b[0],x),Math.min(b[1],y),Math.max(b[2],x),Math.max(b[3],y)],bounds)
}
