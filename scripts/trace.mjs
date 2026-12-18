import {registerHooks} from 'node:module'
import {pathToFileURL} from 'node:url'
// The adapter only changes this process's in-memory timeline, never the package on disk.
const cli=pathToFileURL(process.argv[1]).href
function motion(tl) {
  const s=tl.scene, shots=s.shots;
  if (!s.film || !shots.length || !s.board.length) throw Error('No 3D trace scene available');
  const xs=[],ys=[];
  for (const ring of s.board) for(let i=0;i<ring.length;i+=2){xs.push(ring[i]);ys.push(ring[i+1])}
  const range=a=>a.reduce(([lo,hi],v)=>[Math.min(lo,v),Math.max(hi,v)],[Infinity,-Infinity])
  const [l,r]=range(xs),[u,d]=range(ys)
  const x=(l+r)/2,y=(u+d)/2,z=Math.min(1780/(r-l),940/(d-u))
  if(!Number.isFinite(z))throw Error('Board outline unavailable')
  const overhead={t:0,x,y,zoom:z,tilt:0,yaw:0,fov:0.42,focus:{x,y},shift:0,aperture:0,light:'sheen'}
  if(process.env.PCB_HYBRID==='1'){
    const next=shots.find(a=>a.cut && a.t>.085)
    if(!next)throw Error('Opening shot not found')
    const mid=Math.min(.051,next.t*.37)
    s.shots=[overhead,{...overhead,t:mid},
      {...overhead,t:next.t-.0001,tilt:1.01,yaw:-.37,zoom:z*1.52,aperture:.018},
      ...shots.filter(a=>a.t>=next.t)]
    // Keep already routed copper visible throughout the handoff.
    for(const layer of s.layers)for(let i=0;i+6<layer.segs.length;i+=7){
      layer.segs[i+5]=-.09;layer.segs[i+6]=-.06
    }
  }
  // End on the complete populated board, retaining the last shot's orientation.
  const start=s.shots.filter(a=>a.cut&&a.t>.7&&a.t<.88).at(-1)
  if(start){
    const yaw=Math.round(start.yaw/Math.PI)*Math.PI-.09
    const wide={...overhead,zoom:z*.85,yaw,tilt:.54,light:'sheen',fov:.32}
    s.lockup=undefined
    s.shots=[...s.shots.filter(a=>a.t<start.t),{...start,ease:undefined,shift:0,tilt:Math.min(1.15,start.tilt),aperture:.055},
      {...wide,t:.952},{...wide,t:1}]
  }
  console.log('Opening camera', JSON.stringify(s.shots[0]))
}
registerHooks({load(url,ctx,next){
  const res=next(url,ctx)
  if(url!==cli)return res
  const marker='const timeline = compileTimeline(board, config, loaded?.bodies);'

  let src=res.source.toString()
  let init='',verify=''
  if(process.env.PCB_BODIES){
    const m='const body = {\n      x: m.x,'
    if(!src.includes(m))throw Error('Silk Reel scene interface differs')
    src=src.replace(m,'const body = {\n      placementRef: pt.ref, x: m.x,')
      .replace('const source = pt.kind === "led" && Math.max(pt.w, pt.h) <= 2.2 ? void 0 : bodies?.byRef[pt.ref];','const source = bodies?.byRef[pt.ref];')
      .replace('const loaded = models ===','let loaded = models ===')
    init=`
      const nativeFS=await import('node:fs');
      const nativeBodies=JSON.parse(nativeFS.readFileSync(process.env.PCB_BODIES,'utf8'));
      loaded={bodies:nativeBodies,missing:[],misplaced:[]};
    `
    verify=`
      const usedRefs=timeline.scene.parts.filter(p=>p.mesh&&p.placementRef).map(p=>p.placementRef);
      const skipped=Object.keys(nativeBodies.byRef).filter(ref=>!usedRefs.includes(ref));
      const approximate=timeline.scene.parts.filter(p=>!p.mesh&&p.placementRef).map(p=>p.placementRef);
      const report={usedRefs,skipped,approximate,meshCount:timeline.scene.meshes.length};
      nativeFS.writeFileSync(process.env.PCB_RENDER_REPORT,JSON.stringify(report,null,2));
      console.log('Native STEP scene:',usedRefs.length,'references. Other side or skipped:',skipped.length,'Estimated:',approximate);
      if(!usedRefs.length)throw Error('No native parts in rendered scene')
    `
  }
  if(!src.includes(marker))throw Error('Expected silk-reel 0.1.0')
  return {...res,source:src.replace(marker,()=> init+'config.output.fps=Number(process.env.PCB_FPS||60);'+marker+'('+motion.toString()+')(timeline);'+verify)}
}})
