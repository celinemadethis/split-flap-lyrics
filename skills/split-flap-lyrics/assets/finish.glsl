// Holiday window | film finishing pass, the market, optical defocus and shutter
// iChannel0 = optional background plate, iChannel1 = the Cycles render
// iChannel2 = the lens, framing and motion data derived from the Blender rig
// @render time=3.5
#define DEBUG_MODE 0

// Library code below is bundled from shader-skills (MIT): https://github.com/gokayfem/shader-skills
// ---- shader-skills library: hash ----
// 3D integer hash, three decorrelated outputs.
uvec3 pcg3d(uvec3 v) {
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z;
    v.y += v.z * v.x;
    v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z;
    v.y += v.z * v.x;
    v.z += v.x * v.y;
    return v;
}
// Map a uint to [0,1) using the top 24 bits, so the result can never round up to 1.0.
float uintToUnit(uint h) { return float(h >> 8u) * (1.0 / 16777216.0); }
vec2 uintToUnit(uvec2 h) { return vec2(h >> 8u) * (1.0 / 16777216.0); }
vec3 uintToUnit(uvec3 h) { return vec3(h >> 8u) * (1.0 / 16777216.0); }
vec4 uintToUnit(uvec4 h) { return vec4(h >> 8u) * (1.0 / 16777216.0); }
// Random vec2 in [0,1)^2 for an integer-valued 2D input.
vec2 hash22(vec2 p) {
    ivec2 q = ivec2(floor(p));
    return uintToUnit(pcg3d(uvec3(q.x, q.y, 0x2545u))).xy;
}

