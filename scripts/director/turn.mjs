// A short transition rendered from both native board scenes. Keep the mounted
// parts in first-face coordinates. Only the visible copper face changes.
export function makeTurn(first,second,start,end){
  const init=(tl,key,back)=>{
    tl.totalFrames=key.frames
    tl.durationSeconds=key.frames/tl.fps
    tl.scene.shots=key.shots
    tl.flipSeat=key.phase
    const a=tl.scene.acts
    if(back){
      a.draw=[0,.01];a.pour=[.01,.02];a.mask=[.02,.04];a.silk=[.04,.06]
      a.place=[.15,.85];a.reflow=[.85,.89];a.power=[.9,.95];a.hold=[.95,1]
      delete tl.scene.sign
    }
    for(const layer of tl.scene.layers)for(let i=0;i+6<layer.segs.length;i+=7){
      layer.segs[i+5]=-.09;layer.segs[i+6]=-.06
    }
  }
  init(first,start,false);init(second,end,true)
  const a=first.scene,b=second.scene
  if(Math.abs(a.material.pxPerMm-b.material.pxPerMm)>.0001)throw Error('Mismatched flip scales')
  b.meshes=a.meshes
  b.parts=a.parts.map(p=>({...p,t:-1,settle:-.9,led:undefined,enter:undefined}))
  const totalFrames=Math.round(4*60/130*first.fps)
  return {...first,scene:{...a,meshes:[]},totalFrames,durationSeconds:totalFrames/first.fps,flip:{front:first,back:second}}
}
