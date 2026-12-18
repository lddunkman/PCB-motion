"""Studio lighting for the pinned Silk Reel renderer. Patch its temporary copy only."""


def relight(s, lighting="graphite", display=False):
    if lighting not in ("graphite", "pearl"):
        raise ValueError("Unknown studio lighting: " + lighting)
    mode = "0.0" if lighting == "graphite" else "1.0"

    def edit(key, val, n=1):
        nonlocal s
        if s.count(key) != n:
            raise ValueError([key, s.count(key)])
        s = s.replace(key, val)

    def after(key, val):
        edit(key, key + val)

    after("uniform float uBody;", " const float uStudio = " + mode + ";")
    after(
        "uniform vec3 uGround; uniform float uGroundOn;",
        " const float uStudio = " + mode + ";",
    )
    # Preserve the input palette on STEP assemblies with distinct face colours.
    after(
        "const zTop = mesh.max[2] - 0.02 * (mesh.max[2] - mesh.min[2]);",
        " const paint=bytes(mesh.col); const flatPaint=paint.every((v,i)=>v===paint[i%3]);",
    )
    edit(
        "col: upload2(g.ARRAY_BUFFER, bytes(mesh.col)),",
        "col: upload2(g.ARRAY_BUFFER, paint), flatPaint,",
    )
    after('P.mesh.f("uMin", ...d.min)', '.f("uFlatPaint",d.flatPaint?1:0)')
    after(
        "uniform sampler2D tAtlas; uniform vec2 uCell; uniform vec3 uMax;",
        " uniform float uFlatPaint;",
    )
    after(
        "vec2 uv = (p - uMap.xy) / uMap.zw;",
        """
    vec3 graphite = mix(vec3(.006,.010,.018),vec3(.029,.044,.068),0.58*pool+0.38*horizon);
    vec3 pearl = mix(vec3(.28,.335,.418),vec3(.61,.70,.81),.34*pool+.40*horizon+.18*near);
    col=mix(graphite,pearl,uStudio);
    """,
    )
    edit("0.92, 0.7, uGroundOn", "0.78, 0.45, uStudio")
    edit("Ff * 0.55 * uMirrorOn", "Ff * 0.28 * uMirrorOn")
    after(
        "vec3 col = mix(lam, cu, band);",
        """
    col=col*.56+sub*(.18+.28*max(dot(N,normalize(vec3(-.6,-.8,.25))),0.))*(.92+.1*fibre);
    """,
    )
    after(
        "maskC += maskBase * 0.1 * flux * uSolder;",
        """
    float wash=exp(-sq((plane.x-780.+0.34*(plane.y-480.))/560.));
    float bounceG=.82+.29*wash+.12*uStudio;
    float traceH=smoothstep(.08,.95,cu);
    vec3 coatTone=mix(vec3(.006,.052,.028),vec3(.014,.092,.047),traceH);
    coatTone*=mix(vec3(.86,1.,1.16),vec3(.95,1.,.90),uStudio);
    if(uMask.g<=max(uMask.b,uMask.r))coatTone=(uMask*.40+vec3(.012))*(.8+.42*traceH);
    float relief=clamp(dot(Nc,vec3(-.64,.77,.0)),-.75,.75);
    maskC=maskC*.63+coatTone*bounceG*(1.+.69*relief)*(.68+.32*sv)*(.97+.06*weave);
    """,
    )
    edit("col *= 1.0 - 0.9 * clamp(shadow", "col *= 1.0 - 0.69 * clamp(shadow")
    edit("col *= 1.0 - 0.8 * under;", "col *= 1.0 - 0.59 * under;")
    edit("0.5 + 0.05 * sin(length(vL.xy) * 160.0)", "0.44 + 0.018 * fineGrain(vW.xy)")
    edit(
        "o = vec4((col * uBody + emit",
        """
    // Two vertical softboxes and a broad skylight. Retain the native finish.
    vec3 reflStudio=reflect(-V,N);
    float topLight=max(N.z,0.);
    float keySoft=max(dot(N,normalize(vec3(-.62,-.80,.87))),0.);
    float backSoft=max(dot(N,normalize(vec3(.94,.28,.45))),0.);
    float stripHot=exp(-sq((reflStudio.x+.17*reflStudio.y+.22+.0012*(vW.x-935.))/.34));
    float stripRim=exp(-sq((reflStudio.x+.24*reflStudio.y-.76)/.15));
    float fres=pow(clamp(1.-dot(N,V),0.,1.),3.);
    vec3 lKey=mix(vec3(.94,1.,1.10),vec3(1.,.995,.98),uStudio);
    vec3 lRim=mix(vec3(.43,.75,1.11),vec3(.80,.91,1.),uStudio);
    float seatLight=.35+.65*smoothstep(.01,.56,vL.z);
    vec3 softbox=lKey*(.24+.25*uStudio+.68*keySoft+.33*topLight)+lRim*(.53*backSoft+.24*fres);
    vec3 plastic=alb*softbox+(.004+.013*stripHot+.021*stripRim+.015*fres)*lRim;
    vec3 platedLight=alb*(softbox*.117+.023+(.18*stripHot+.27*stripRim)*lKey+.055*fres*lRim);
    vec3 fillStudio=mix(plastic,platedLight,metal)*seatLight;
    if(gHero>.5 && metal>.5 && N.z>.96 && vL.z>.88)fillStudio*=.45;
    col=col*mix(.79,.48,metal)*max(.80,uBody)+fillStudio;
    o = vec4((col + emit""",
        2,
    )
    edit("1.0 - uNearDim.x * smoothstep", "1.0 - .20*uNearDim.x * smoothstep", 2)
    edit(
        "c = uTone == 1 ? neutral(c * uExposure) : uTone == 2 ? agx(c * uExposure) : aces(c * uExposure);",
        "c = aces(max(c,vec3(0.0))*1.18);",
    )
    edit(
        "c = smoothstep(0.0, 1.0, c * 0.96 + 0.02) * 0.92 + c * 0.08;",
        "c = mix(c,smoothstep(0.,1.,c),.086);",
    )
    edit("length(d) * 1.45), uVignette);", "length(d) * 1.45), .14);")
    # The original STEP uses flat gray for contacts and moulded packages alike.
    after(
        "bool can = kind == 2 && uMax.z > 3.0;",
        """
    if(uFlatPaint>.5){
    vec3 graphiteBody=vec3(.020,.022,.026);
    vec3 pins=vec3(.75,.78,.81);
    vec3 housing=vec3(.64,.62,.56);
    float h=vL.z;
    vec2 l=abs(vL.xy);
    if(kind==0 && gHero<.5){
       bool contact=uMax.z>4.? h<.13 : (uMax.y>2.5? l.y>.321 : l.x>(uMax.z<1.10?.260:.269));
       if(uMax.z>1.5 && uMax.z<1.68) contact=h<.48&&l.x>.26;
       if(uMax.z>4. && h<.34 && l.y>.31)contact=true;
       metal=contact?1.:0.; alb=contact?pins:graphiteBody; rough=contact?.29:.56;
    }else if(gHero>.5 && h<.265){
       bool padEnd=(l.x>.452||vL.y>.464)&&vL.y>-.24;
       metal=padEnd?1.:0.;alb=padEnd?vec3(.85,.51,.17):vec3(.009,.014,.018);rough=.43;
    }else if(kind==1||kind==2||kind==4||kind==3){
       float edge=kind==1?.337:kind==2?.300:kind==3?.37:.36;
       metal=l.x>edge && (kind==1||kind==2||h<.21)?1.:0.;
       vec3 core=kind==2?vec3(.38,.178,.065):kind==3?vec3(.042,.046,.054):graphiteBody;
       if(kind==3 && h>.95)core*=1.24;
       alb=mix(core,pins,metal);rough=metal>.5?.27:.57;
    }else if(kind==7){
       if(uMax.z>2.45){
         bool inside=(h>.14&&h<.85&&l.x<.43&&vL.y<.47);
         alb=inside?vec3(.009,.013,.017):pins;
         metal=inside?0.:1.;rough=inside?.60:.26;
       }else{
         bool tongue=vL.y>(uMax.x>5.?.145:.11)&&l.x<.467;
         metal=vL.y<-.32 && h<.4?1.:0.;
         alb=metal>.5?pins:tongue?graphiteBody:housing;
         rough=metal>.5?.25:.46;
       }
    }else if(kind==8){
       metal=uMax.z>4.85?(h<.15||(h>.64 && h<.782)?1.:0.):(h<.14?1.:0.);
       alb=metal>.5?pins:graphiteBody;rough=.36;
    }
    }
    """,
    )
    if display:
        # Flat-colour OLED assemblies need glass instead of the IC label pass.
        key = "col=col*mix(.79,.48,metal)*max(.80,uBody)+fillStudio;"
        i = s.index(key, s.index("const FS_MESH")) + len(key)
        s = (
            s[:i]
            + """
    if(uFlatPaint>.5 && gHero>.5 && vL.z>.42){
      vec2 uv=abs(vL.xy);
      float pane=1.-smoothstep(.97,.982,max(uv.x*2.23,uv.y*2.43));
      float ribbon=exp(-sq((vL.x+.28*vL.y+.27*V.x+.24)/.28));
      vec3 glass=vec3(.008,.015,.022)+vec3(.055,.078,.099)*ribbon+vec3(.065)*fres;
      col=mix(vec3(.006,.009,.013)+.022*stripRim,glass,pane)+.009*stripHot;
    }"""
            + s[i:]
        )
    return s
