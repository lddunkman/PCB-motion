"""Local Silk Reel 0.1.0 WebGL modification. Regenerate from the upstream bundle each build."""


def build_tin(original, target, from_left=False, beats=33):
    s = original.read_text(encoding="utf8")

    def change(key, value, count=1):
        nonlocal s
        if s.count(key) != count:
            raise RuntimeError("Unexpected renderer: " + key)
        s = s.replace(key, value)

    change("const airborne = {", "let tinTime=0; const airborne = {")
    change(
        "const maskSpan = span(acts.mask);",
        "tinTime=Math.max(0,Math.min(1,(33*p-25.7)/6.3)); const maskSpan = span(acts.mask);",
    )
    change("33*p-25.7", f"{int(beats)}*p-{int(beats) - 7.3:.1f}")
    change("uniform float uBody;", "uniform float uBody; uniform float uTinTime;")
    change(
        '.f("uBody", xl.look.body)', '.f("uBody", xl.look.body).f("uTinTime",tinTime)'
    )
    # A strip softbox travels from the WiFi module toward the input connector.
    change(
        "vec3 col = mix(baseSub, baseCu, cu);",
        """
  float tinSurface=0.0;
  if(uTinTime>0.0){
    float axis = plane.x + 0.23*(plane.y-486.0);
    float gap = axis-mix(2100.0,-180.0,uTinTime);
    vec2 lip = gradC(tTop,1,1.75,0.8)*0.55 + gradC(tTop,1,3.0,1.65)*0.24;
    vec3 nTin = normalize(vec3(-lip.x,lip.y,1.0)+vec3(0.32*Ncu.xy,0.0));
    vec3 reflected = reflect(-V,nTin);
    float stripe = gap+92.0*reflected.x+32.0*reflected.y;
    float keyTin = exp(-sq(stripe/112.0))+0.65*exp(-sq((stripe-122.0)/27.0));
    float coverage = smoothstep(-125.0,24.0,gap)*(1.0-fingers)*(1.0-hole);
    vec3 alloy = shade(nTin,V,vec3(0.74,0.79,0.86),1.0,0.24,0.04);
    float edgeTin=clamp(dot(lip,vec2(0.60,-0.78)),-0.85,0.85);
    alloy = alloy*0.62 + vec3(0.76,0.87,1.0)*(0.083+0.82*keyTin+0.18*max(0.0,edgeTin));
    alloy *= 1.0+0.73*edgeTin;
    tinSurface=coverage*pad;
    basePad=mix(basePad,alloy,coverage);
  }
  vec3 col = mix(baseSub, baseCu, cu);""",
    )
    change(
        "float alpha = clamp(max(max(area",
        """
  float tinLuma=dot(col,vec3(0.30,0.58,0.12));
  col=mix(col,vec3(0.82,0.93,1.07)*tinLuma,tinSurface*0.94);
  float alpha = clamp(max(max(area""",
    )
    change(
        "o = vec4((col * uBody + emit",
        """
  if(uTinTime>0.0){
    float offsetTin=vW.x+0.23*(-vW.y-486.0)-mix(2100.0,-180.0,uTinTime);
    float stripeTin=offsetTin+95.0*reflect(-V,N).x;
    float shine=exp(-sq(stripeTin/130.0))+0.45*exp(-sq((stripeTin-130.0)/33.0));
    col+=vec3(0.81,0.91,1.0)*shine*(0.018+0.23*metal)*(0.2+0.8*max(N.z,0.0));
  }
  o = vec4((col * uBody + emit""",
        2,
    )
    if from_left:
        change("mix(2100.0,-180.0,uTinTime)", "mix(-180.0,2100.0,uTinTime)", 3)
        change("smoothstep(-125.0,24.0,gap)", "smoothstep(-125.0,24.0,-gap)")
    # Use a broad satin reflection on a module's large horizontal steel lid.
    import os

    if os.getenv("PCB_SATIN_LID") == "1":
        change(
            "if (gold > 0.5) col = mix(col, shade(N, V, alb * 0.85",
            """
  if (gHero > 0.5 && metal > 0.5 && gold < 0.5 && N.z > 0.96 && vL.z > 0.88) {
    vec3 R = reflect(-V,N);
    float band = exp(-sq((R.x+0.38*R.y+0.8*vQ.x-0.4*vQ.y-0.28)/0.36));
    float edge = smoothstep(0.18,0.68,abs(R.y-0.3*R.x));
    float grain = fineGrain(vW.xy);
    vec3 satin = vec3(0.122,0.133,0.148)*(0.49+0.28*edge+0.63*band+0.055*grain);
    float ink = marking(vQ);
    col = mix(satin, vec3(0.048,0.053,0.056),0.83*ink)*(1.0-0.70*gDim);
  }
  if (gold > 0.5) col = mix(col, shade(N, V, alb * 0.85""",
        )
    target.write_text(
        "// PCB Motion modification: solder and softbox pass\n" + s, encoding="utf8"
    )
