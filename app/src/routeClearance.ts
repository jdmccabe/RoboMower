import {area as signedArea,pointInPolygon,PointInPolygonResult} from 'clipper2-ts'
import type {Paths64,Point64,Rect64} from 'clipper2-ts'

export type Edge = {a:Point64;b:Point64;bounds:Rect64}
export const MAP_ROUNDING_MARGIN_MM=2
const MAX_EDGE_CHECKS=25_000_000

export const samePoint=(a:Point64,b:Point64)=>a.x===b.x && a.y===b.y
export const length=(a:Point64,b:Point64)=>Math.hypot(a.x-b.x,a.y-b.y)
export const extent=(a:Point64,b:Point64,pad=0):Rect64=>({
  left:Math.min(a.x,b.x)-pad,top:Math.min(a.y,b.y)-pad,right:Math.max(a.x,b.x)+pad,bottom:Math.max(a.y,b.y)+pad,
})
export const overlaps=(a:Rect64,b:Rect64)=>a.left<=b.right && a.right>=b.left && a.top<=b.bottom && a.bottom>=b.top
export const contains=(r:Rect64,p:Point64)=>r.left<=p.x && p.x<=r.right && r.top<=p.y && p.y<=r.bottom
const cross=(a:Point64,b:Point64,c:Point64)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x)
const straddles=(a:number,b:number)=>(a<=0 && b>=0) || (a>=0 && b<=0)

export function edges(paths:Paths64):Edge[] {
  return paths.flatMap(path=>path.flatMap((a,i)=>{
    const b=path[(i+1)%path.length]
    return samePoint(a,b)?[]:[{a,b,bounds:extent(a,b)}]
  }))
}

function pointDistanceSquared(p:Point64,a:Point64,b:Point64) {
  const dx=b.x-a.x,dy=b.y-a.y
  const span=dx*dx+dy*dy
  const t=span ? Math.max(0,Math.min(1,((p.x-a.x)*dx+(p.y-a.y)*dy)/span)) : 0
  return (p.x-a.x-t*dx)**2+(p.y-a.y-t*dy)**2
}

export function edgeDistanceSquared(a:Point64,b:Point64,bounds:Rect64,edge:Edge) {
  const {a:c,b:d}=edge
  if (overlaps(bounds,edge.bounds) && straddles(cross(a,b,c),cross(a,b,d)) && straddles(cross(c,d,a),cross(c,d,b))) return 0
  return Math.min(pointDistanceSquared(a,c,d),pointDistanceSquared(b,c,d),pointDistanceSquared(c,a,b),pointDistanceSquared(d,a,b))
}

export class RouteGeometryLimit extends Error {}

export function areaClearance(paths:Paths64) {
  const boundary=edges(paths)
  const rings=paths.map(path=>({path,sign:Math.sign(signedArea(path))}))
  let checked=0
  return {
    inside(point:Point64) {
      let winding=0
      for (const {path,sign} of rings) {
        const result=pointInPolygon(point,path)
        if (result===PointInPolygonResult.IsOn) return false
        if (result===PointInPolygonResult.IsInside) winding+=sign
      }
      return winding!==0
    },
    clear(a:Point64,b:Point64,radius:number) {
      const bounds=extent(a,b),nearby=extent(a,b,radius),limit=radius**2
      for (const edge of boundary) {
        if (++checked>MAX_EDGE_CHECKS) throw new RouteGeometryLimit()
        if (overlaps(nearby,edge.bounds) && edgeDistanceSquared(a,b,bounds,edge)<=limit) return false
      }
      return true
    },
  }
}
