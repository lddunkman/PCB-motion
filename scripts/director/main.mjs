import {makeTurn} from './turn.mjs'
import fs from 'node:fs'
import path from 'node:path'
import {parseCliArgs} from './silkreel/cli/src/args.ts'
import {parseKicadPcb} from '@silk-reel/ingest'
import {compileTimeline} from '@silk-reel/choreo'
import {renderFilm} from '@silk-reel/render-api'
import {fitZoom,makeCam,project,sampleShot} from './silkreel/choreo/src/trace/camera.ts'
import {entryPath,landLift} from './silkreel/choreo/src/trace/scene.ts'
import {direct} from './sequence.mjs'
const {input,out,config,draft}=parseCliArgs(process.argv.slice(2))
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'))
config.output.fps=draft?30:60
const board=input.endsWith(".pcb.json") ? read(input) : parseKicadPcb(fs.readFileSync(input,'utf8'),path.basename(input))
const bodies=read(path.join(path.dirname(input),'bodies.json'))
if(board.source.format==='easyeda-pro'){
  if(process.env.D_REFS){
    const mounted=new Set(read(process.env.D_REFS))
    board.footprints=board.footprints.filter(f=>mounted.has(f.ref))
  }
  for(const f of board.footprints) f.nativeBody=Object.hasOwn(bodies.byRef,f.ref)
}
const timeline=compileTimeline(board,config,bodies)
const plan=read(process.env.D_PLAN)
timeline.totalFrames=Math.round((plan.beats+(plan.introExtra||0))*60/plan.bpm*timeline.fps)
timeline.durationSeconds=timeline.totalFrames/timeline.fps
if(plan.coreFirst)plan.groups=[{refs:[timeline.scene.parts.find(p=>p.hero)?.ref]}]
const helpers={fitZoom,makeCam,project,sampleShot,entryPath,landLift}
let data=direct(timeline.scene,plan,helpers)
if(plan.coreFirst && data.events.some(e=>!e.inFrame)){
  process.env.D_WIDE='full'
  data=direct(timeline.scene,plan,helpers)
}
const report=out.replace(/\.mp4$/i,'.json')
fs.writeFileSync(report,JSON.stringify(data,null,2))
const usedRefs=data.events.filter(e=>e.native).map(e=>e.ref)
const approximate=data.events.filter(e=>!e.native).map(e=>e.ref)
fs.writeFileSync(out.replace(/\.mp4$/i,'.scene.json'),JSON.stringify({usedRefs,approximate,skipped:Object.keys(read(path.join(path.dirname(input),'bodies.json')).byRef).filter(r=>!usedRefs.includes(r))}))
if(!usedRefs.length)throw Error('No STEP geometry on selected side')
if(!process.env.D_SCAN){
  let film=timeline
  if(process.env.D_TURN){
    const {hero,start,end}=read(process.env.D_TURN)
    const second=compileTimeline(board,{...config,hero},bodies)
    if(second.scene.parts.find(p=>p.hero)?.ref!==hero)throw Error('Flip target mismatch')
    film=makeTurn(timeline,second,start,end)
    console.log('Turn',film.totalFrames,film.flip.front.scene.parts.length,film.flip.back.scene.parts.length)
  }
  await renderFilm({inputProps:{timeline:film,quality:draft?'draft':'final'},outputLocation:out,format:'mp4',audio:false,poster:false,
    onProgress:({pct})=>{if(pct%20===0)console.log(pct+'%')}})
}
