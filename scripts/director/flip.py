"""Rotate a populated assembly about the PCB mid-plane in the WebGL pass."""


def turn_bundle(s):
    def edit(key, repl):
        nonlocal s
        if s.count(key) != 1:
            raise ValueError(("Turn shader anchor", key, s.count(key)))
        s = s.replace(key, repl)

    edit(
        "      build(tl);\n      const s = tl.scene;",
        """      const flip=tl.flip;
      const progress=frame/(tl.totalFrames-1);
      const reverse=progress>=.5;
      const phase=t=>.5-.5*Math.cos(Math.PI*Math.min(1,Math.max(0,t)));
      const theta=t=>Math.PI*phase(t);
      const turnCount=tl.totalFrames;
      tl=reverse?flip.back:flip.front;
      frame=tl.flipSeat*tl.totalFrames;
      build(tl);
      const s = tl.scene;""",
    )
    edit(
        "function handheld(tl, q) {",
        """function handheld(tl, q) {
  if(tl.flipCam)return tl.flipCam;""",
    )
    edit(
        "      const cam = makeCam(handheld(tl, p), W, H);",
        """      // Ease through the same edge-on pose from both coordinate systems.
      delete tl.flipCam;
      const pose=handheld(tl,p);
      const kTurn=phase(Math.abs(2*progress-1));
      const tween=(a,b)=>a+(b-a)*kTurn;
      const cx=extent.x+extent.w/2, cy=extent.y+extent.h/2;
      const wide=Math.min(.86,1280/extent.w,702/extent.h);
      const fx=tween(cx,pose.x),fy=tween(cy,pose.y);
      tl.flipCam={...pose,x:fx,y:fy,zoom:tween(wide,pose.zoom),yaw:tween(0,pose.yaw),
        tilt:tween(.31,pose.tilt),aperture:tween(.002,pose.aperture),focus:{x:fx,y:fy}};
      const cam = makeCam(handheld(tl, p), W, H);""",
    )
    edit(
        "      const region = regionFor(view, tallest, Math.max(mapTexel > 0 ? mapTexel : texelOf([cam], tallest), sweep > 1 ? texelOf(view, tallest) : 0));",
        """      const pitch=Math.max(extent.w/MW,extent.h/MH)*1.01;
      const region={x:cx-MW*pitch/2,y:cy-MH*pitch/2,w:MW*pitch,h:MH*pitch};""",
    )
    edit(
        '      const drawScene = (c, q, mode = "main") => {',
        """      const rotateRig=(base,angle)=>{
        // Premultiply the rigid model transform into the camera's column-major VP.
        const co=Math.cos(angle),si=Math.sin(angle),cz=-Math.max(1.5,m.thicknessPx)/2;
        const vp=new Float32Array(base.vp),v=base.vp;
        for(let i=0;i<4;i++){
          vp[i]=co*v[i]-si*v[8+i];
          vp[8+i]=si*v[i]+co*v[8+i];
          vp[12+i]=v[12+i]+cx*(v[i]-vp[i])+cz*(v[8+i]-vp[8+i]);
        }
        const x=base.pos[0]-cx,z=base.pos[2]-cz;
        return {...base,vp,pos:[cx+co*x-si*z,base.pos[1],cz+si*x+co*z]};
      };
      let turnSample=0;
      const drawScene = (c, q, mode = "main") => {""",
    )
    edit(
        '        if (wallCount > 0 && mode !== "shadow") {',
        """        const baseRig=c;
        const turnAngle=theta(progress+((turnSample+.5)/n-.5)*.44/(turnCount-1));
        if(mode==="main"){
          turnSample=(turnSample+1)%n;
          c=rotateRig(baseRig,turnAngle-(reverse?Math.PI:0));
        }
        if(reverse && mode!=="main")return;
        if (wallCount > 0 && mode !== "shadow") {""",
    )
    edit(
        "        if (boxCount + roundCount + valveCount + meshDraws.length > 0) {",
        """        // The populated first face remains fixed on the underside after 90 degrees.
        if(reverse)c=rotateRig(baseRig,turnAngle);
        if (boxCount + roundCount + valveCount + meshDraws.length > 0) {""",
    )
    edit(
        "      const mirrored = n > 1 && !tl.transparent;",
        "      const mirrored = n > 1 && !tl.transparent && !reverse && progress<.14;",
    )
    # The table-space contact map is valid only when the board is lying flat.
    # Do not project the mounted side's occlusion into the bare reverse face.
    edit("vec2 suv = uv + uKeyDir.xy", "uv=vec2(4.0); vec2 suv = uv + uKeyDir.xy")
    edit(
        "shadow = fx.g, head = fx.b;", "shadow = fx.g * step(0.5,uSolder), head = fx.b;"
    )
    edit(
        "float poured = smoothstep(uMaskFront, uMaskFront - uMaskSoft * 0.12, py);",
        "float poured = 1.0;",
    )
    edit(
        "float face = uMaskOn * max(",
        """col=mix(col,sub*(.61+.07*fibre)+vec3(.09,.044,.014)*band,1.-smoothstep(.06,.59,abs(V.z)));
  float face = uMaskOn * max(""",
    )
    return s
