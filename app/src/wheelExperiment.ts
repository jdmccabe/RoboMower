// Local, blade-off simulator only. Distances in metres, time in seconds.
// These coefficients are hypotheses. No physical actuation or route credit.
export type Patch='firm'|'mud'|'grass'|'rut'|'hung'
export type Scene={slope:number;left:number;right:number;patch:Patch;margin:number}
export const tactics=['Pivot left','Pivot right','Back then left','Back then right','Rock then back'] as const
type Tactic=typeof tactics[number]
type Wheel={fill:number;spin:number;rut:number}
export type SimulatedReading={seconds:number;x:number;y:number;yawDegrees:number;left:number;right:number}
const clamp=(x:number)=>Math.max(0,Math.min(1,x))
const dt=.05,track=.4,rad=Math.PI/180

export function compareEscape(scene:Scene,tactic:Tactic,observe?:(row:SimulatedReading)=>void){
  const {slope,left,right,patch,margin}=scene
  if(![slope,left,right,margin].every(Number.isFinite)||slope<0||slope>30||
     left!==clamp(left)||right!==clamp(right)||margin<0||margin>1)throw Error('Invalid wheel experiment')
  const wheel=(fill:number):Wheel=>({fill,spin:0,rut:patch==='rut'?.04:0})
  const L=wheel(left),R=wheel(right),grade=Math.tan(slope*rad)
  let x=0,y=0,yaw=0,time=0,sliding=0
  const path=[[x,y]]
  const finish=(outcome:string)=>({tactic,outcome,L,R,x,y,yaw:yaw/rad,time,sliding,path})
  if(margin===0)return finish('Boundary hold')
  const side=tactic.endsWith('left')?-1:1
  let phase=tactic.startsWith('Pivot')?'pivot':tactic.startsWith('Rock')?'rock':'reverse'
  let stagnant=0,phaseTime=0
  function change(next:string){phase=next;phaseTime=0;stagnant=0}
  // Compare all tactics against the same goal. Start nose downhill at x=0.
  // The edge already includes the body allowance. No recovery outside it.
  for(let step=0;step<300;step++){
    if(phase==='rock'&&phaseTime>=1.5)change('reverse')
    if(phase==='reverse'&&x<=-.55)change('pivot')
    if(phase==='pivot'&&side*yaw>=Math.PI-.07)change('depart')
    const pivot=phase==='pivot'
    const request=pivot?.12:phase==='reverse'?-.15:phase==='rock'?(phaseTime<.75?-.12:.12):.16
    const a=pivot?side*request:request,b=pivot?-side*request:request
    const c=Math.cos(yaw),s=Math.sin(yaw)
    // Gravity along and across the chassis. Rear load decreases nose-down.
    const rear=.7-.3*grade*c
    const delta=.28*grade*s
    const grass=patch==='grass'&&x>-.18
    function advance(w:Wheel,cmd:number,normal:number,contactX:number){
      const soft=(patch==='mud'||patch==='rut')&&contactX>-.4
      const mu=(soft?.40:.60)*(1-.55*w.fill)
      const demand=(pivot?.085:.035)+(grass?(pivot?.21:cmd>0?.30:.025):0)+w.rut*3
      const effort=Math.hypot((Math.sign(cmd)*demand-grade*c)/normal,grade*s)
      const progress=patch==='hung'?0:clamp((mu-effort)/(.24*mu))
      const wasted=Math.abs(cmd)*(1-progress)*dt
      w.spin+=wasted
      w.fill=clamp(w.fill+(soft?1.6*(1-w.fill):-.75*w.fill)*Math.abs(cmd)*dt)
      w.rut=soft?Math.max(0,w.rut+.24*wasted-.18*progress*Math.abs(cmd)*dt):0
      return {speed:cmd*progress,grip:mu*normal}
    }
    const l=advance(L,a,rear-delta,x+track*s/2),r=advance(R,b,rear+delta,x-track*s/2)
    const v=(l.speed+r.speed)/2,dyaw=(l.speed-r.speed)*dt/track
    const drift=patch==='hung'?0:Math.max(0,grade-(l.grip+r.grip)/2)*dt
    const mid=yaw+dyaw/2
    x+=v*dt*Math.cos(mid)+drift;y+=v*dt*Math.sin(mid);yaw+=dyaw
    sliding+=drift;time+=dt;phaseTime+=dt;path.push([x,y])
    // Here the wheel rims follow the setpoints even if the chassis stalls.
    // The observer can replay this assumption without reading ground-truth spin.
    observe?.({seconds:time,x,y,yawDegrees:yaw/rad,left:a,right:b})
    if(x>=margin)return finish('Boundary hold')
    if(Math.abs(y)>.35)return finish('Side drift hold')
    if(Math.max(L.rut,R.rut)>.065)return finish('Digging hold')
    if(phase==='depart'&&x<=-.75&&Math.cos(yaw)<-.95)return finish('Cleared')
    const progress=pivot?side*dyaw:Math.sign(request)*(v*dt+drift*c)
    stagnant=progress<(pivot?.004:.001)?stagnant+dt:0
    if(stagnant>=1)return finish('No progress')
  }
  return finish('Time limit')
}