// ---- shader-skills library: color ----
// Exact sRGB decode (EOTF): encoded [0,1] -> linear.
vec3 srgbToLinear(vec3 c) {
    c = max(c, 0.0);
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}
// Exact sRGB encode (OETF): linear -> display [0,1]. Apply exactly once, after tonemapping. pow(c, 1/2.2) is visibly wrong near black (0.001 encodes to 0.013 here vs 0.043 with 2.2).
vec3 linearToSrgb(vec3 c) {
    c = max(c, 0.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}

// ---- shader-skills library: tonemap ----
// Khronos PBR Neutral: leaves [0, ~0.76] almost untouched and compresses only highlights, preserving hue.
vec3 tonemapNeutral(vec3 c) {
    const float startCompression = 0.76;
    const float desaturation = 0.15;
    c = max(c, 0.0);
    float x = min(c.r, min(c.g, c.b));
    float offset = x < 0.08 ? x - 6.25 * x * x : 0.04;
    c -= offset;
    float peak = max(c.r, max(c.g, c.b));
    if (peak < startCompression) return c;
    const float d = 1.0 - startCompression;
    float newPeak = 1.0 - d * d / (peak + d - startCompression);
    c *= newPeak / peak;
    float g = 1.0 - 1.0 / (desaturation * (peak - newPeak) + 1.0);
    return mix(c, vec3(newPeak), g);
}

// ---- shader-skills library: post ----
// Triangular-PDF dither of +-1 LSB for 8-bit output. Add AFTER linearToSrgb, right before writing fragColor.
vec3 ditherTPDF(vec2 fragCoord, int frame) {
    vec2 r = hash22(vec2(floor(fragCoord) + 7919.0 * float(frame % 1024)));
    return vec3((r.x + r.y - 1.0) / 255.0);
}

// ---- shader ----
const vec3 lightColour=vec3(1.,.68,.35);
float gauss(float t){return exp(-t*t);}
float windowBlur(vec2 q,float k){return exp(-dot(q,q)*k);}
vec4 dataAt(int n){return texelFetch(iChannel2,ivec2(n,0),0);}
uniform int usePlate;
uniform int winter;
vec3 stageLights(vec2 uv,float blur){
    vec3 blue=vec3(.014,.095,.146);
    vec3 amber=vec3(.9,.43,.093);
    vec3 color=vec3(.003,.005,.011)+blue*.37*gauss((uv.y-.34)*4.);
    color+=vec3(.14,.032,.01)*gauss((uv.x-.5)*5.);
    for(int i=0;i<3;i++){
        float level=float(i);
        vec2 scale=vec2(12.+level*6.,7.+level*4.);
        vec2 p=uv*scale+level*4.6;
        for(int j=-1;j<=1;j++){for(int k=-1;k<=1;k++){
        vec2 id=floor(p)+vec2(float(j),float(k));
        vec2 jitter=hash22(id+level*11.);
        vec2 delta=(p-id)-.5-.59*(jitter-.5);
        float radius=(.088+jitter.x*.053)*(.77+.2*blur);
        float r=length(delta)/radius;
        vec3 light=mix(amber,blue*4.3,step(.61,jitter.y));
        float power=pow(jitter.x,3.)*(.99-.19*level);
        float shade=.86-.14*sin(iTime*1.27+id.x+id.y);
        color+=light*power*shade*(.6*(1.-smoothstep(.78,1.1,r))+.23*gauss(.61*r)+.16*gauss(.39*r));
        }}
    }
    return color;
}
vec3 behind(vec2 st){
    vec4 view=dataAt(0);
    vec4 change=dataAt(1);
    vec2 pos=(st-.5)*vec2(1.,.984375);
    vec2 uv=view.xy+view.z*pos;
    vec2 travel=.112*(change.xy+change.z*pos);
    // The practical lights retain their aperture shape even when the sign moves.
    float lod=view.w;
    if(usePlate==0)return stageLights(uv,lod);
    vec3 b0=textureLod(iChannel0,uv-travel,lod).rgb;
    vec3 b1=textureLod(iChannel0,uv+travel,lod).rgb;
    vec3 base=srgbToLinear(.5*(b0+b1));
    vec3 low=srgbToLinear(textureLod(iChannel0,uv,4.5).rgb);
    vec3 halo=srgbToLinear(textureLod(iChannel0,uv,3.4).rgb);
    vec3 b=base*vec3(.88,.867,.826)+.075*low+.094*halo;
    return b*(.89+.44*smoothstep(.48,.98,base.r));
}
vec4 cameraPlate(vec2 uv,float r){
    vec3 ray=vec3(uv,1.);
    vec3 rate=vec3(dot(dataAt(2).xyz,ray),dot(dataAt(3).xyz,ray),dot(dataAt(4).xyz,ray));
    vec2 vel=rate.xy-uv*rate.z;
    vec2 clr=(uv-.5)*r*.00093;
    // Camera motion only. The flap dynamics are integrated separately in Cycles.
    float speed=length(vel*iResolution.xy);
    int taps=int(min(24.,max(1.,ceil(speed*.38))));
    vec4 acc=vec4(0.);
    for(int j=0;j<24;j++){
        if(j>=taps) break;
        float dt=(float(j)+.5)/float(taps)-.5;
        vec2 xy=uv+dt*vel*.33;
        vec4 p=textureLod(iChannel1,xy,0.);
        p.r=textureLod(iChannel1,xy-clr,0.).r;
        p.b=textureLod(iChannel1,xy+clr,0.).b;
        acc+=vec4(srgbToLinear(p.rgb),p.a);
    }
    return acc/float(taps);
}
float flakes(vec2 p,float t,vec2 dims,float seed,float cycles,float r){
    float u=t*.62831853;
    p.y-=dims.y*cycles*t*.1;
    p.x+=sin(u+seed)*76.+sin(3.*u+seed)*18.;
    vec2 cell=floor(p/dims);
    vec2 rnd=hash22(vec2(cell.x+seed,mod(cell.y,cycles)));
    vec2 disk=(fract(p/dims)-.07-.86*rnd)*dims;
    disk.x+=cos(2.*u+6.*rnd.x)*8.;
    float rr=r*(.68+.68*rnd.y);
    float a=length(disk*vec2(1.,.87))/rr;
    float b=.3+.7*gauss(sin(3.*u+5.*rnd.x)*1.7);
    return b*(.52*(1.-smoothstep(.18,1.18,a))+.48*gauss(a*1.3))*(.28+.72*rnd.x);
}
// Defocused practical lamps close to the lens. The bokeh clips at the barrel.
float lamp(vec2 p,vec2 center,float radius){
    vec2 d=(p-center)/radius;
    vec2 radial=normalize(center);
    vec2 q=vec2(dot(d,radial),dot(d,vec2(-radial.y,radial.x)));
    float r=length(q);
    float aperture=max(length(q+vec2(.205,0.)),length(q-vec2(.205,0.)));
    float edge=gauss((aperture-.953)/.099);
    return (.73+.26*edge)*(1.-smoothstep(.925,1.095,aperture))+.29*gauss(r*.74)+.065*gauss(r*.32);
}
vec3 closeLights(vec2 p,vec4 shot) {
    vec3 c=vec3(0.);
    float dx=0.;
    if(shot.x<.5){
       // Move past a near string of bulbs in the opening dolly.
       dx=(shot.z+1.535)*.92;
       vec2 offset=vec2(-dx,-dx*.34);
       c+=vec3(1.,.51,.14)*lamp(p,vec2(-.808,.351)+offset,.085)*.68;
       c+=vec3(1.,.68,.28)*lamp(p,vec2(-.752,.478)+offset,.054)*.55;
       c+=vec3(1.,.27,.061)*lamp(p,vec2(-.907,.226)+offset,.114)*.22;
       c+=vec3(1.,.6,.17)*lamp(p,vec2(-.901,-.338)+offset,.061)*.67;
    }else if(abs(shot.x-3.)<.5){
       dx=(shot.z-1.807)*.65;
       vec2 offset=vec2(-dx,-dx*.19);
       c+=vec3(1.,.59,.14)*lamp(p,vec2(.828,-.435)+offset,.065)*.52;
       c+=vec3(1.,.42,.065)*lamp(p,vec2(.914,-.27)+offset,.098)*.31;
    }
    return c;
}
void mainImage(out vec4 fragColor,in vec2 fragCoord) {
    vec2 screen=fragCoord/iResolution.xy;
    vec2 norm=screen-.5;
    vec2 p=norm*vec2(1.7777778,1.);
    float d=dot(p,p);
    vec2 uv=(.998-.0042*d)*norm+.5;
    vec4 shot=dataAt(5);
    vec3 background=behind(uv);
    vec4 product=cameraPlate(uv,d);
    float t=iTime;
    vec2 snowCoords=(norm+vec2(2.*dataAt(0).x,1.62*dataAt(0).y))*vec2(1920.,1080.);
    float snow=.325*flakes(snowCoords,t,vec2(347.,329.),141.,4.,4.7);
    snow+=.156*flakes(snowCoords,t,vec2(482.,436.),753.,4.,10.8);
    if(winter==1) background=mix(background,vec3(.71,.74,.81),snow);
    vec3 c=mix(background,product.rgb,product.a);
    vec4 low=textureLod(iChannel1,uv,4.35);
    vec4 high=textureLod(iChannel1,uv,2.65);
    vec3 glare=.024*srgbToLinear(low.rgb)*low.a+.019*srgbToLinear(high.rgb)*high.a;
    c+=glare*vec3(1.1,.94,.82);
    c+=closeLights(p,shot);
    // Shoulder, warm key, cooler blacks and slight lens falloff.
    c*=1.053-.307*d;
    c*=vec3(1.037,1.005,.964);
    c+=vec3(.00132,.00168,.0023);
    c+=lightColour*windowBlur(p+vec2(.899,.281),13.)*.009;
    c=mix(c,tonemapNeutral(c+.04),smoothstep(.6,1.,max(c.r,max(c.g,c.b))));
    vec3 film=linearToSrgb(c);
    vec3 grain=ditherTPDF(fragCoord,iFrame)*2.7;
    film+=grain*(1.32-.48*film.g);
    fragColor=vec4(film,1.);
}
