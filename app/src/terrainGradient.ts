// This is the current data validator's limit, not a claimed IMU hardware limit.
export const terrainDisplayMaximumDeg=45

export function terrainGradient(slope:number|null,bearing:number|null,size:number){
  if(slope===null||!Number.isFinite(slope)||slope<0||slope>terrainDisplayMaximumDeg)return null
  const low=Math.round(255*(1-slope/terrainDisplayMaximumDeg))
  if(bearing===null||!Number.isFinite(bearing))return {low,direction:null,flat:slope===0}
  const angle=bearing*Math.PI/180,dx=Math.sin(angle),dy=Math.cos(angle)
  // Put the extrema at the tile's highest/lowest projected corners. This
  // keeps the high edge white even for diagonal directions and rotated maps.
  const extent=size*(Math.abs(dx)+Math.abs(dy))/2
  return {low,flat:slope===0,direction:{x1:size/2-dx*extent,y1:size/2-dy*extent,
    x2:size/2+dx*extent,y2:size/2+dy*extent}}
}
