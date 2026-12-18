// PCB Motion director. Coordinates in Silk Reel scene pixels, time in beats.
export function direct(s,{groups,beats:B,coreFirst=false,introExtra=0},{fitZoom,entryPath,landLift,makeCam,project,sampleShot}){
  const W=1920,H=1080, parts=s.parts.filter(p=>p.kind!=='pin')
  const byRef=new Map(parts.map(p=>[p.ref,p]))
  const refs=groups.flatMap(g=>g.refs)
  if(new Set(refs).size!==refs.length || refs.some(r=>!byRef.has(r)))throw Error('Missing or repeated anchor')
  const anchors=refs.map(r=>byRef.get(r))
  const dist=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y)
  const near=new Map(parts.map(p=>[p,anchors.reduce((a,b)=>dist(p,a)<dist(p,b)?a:b)]))
  const corners=p=>[-1,1].flatMap(i=>[-1,1].flatMap(j=>[0,p.z].map(z=>{
    const c=Math.cos(p.rot),d=Math.sin(p.rot)
    return [p.x+(c*i*p.w-d*j*p.h)/2,p.y+(d*i*p.w+c*j*p.h)/2,z]
  })))
  const outline=s.board.flatMap(r=>Array.from({length:r.length/2},(_,i)=>[r[2*i],r[2*i+1],0]))
  const shots=[]
  const trim=33-B
  if(trim<0||trim>10||(!coreFirst&&trim))throw Error('Unsupported beat count')
  function frame(beat,pts,tilt,yaw,max,cut=false,scale=1){
    const mid=k=>(Math.max(...pts.map(p=>p[k]))+Math.min(...pts.map(p=>p[k])))/2
    const x=mid(0),y=mid(1)-Math.max(...pts.map(p=>p[2]))*.28
    const a={t:beat/B,x,y,tilt,yaw,focus:{x,y},shift:0,aperture:.012,light:'sheen',fov:.42,ease:'inout',cut}
    a.zoom=scale*fitZoom(a,pts,W,H,.89,.83,.2,max)
    shots.push(a)
  }
  frame(0,outline,0,0,2)
  frame(1,outline,0,0,2)
  if(coreFirst){
    const hero=anchors[0]
    const far=Math.max(...parts.map(p=>dist(p,hero)))
    if(!hero)throw Error('Missing hero')
    const unit=(far||1)/17.810875384463102
    for(const p of parts){
      const radius=dist(p,hero)
      const beat=p===hero?5:Math.min(25,6+radius/unit)
      p.t=beat/B
      p.fall=(p===hero?1.9:Math.max(.48,Math.min(1.12,Math.max(p.w,p.h)/160)))/B
      p.settle=p.t+.23/B
      if(p.led)p.led.at=(B-6)/B
    }
    // Follow the expanding population front with one continuous camera move.
    const finish=Math.max(23.81,...parts.map(p=>p.t*B))
    const speed=(finish-5-trim)/(finish-5)
    const clock=b=>b<=5?b:b>=finish?b-trim:5+(b-5)*speed
    for(const [b,tilt,yaw,max,window] of [
      [3,.96,.49,3.8,0],[5.4,.83,.31,3.4,0],
      [9,.69,.12,2.55,2.4],[14,.92,-.07,2.05,3.2],
      [20,.85,-.32,2.05,3.6],[25.5,.71,-.48,2.5,3.6]]){
      const region=process.env.D_WIDE==='full'?parts:window?(process.env.D_WIDE?parts:parts.filter(p=>Math.abs(p.t*B-b)<window)):[hero]
      if(!region.length) region.push(parts.reduce((a,p)=>Math.abs(p.t*B-b)<Math.abs(a.t*B-b)?p:a))
      frame(clock(b),region.flatMap(corners),tilt,yaw,max,false,.94)
      delete shots.at(-1).ease
    }
    for(const p of parts){
      if(p===hero)continue
      p.t=clock(p.t*B)/B
      p.fall*=speed
      p.settle=p.t+.23/B
      if(p.led)p.led.at=(B-6)/B
    }
  }else for(const [index,g] of groups.entries()){
    const {refs:R,start,end,yaw,tilt}=g
    const members=parts.filter(p=>R.includes(near.get(p).ref))
    const pts=members.flatMap(corners)
    frame(start,pts,tilt,yaw,4.5,index!==0,.91)
    frame(end-.01,pts,tilt-.19,yaw-.35,5)
    for(const p of members){
      const anchor=near.get(p), main=anchor===p
      const d=(end-start-1.45)/Math.max(1,R.length-1)
      const land=R.length===1?end-1:start+1+R.indexOf(anchor.ref)*d
      const beat=main?land:Math.max(start+.55,land-.16-Math.min(1.4,dist(p,anchor)/165))
      p.t=beat/B
      p.fall=Math.min(beat-start-.03,p.hero ? 1.8 : main ? .85 : .47)/B
      p.settle=p.t+.23/B
      if(p.led)p.led.at=(B-6)/B
    }
  }
  const full=outline.concat(parts.flatMap(corners))
  frame(B-2,full,.52,-.09,2)
  frame(B,full,.52,-.09,2)
  if(shots.some((a,i)=>i&&a.t<=shots[i-1].t))throw Error('Invalid shot order')
  s.shots=shots
  delete s.lockup
  s.seat=parts.find(p=>p.hero).t
  const last=Math.max(...parts.map(p=>p.t))
  Object.assign(s.acts,{draw:[0,.66/B],pour:[.66/B,1.155/B],mask:[1.155/B,2.6/B],silk:[2.6/B,3/B],place:[3/B,last],reflow:[last,(B-6.5)/B],power:[(B-6)/B,(B-2)/B],hold:[(B-2)/B,1]})
  if(s.sign)s.sign.t=(B-6)/B
  for(const layer of s.layers)for(let i=0;i+6<layer.segs.length;i+=7){
    layer.segs[i+5]=-.09;layer.segs[i+6]=-.06
  }
  if(introExtra===5){
    const time=t=>{
      const b=t*B
      return (b<=1?4*b:b<=3?4+2*(b-1):b+5)/(B+5)
    }
    for(const a of shots)a.t=time(a.t)
    for(const p of parts){
      p.t=time(p.t);p.settle=time(p.settle);p.fall*=B/(B+5)
      if(p.led)p.led.at=time(p.led.at)
    }
    s.seat=time(s.seat)
    if(s.sign)s.sign.t=time(s.sign.t)
    for(const k in s.acts)if(Array.isArray(s.acts[k]))s.acts[k]=s.acts[k].map(time)
    B+=5
  }
  const events=[]
  for(const p of parts){
    delete p.enter
    const lift=landLift(p,s.material.pxPerMm)
    const way=entryPath(shots,W,H,p,lift)
    p.lift=way?.lift??lift
    if(way)p.enter=way.enter
    const camera=makeCam(sampleShot(shots,p.t),W,H)
    const inFrame=corners(p).every(v=>{
      const q=project(camera,...v)
      return q.w>0&&Math.abs(q.x)<1&&Math.abs(q.y)<1
    })
    events.push({ref:p.ref,anchor:near.get(p).ref,beat:p.t*B,begin:(p.t-p.fall)*B,inFrame,native:!!p.mesh})
  }
  for(const p of s.parts.filter(p=>p.kind==='pin')){
    for(const k of ['t','fall','settle','enter','lift'])p[k]=byRef.get(p.ref)[k]
  }
  console.log('Off frame:',events.filter(e=>!e.inFrame).map(e=>e.ref))
  return {shots,events:events.sort((a,b)=>a.beat-b.beat)}
}
