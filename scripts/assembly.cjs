/* EasyEDA Outfit STEP, in board coordinates, to grouped Silk Reel 0.1.0
 * bodies in each footprint's own coordinate frame. No intermediate STL. */
const fs=require('node:fs'), {createRequire}=require('node:module'),crypto=require('node:crypto')
const [cli,step,meta,dest]=process.argv.slice(2)
const manifest=JSON.parse(fs.readFileSync(meta,'utf8'))
const rows=new Map(manifest.parts.map(r=>[r[0],r]))
const hash=data=>crypto.createHash('sha256').update(data).digest('hex')
const encode=arr=>Buffer.from(arr.buffer,arr.byteOffset,arr.byteLength).toString('base64')
const raw=fs.readFileSync(step)
if(hash(raw)!==manifest.sha256)throw Error('Wrong STEP for placement manifest')
function ids(node){return [...node.meshes,...node.children.flatMap(ids)]}
function bounds(list){
 const lo=[Infinity,Infinity,Infinity],hi=lo.map(v=>-v)
 for(const m of list)m.attributes.position.array.forEach((v,i)=>{
  const k=i%3;lo[k]=Math.min(lo[k],v);hi[k]=Math.max(hi[k],v)
 })
 return [lo,hi]
}
async function main(){
 const oc=await createRequire(cli)('occt-import-js')()
 const step=oc.ReadStepFile(raw,{linearUnit:'millimeter',linearDeflectionType:'absolute_value',linearDeflection:.035,angularDeflection:.45})
 if(!step.success)throw Error('OpenCascade could not load STEP')
 const groups=new Map()
 function visit(node){
  const name=node.name.split('~')[0]
  if(name==='Board'||rows.has(name)){
   if(groups.has(name))throw Error('Duplicate group '+name)
   groups.set(name,ids(node).map(k=>step.meshes[k]))
  }else node.children.forEach(visit)
 }
 visit(step.root)
 const [low,high]=bounds(groups.get('Board')||[])
 if(!Number.isFinite(high[2])||high[2]<=low[2])throw Error('No PCB reference surface')
 // Some Outfit exports use the board corner as origin. Require the same
 // displacement in both the outline and several independent body centres.
 let dx=0,dy=0
 const pcb=require('node:path').join(require('node:path').dirname(meta),'current.pcb.json')
 if(fs.existsSync(pcb)){
  const {min,max}=JSON.parse(fs.readFileSync(pcb,'utf8')).bbox
  const delta=[(low[0]+high[0]-min.x-max.x)/2,(low[1]+high[1]+min.y+max.y)/2]
  if(Math.hypot(...delta)>.05){
   const offsets=[]
   for(const [ref,x,y] of rows.values()){
    const group=groups.get(ref)
    if(!group?.length)continue
    const [a,b]=bounds(group)
    offsets.push([(a[0]+b[0])/2-x*.0254,(a[1]+b[1])/2-y*.0254])
   }
   const matches=offsets.filter(d=>d.every((v,i)=>Math.abs(v-delta[i])<.1))
   if(matches.length>=3 && matches.length>offsets.length/2 &&
       Math.abs(high[0]-low[0]-max.x+min.x)<.15 && Math.abs(high[1]-low[1]-max.y+min.y)<.15){
    const median=k=>matches.map(d=>d[k]).sort((a,b)=>a-b)[Math.floor(matches.length/2)]
    dx=median(0);dy=median(1)
    console.log('Verified STEP offset (mm)',dx,dy)
   }
  }
 }
 const meshes=[],byRef=Object.create(null),known=new Map(),stats={}
 for(const [ref,xmil,ymil,rotation,side,model] of rows.values()){
  const group=groups.get(ref)
  if(!group?.length)continue
  const [min,max]=bounds(group),x=xmil*.0254+dx,y=ymil*.0254+dy
  if(![x,y,...min,...max].every(Number.isFinite)||x<min[0]-.6||x>max[0]+.6||y<min[1]-.6||y>max[1]+.6)throw Error('Check STEP registration '+ref)
  const pos=[],nor=[],col=[],idx=[],th=rotation*Math.PI/180,c=Math.cos(th),s=Math.sin(th),top=side===1
  const rot=(u,v,w)=>[c*u+s*v,s*u-c*v,top?w:-w]
  for(const m of group){
   const v=m.attributes.position.array,n=m.attributes.normal?.array,base=pos.length/3
   const color=m.color??[.57,.57,.57]
   for(let i=0;i<v.length;i+=3){
    pos.push(...rot(v[i]-x,v[i+1]-y,v[i+2]-(top?high[2]:low[2])))
    nor.push(...rot(n?.[i]??0,n?.[i+1]??0,n?.[i+2]??1))
    col.push(...color)
   }
   for(const j of m.index.array)idx.push(base+j)
   for(const face of m.brep_faces??[]){
    if(!face.color)continue
    for(let i=face.first*3;i<(face.last+1)*3;i++){
     const j=idx[idx.length-m.index.array.length+i]*3
     for(let k=0;k<3;k++)col[j+k]=face.color[k]
    }
   }
  }
  const [lo,hi]=bounds([{attributes:{position:{array:pos}}}])
  if(!idx.length||hi[2]<=0)throw Error('Empty/incorrect side '+ref)
  const key=JSON.stringify([model,side,idx.length,pos.length,...lo.concat(hi).map(v=>Math.round(v*100))])
  if(!known.has(key)||!model){
   known.set(key,meshes.length)
   meshes.push({pos:encode(new Float32Array(pos)),nor:encode(Int8Array.from(nor,v=>Math.round(v*127))),
    col:encode(Uint8Array.from(col,v=>Math.round(Math.max(0,Math.min(1,v))*255))),idx:encode(new Uint32Array(idx)),min:lo,max:hi})
  }
  byRef[ref]=known.get(key)
  stats[ref]={model,side,triangles:idx.length/3,solids:group.length,body:byRef[ref]}
 }
 if(!Object.keys(byRef).length)throw Error('No component groups matched')
 fs.writeFileSync(dest,JSON.stringify({meshes,byRef}))
 fs.writeFileSync(dest+'.report.json',JSON.stringify({sha256:manifest.sha256,stats,missing:[...rows.keys()].filter(k=>!(k in byRef))},null,2))
 console.log('STEP extracted:',Object.keys(byRef).length,'instances,',meshes.length,'distinct meshes')
}
main().catch(e=>{console.error(e);process.exitCode=1})
