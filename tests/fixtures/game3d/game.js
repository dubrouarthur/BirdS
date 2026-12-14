"use strict";
(() => {
  const ui = id => document.getElementById(id);
  const T = window.THREE;
  const canvas = ui("scene");
  let renderer;
  try {
    renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: false });
  } catch {
    ui("title").textContent = "WebGL 2 est nécessaire pour jouer.";
    ui("play").hidden = true;
    return;
  }
  const scene = new T.Scene();
  scene.background = new T.Color(0x302744);
  const camera = new T.PerspectiveCamera(51, 1, .06, 65);
  const PI = Math.PI;
  const V = T.Vector3;
  const sin = Math.sin, cos = Math.cos;
  const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));
  let seed = 7981;
  function random() { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }
  const mats = new Map();
  function mat(c) {
    if (typeof c !== "string") return c;
    if (!mats.has(c)) mats.set(c, new T.MeshLambertMaterial({ color: c }));
    return mats.get(c);
  }
  const lit = color => new T.MeshBasicMaterial({ color });
  function add(parent, obj, x=0, y=0, z=0) {
    obj.position.set(x, y, z);
    parent.add(obj);
    return obj;
  }
  const group = (p,x,y,z) => add(p, new T.Group(), x,y,z);
  const shape = (p,g,c,x,y,z) => add(p,new T.Mesh(g,mat(c)),x,y,z);
  const box = (p,c,x,y,z,w,h,d,r=0) => shape(p,r ? new T.RoundedBoxGeometry(w,h,d,1,r) :
    new T.BoxGeometry(w,h,d),c,x,y,z);
  const sphere = new T.SphereGeometry(1,16,12);
  function ball(p,c,x,y,z,a,b=a,d=a) {
    const m = shape(p,sphere,c,x,y,z);
    m.scale.set(a,b,d);
    return m;
  }
  const cyl = (p,c,x,y,z,r,h,base=r) => shape(p,new T.CylinderGeometry(r,base,h,24),c,x,y,z);
  const tube = (p,c,points,r) => shape(p,new T.TubeGeometry(
    new T.CatmullRomCurve3(points.map(q=>new V(...q))),20,r,8),c,0,0,0);
  function texture(w,h,draw) {
    const el = document.createElement('canvas');
    el.width = w; el.height = h;
    draw(el.getContext('2d'),w,h);
    const tx = new T.CanvasTexture(el);
    tx.colorSpace = T.SRGBColorSpace;
    tx.anisotropy = 4;
    return tx;
  }
  const fade = texture(128,128,g=>{
    const f = g.createRadialGradient(64,64,0,64,64,64);
    f.addColorStop(0,"#fff"); f.addColorStop(.47,"#ffffffad"); f.addColorStop(1,"#fff0");
    g.fillStyle = f; g.fillRect(0,0,128,128);
  });
  const shadowMat = new T.MeshBasicMaterial({ color: 0x300e2e, map: fade, transparent:true, opacity:.71, depthWrite:false });
  function shadow(p,x,z,w,d,height=.028) {
    const r = shape(p,new T.PlaneGeometry(w,d),shadowMat,x,height,z);
    r.rotation.x = -PI/2;
    return r;
  }
  const cream="#ffecbe", walnut="#743e39", dark="#44253b", teal="#237774", pine="#23545a";
  const amber="#eda247", peach="#ec7758", pink="#fc9a9b";
  const light=lit("#fff1b1");
  scene.add(new T.HemisphereLight(0xfff0e2,0xffb5c6,1.55));
  add(scene,new T.DirectionalLight(0xffdeb1,1.72),-4,9,5);
  add(scene,new T.DirectionalLight(0x9ccaff,1.5),4,5,-6);

  // The furniture is made of small pieces. Group solid surfaces into one draw call per colour.
  function bake(root) {
    root.updateWorldMatrix(true,true);
    const invert = root.matrixWorld.clone().invert();
    const batches = new Map();
    root.traverse(o=>{
      if(!o.isMesh || o.material.transparent) return;
      const a = batches.get(o.material) || [];
      const g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone();
      g.applyMatrix4(new T.Matrix4().multiplyMatrices(invert,o.matrixWorld));
      a.push([o,g]);
      batches.set(o.material,a);
    });
    for(const [m, a] of batches) {
      if(a.length < 2) continue;
      const merged = T.BufferGeometryUtils.mergeGeometries(a.map(e=>e[1]));
      if(!merged) continue;
      for(const [o,g] of a) { o.removeFromParent(); g.dispose(); }
      shape(root,merged,m);
    }
  }

  const floor = texture(1536,1536,(g,w,h)=>{
    g.fillStyle="#75443d"; g.fillRect(0,0,w,h);
    for(let i=0;i<32;i++) for(let j=-1;j<5;j++) {
      const x=j*340+((i*143)%335), y=i*48;
      g.fillStyle=["#c67e53","#ce8d5b","#be774b","#d4905d","#cb8655"][Math.floor(random()*5)];
      g.fillRect(x+1,y+1,338,46);
      for(let k=0;k<8;k++) {
        g.fillStyle=random()>.5?"#fff0c51b":"#732c2b17";
        g.fillRect(x+random()*150,y+2+random()*41,random()*163,1+random()*2);
      }
    }
  });
  const floorMesh = shape(scene,new T.PlaneGeometry(19,19),new T.MeshLambertMaterial({map:floor}));
  floorMesh.rotation.x=-PI/2;
  const carpet = texture(1024,1024,(g,w,h)=>{
    const diamond=(x,y,n,c)=>{
      g.save();g.translate(x,y);g.rotate(PI/4);g.fillStyle=c;g.fillRect(-n/2,-n/2,n,n);g.restore();
    };
    g.fillStyle="#9f3949"; g.fillRect(0,0,w,h);
    for(const [p,c] of [[11,"#efb16e"],[17,"#923047"],[22,"#d3524e"],[44,"#9d3646"],[70,"#e99660"],[76,"#ad3d46"],[84,"#c64c4c"]]) {
      g.fillStyle=c; g.fillRect(p,p,w-2*p,h-2*p);
    }
    for(let i=0;i<30;i++) for(let j=0;j<4;j++) {
      g.translate(512,512);g.rotate(PI/2);g.translate(-512,-512);
      diamond(57+i*31,57,13,"#ffca85");
    }
    for(let i=0;i<7;i++) for(let j=0;j<7;j++){
      const x=128+i*128, y=128+j*128;
      diamond(x,y,39,"#d85c50");
      diamond(x,y,21,"#ef805b");
      diamond(x,y,11,"#a63846");
    }
    for(const [n,c] of [[390,"#a43548"],[379,"#f19760"],[369,"#bc414e"],[310,"#d85651"],[278,"#ec725b"],[263,"#c7484b"]])
      diamond(512,512,n,c);
    for(let i=0;i<44000;i++){g.fillStyle="#45183016";g.fillRect(random()*w,random()*h,2,2)}
  });
  const rug = shape(scene,new T.PlaneGeometry(7.5,8.2),new T.MeshLambertMaterial({map:carpet}),0,.01,0);
  rug.rotation.x=-PI/2;

  const walls=[], obstacles=[];
  function wall(x,z,yaw) {
    const p=group(scene,x,0,z); p.rotation.y=yaw;
    walls.push(p);
    box(p,"#69798b",0,3,-.12,15.2,6,.24);
    box(p,pine,0,.62,.01,15.1,1.24,.08);
    for(let i=-7;i<=7;i++)box(p,"#31696c",i,.62,.066,.055,1.2,.04);
    box(p,"#3d8281",0,1.25,.04,15.1,.10,.15);
    box(p,amber,0,1.33,.04,15.1,.025,.12);
    box(p,walnut,0,.12,.07,15.1,.24,.14);
    box(p,cream,0,5.73,.02,15.1,.18,.16);
    return p;
  }
  const back=wall(0,-7.5,0), right=wall(7.5,0,-PI/2), left=wall(-7.5,0,PI/2), front=wall(0,7.5,PI);
  const night=texture(768,512,(g,w,h)=>{
    const sky=g.createLinearGradient(0,0,0,h);
    sky.addColorStop(0,"#161d59");sky.addColorStop(.6,"#5362ad");sky.addColorStop(1,"#f08e86");
    g.fillStyle=sky;g.fillRect(0,0,w,h);
    for(let i=0;i<100;i++){
      const x=random()*w,y=random()*h*.66,r=random()*2;
      g.fillStyle="#fff7c0";g.fillRect(x,y,r+1,r+1);
    }
    const moon=g.createRadialGradient(535,136,35,535,136,120);
    moon.addColorStop(0,"#ffe7ba8a");moon.addColorStop(1,"#ffe7ba00");
    g.fillStyle=moon;g.fillRect(0,0,w,h);
    g.fillStyle="#ffeda4";g.beginPath();g.arc(535,136,48,0,2*PI);g.fill();
    for(let layer=0;layer<2;layer++) for(let x=-20;x<w;x+=66){
      const y=275+random()*122+layer*72;
      g.fillStyle=layer?"#261f49":"#393674";g.fillRect(x,y,69,h-y);
      g.beginPath();g.moveTo(x,y);g.lineTo(x+33,y-32);g.lineTo(x+69,y);g.fill();
      for(let j=0;j<3;j++)for(let r=0;r<6;r++){
        if(random()>.42){g.fillStyle=random()>.5?"#ffc474":"#ed8698";g.fillRect(x+8+j*19,y+9+r*23,8,12)}
      }
    }
  });
  function windowAt(p,x){
    const win=group(p,x,3.38,.13);
    box(win,walnut,0,0,0,5.3,3.7,.1);
    shape(win,new T.PlaneGeometry(5.1,3.5),new T.MeshBasicMaterial({map:night}),0,0,.07);
    for(const i of [-1,0,1]) box(win,cream,2.58*i,0,.13,.115,3.6,.12);
    for(const i of [-1,.16,1]) box(win,cream,0,i*1.78,.13,5.24,.1,.13);
    box(win,cream,0,-1.85,.2,5.58,.12,.42,.035);
    box(win,amber,0,2.07,.27,6.52,.066,.067,.03);
    for(const side of [-1,1]){
      ball(win,amber,side*3.28,2.07,.27,.11);
      for(let i=0;i<6;i++) {
        const d=box(win,i%2?"#ce6350":"#d6735b",side*(2.34+i*.144),-.34,.38+.065*(i%2),.215,4.76,.18,.075);
        d.rotation.z=side*.067;
      }
    }
  }
  windowAt(back,.45);windowAt(right,-.6);
  function wallPrint(p,x,y,w,h,bg) {
    const f=group(p,x,y,.13);
    box(f,walnut,0,0,0,w,h,.14,.035);
    box(f,cream,0,0,.08,w-.12,h-.12,.04);
    box(f,bg,0,0,.12,w-.31,h-.31,.045);
    ball(f,"#ffb04c",w*.12,h*.13,.15,w*.19,w*.19,.012);
    ball(f,"#2b6f73",-w*.09,-h*.13,.16,w*.29,h*.17,.02);
    ball(f,peach,w*.1,-h*.21,.18,w*.29,h*.105,.02);
  }
  wallPrint(back,-5.06,3.71,2.25,2.31,"#ecac94");
  wallPrint(left,1,3.15,3.6,2.25,"#ecc689");
  wallPrint(left,-2.14,3.35,1.73,2.45,"#e694a5");
  wallPrint(front,-.55,3.36,3.54,2.2,"#f5c381");
  wallPrint(right,4.92,3.1,1.95,2.2,"#f3bf98");
  for(const p of walls)bake(p);

  function furniture(x,z,rx,rz,yaw=0) {
    const p=group(scene,x,0,z); p.rotation.y=yaw;
    obstacles.push({p,x,z,rx,rz});
    shadow(scene,x,z,rx*2.9,rz*2.9);
    return p;
  }
  function plant(p,x,y,z,s=1) {
    const g=group(p,x,y,z);g.scale.setScalar(s);
    cyl(g,peach,0,.39,0,.42,.75,.32);
    cyl(g,"#f79d75",0,.70,0,.47,.16);
    cyl(g,walnut,0,.79,0,.4,.04);
    for(let i=0;i<11;i++) {
      const a=i*2.4, n=.55+random()*.35;
      const leaf=group(g,0,.7,0);
      leaf.rotation.y=a;
      const v=ball(leaf,["#236956","#509656","#71ad60"][i%3],.38,1.01-i*.041,0,.21,n,.092);
      v.rotation.z=-.42-i*.06;
      const stem=cyl(leaf,"#355c3e",.18,.43,0,.026,.87);
      stem.rotation.z=-.38;
    }
  }
  const couch=furniture(-5.65,-.88,1.36,2.62,PI/2);
  for(const i of [-1,1])for(const j of [-1,1])cyl(couch,walnut,i*2,.24,j*.8,.12,.48,.085);
  box(couch,pine,0,.58,0,5.2,.68,2.48,.21);
  box(couch,pine,0,1.49,-.94,5.25,2,.56,.27);
  for(const i of [-1,0,1]){
    box(couch,"#45998a",i*1.43,1.02,.16,1.416,.47,1.85,.17);
    box(couch,"#388a82",i*1.43,1.82,-.56,1.42,1.47,.5,.18).rotation.x=-.14;
  }
  for(const i of [-1,1]){
    box(couch,teal,i*2.43,1.12,0,.6,1.58,2.58,.24);
    const cushion=box(couch,i===1?amber:peach,i*1.48,1.75,.12,1.04,1.01,.44,.2);
    cushion.rotation.set(-.26,i*-.2,i*-.24);
  }
  bake(couch);
  function bookcase(x,z,yaw=0) {
    const shelf=furniture(x,z,1.41,.63,yaw);
    box(shelf,walnut,0,1.62,-.52,2.8,3.24,.16);
    for(const i of [-1,1]) box(shelf,"#965137",1.33*i,1.62,0,.14,3.24,1.08,.04);
    for(let i=0;i<=3;i++) box(shelf,"#c37a48",0,.14+i*1.02,0,2.82,.15,1.15,.04);
    const colours=[cream,peach,teal,"#a44956","#718f73",amber,"#59608d"];
    for(let i=0;i<3;i++)for(let k=0;k<(i===1?6:11);k++){
      const h=.46+random()*.34,x=-1.1+k*.212;
      box(shelf,colours[Math.floor(random()*7)],x,.214+h*.5+i*1.02,0,.193,h,.73,.02);
      box(shelf,cream,x,i*1.02+.32,.37,.18,.036,.01);
    }
    box(shelf,"#e59e61",.74,1.54,0,.87,.61,.8,.05);
    box(shelf,cream,.74,1.55,.405,.3,.11,.015);
    plant(shelf,-.55,3.27,0,.56);
    bake(shelf);
  }
  bookcase(5.45,-6.5);bookcase(-4.84,6.5,PI);
  const lamp=furniture(-3.87,-5.4,.51,.51);
  cyl(lamp,walnut,0,.09,0,.45,.17);
  cyl(lamp,amber,0,1.48,0,.054,2.93);
  cyl(lamp,light,0,2.91,0,.48,.88,.79);
  cyl(lamp,amber,0,2.49,0,.796,.05);
  ball(lamp,light,0,2.45,0,.15);
  add(scene,new T.PointLight(0xffb448,26,7),-3.87,2.6,-5.4);
  const greenery=furniture(-6.19,-5.73,.61,.57);
  plant(greenery,0,0,0,1.31);bake(greenery);
  const tv=furniture(6.2,.95,.94,2.54,-PI/2);
  box(tv,walnut,0,.67,0,4.9,1.14,1.55,.09);
  box(tv,"#cd8752",0,1.18,0,5.0,.16,1.64,.06);
  for(let i=-1;i<=1;i++){
    box(tv,"#a95b3d",i*1.58,.64,.78,1.51,.72,.07,.03);
    ball(tv,amber,i*1.58,.72,.83,.068);
  }
  box(tv,dark,0,2.49,-.08,3.41,1.88,.21,.08);
  box(tv,"#36324f",0,2.49,.04,3.19,1.65,.03);
  for(const i of [-1,1])box(tv,dark,i,1.4,-.08,.13,.43,.24);
  plant(tv,2.05,1.25,.2,.44);
  bake(tv);
  const stool=furniture(3.54,-3.93,1.12,1.1);
  cyl(stool,"#b96334",0,.38,0,1.06,.7,.98);
  cyl(stool,amber,0,.77,0,1.1,.18);
  cyl(stool,"#ffc45c",0,.89,0,1.04,.10);
  ball(stool,peach,0,.95,0,.115,.045,.115);
  const chest=furniture(4.66,6.26,1.18,.76);
  box(chest,"#965137",0,.57,0,2.3,1.11,1.5,.1);
  box(chest,amber,0,1.08,0,2.36,.18,1.58,.06);
  plant(chest,0,1.19,0,.9);bake(chest);

  // The models face -Z. The paws alternate in diagonal pairs and the tail follows the turns.
  const cat=group(scene,0,0,3.8), body=group(cat), tail=group(body,0,.59,.63);
  const ginger="#ee843a", stripe="#ad482c", white="#ffeccc", eye="#37223a";
  const head=group(body,0,1.05,-.56), paws=[];
  shadow(cat,0,.06,1.69,2.38);
  ball(body,ginger,0,.62,.06,.47,.52,.79);
  ball(body,white,0,.56,-.39,.385,.43,.42);
  for(const s of [-1,1]){
    for (const z of [-.4,.48]){
      const foot=group(cat,.284*s,0,z);
      paws.push(foot);
      ball(foot,ginger,0,.35,0,.17,.3,.2);
      ball(foot,white,0,.142,-.043,.18,.135,.215);
    }
    for(let i=0;i<3;i++){
      const mark=ball(body,stripe,.37*s,.82,.16+i*.18,.065,.185,.07);
      mark.rotation.z=s*.65;
    }
  }
  for(const z of [-.01,.22,.426]){
    const y=.62+.52*Math.sqrt(1-((z-.06)/.79)**2);
    ball(body,stripe,0,y-.046,z,.29,.069,.075);
  }
  tube(tail,ginger,[[0,0,0],[.26,.12,.33],[.61,.39,.39],[.82,.81,.39],[.76,1.05,.41],[.57,1.12,.41]],.116);
  ball(tail,white,.58,1.12,.405,.16,.12,.124);
  ball(tail,stripe,.82,.83,.39,.125,.061,.123);
  ball(tail,stripe,.73,.60,.39,.126,.069,.125).rotation.z=-.49;
  ball(head,ginger,0,0,0,.596,.526,.511);
  for(const s of [-1,1]) {
    const ear=group(head,s*.353,.418,0);
    ear.rotation.z=-s*.27;
    const g=new T.ConeGeometry(.255,.501,4);
    shape(ear,g,ginger,0,.043,0).rotation.y=.14;
    shape(ear,new T.ConeGeometry(.144,.327,4),pink,0,.026,-.09);
    ball(head,white,s*.117,-.131,-.419,.172,.143,.105);
    ball(head,eye,s*.219,.056,-.46,.079,.102,.056);
    ball(head,"#a8c659",s*.22,.035,-.487,.067,.079,.045);
    ball(head,eye,s*.22,.065,-.515,.03,.063,.024);
    ball(head,light,s*.235,.089,-.535,.017);
    for(let i=0;i<2;i++)tube(head,cream,[[s*.21,-.117,-.494],[s*.41,-.09-i*.06,-.48],[s*.64,-.036-i*.13,-.39]],.008);
    for(let i=0;i<2;i++)ball(head,stripe,.533*s,.09-i*.117,.131,.05,.056,.16);
  }
  ball(head,eye,0,-.063,-.525,.066,.042,.034);
  for(let i=-1;i<=1;i++) ball(head,stripe,i*.149,.451-i*i*.014,.041,.046,.078,.206);
  ball(body,"#158888",0,.879,-.397,.476,.154,.503);
  ball(body,"#31baac",-.4,.86,-.16,.183,.095,.15);
  box(body,"#20b2a1",-.47,.775,.015,.248,.076,.54,.035).rotation.set(.424,-.27,.1);
  bake(head);
  const mouse=group(scene,-1.45,0,-1.72), mouseBody=group(mouse), marker=group(mouse);
  mouseBody.rotation.y=-PI/2;
  const grey="#8e94b4";
  shadow(mouse,0,0,1.12,1.18);
  ball(mouseBody,grey,0,.26,.049,.294,.252,.407);
  ball(mouseBody,grey,0,.323,-.258,.263,.236,.253);
  ball(mouseBody,cream,0,.247,-.418,.146,.1,.152);
  ball(mouseBody,pink,0,.274,-.564,.063);
  for(const s of [-1,1]) {
    ball(mouseBody,grey,s*.207,.515,-.183,.156,.162,.065);
    ball(mouseBody,pink,s*.21,.515,-.206,.119,.122,.057);
    ball(mouseBody,eye,s*.118,.365,-.464,.038,.045,.045);
    ball(mouseBody,light,s*.129,.379,-.503,.012);
    for(const z of [-.2,.26]) ball(mouseBody,pink,s*.167,.083,z,.1,.056,.123);
  }
  tube(mouseBody,pink,[[0,.17,.375],[.105,.096,.583],[.01,.055,.832],[-.168,.078,1]],.028);
  bake(mouseBody);
  shape(marker,new T.OctahedronGeometry(.141),light);
  const arrow=shape(marker,new T.OctahedronGeometry(.187),new T.MeshBasicMaterial({color:0xffb028,wireframe:true}));
  const keys=new Set();
  const stick={x:0,y:0};
  const spots=[[-1.45,-1.72],[-2.55,-4.05],[3.25,2.61]];
  let yaw=0,score=0,phase="initial",wide=false,clock=0,steps=0,biting=0,note="",expiry=0;
  let speed=0, flash=0, lift=0;
  function show(text,duration=1.6){note=text;expiry=clock+duration;}
  function reset() {
    score=0;clock=0;steps=0;yaw=0;biting=0;wide=false;lift=0;speed=0;flash=0;
    cat.position.set(0,0,3.8);
    mouse.position.set(-1.45,0,-1.72);
    mouse.visible=true;
    ui("score").textContent="0 sur 3 attrapées";
    ui("scene").setAttribute("aria-label","Salon en trois dimensions, vue derrière le chat");
  }
  function releaseStick(){
    stick.x=stick.y=0;
    ui("knob").style.transform="";
  }
  function mode(name) {
    phase=name;
    keys.clear();releaseStick();
    const playing=phase==="playing";
    document.body.classList.toggle("playing",playing);
    ui("intro").hidden=playing;
    ui("pause").hidden=!playing;
    if(playing) { note="";expiry=0; }
    else {
      ui("title").textContent=phase==="won"?"Les trois souris sont attrapées !":"Pause";
      ui("play").firstChild.nodeValue=phase==="won"?"Rejouer ":"Reprendre ";
      ui("hint").hidden=ui("pointer").hidden=true;
    }
  }
  function play(){
    if(phase==="won") reset();
    mode("playing");
  }
  function pause(){ if(phase==="playing")mode("paused");else if(phase==="paused")play(); }
  function switchCamera(){
    wide=!wide;
    ui("scene").setAttribute("aria-label", wide?"Salon en trois dimensions, vue en hauteur":"Salon en trois dimensions, vue derrière le chat");
    show(wide?"Vue en hauteur":"Vue arrière",1);
    draw();
  }
  function range() {
    const dx=mouse.position.x-cat.position.x,dz=mouse.position.z-cat.position.z;
    const d=Math.hypot(dx,dz);
    return {d,dx,dz,near:d<1.8 && (d<.82 || -dx*sin(yaw)-dz*cos(yaw)>d*.25)};
  }
  function bite() {
    if(phase!=="playing" || biting>0)return;
    biting=.29;
    const r=range();
    if(!r.near){show(r.d<1.8?"Tourne-toi vers elle":"Rapproche-toi de la souris",.82);return;}
    score++;
    ui("score").textContent=score+" sur 3 attrapée"+(score===1?"":"s");
    if(score===3) {
      mouse.visible=false;
      mode("won");
      draw();
    } else {
      mouse.position.set(spots[score][0],0,spots[score][1]);
      flash=.62;
      show(score===1?"Bien joué ! Encore deux.":"Plus qu’une souris !");
    }
  }
  function command(id, handler) {
    ui(id).addEventListener("click", e=>{e.currentTarget.blur();handler();draw()});
  }
  command("bite",bite);command("camera",switchCamera);command("pause",pause);command("play",play);
  ui("pause").hidden=true;
  const directions=["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","KeyW","KeyA","KeyS","KeyD","KeyQ","KeyZ"];
  window.addEventListener("keydown",e=>{
    if(e.ctrlKey||e.altKey||e.metaKey)return;
    if(directions.includes(e.code)){
      e.preventDefault();
      if(phase==="initial")play();
      if(phase==="playing")keys.add(e.code);
    } else if(!e.repeat) {
      if(e.code==="Space"){
        if(document.activeElement.tagName==="BUTTON") return;
        e.preventDefault();
        if(phase==="playing")bite();else play();
      }
      if(e.code==="KeyC")switchCamera();
      if(e.code==="Escape"||e.code==="KeyP")pause();
    }
  });
  window.addEventListener("keyup",e=>keys.delete(e.code));
  window.addEventListener("blur",()=>{keys.clear();releaseStick()});
  document.addEventListener("visibilitychange",()=>{if(document.hidden&&phase==="playing")mode("paused")});
  const pad=ui("stick");
  function handleStick(e){
    if(!pad.hasPointerCapture(e.pointerId))return;
    const b=pad.getBoundingClientRect(),r=b.width*.3;
    const x=(e.clientX-b.left-b.width/2)/r,y=(e.clientY-b.top-b.height/2)/r;
    const m=Math.max(1,Math.hypot(x,y));
    stick.x=x/m;stick.y=-y/m;
    ui("knob").style.transform="translate("+stick.x*r+"px,"+(-stick.y*r)+"px)";
  }
  pad.addEventListener("pointerdown",e=>{pad.setPointerCapture(e.pointerId); handleStick(e)});
  pad.addEventListener("pointermove",handleStick);
  pad.addEventListener("lostpointercapture",releaseStick);
  function wallLimit(n){return clamp(n,-6.76,6.76)}
  function move(obj,dx,dz,r){
    const hits=(x,z)=>obstacles.some(o=>Math.abs(x-o.x)<o.rx+r && Math.abs(z-o.z)<o.rz+r);
    const x=wallLimit(obj.x+dx),z=wallLimit(obj.z+dz);
    if(!hits(x,obj.z))obj.x=x;
    if(!hits(obj.x,z))obj.z=z;
  }
  const key=(...codes)=>Number(codes.some(c=>keys.has(c)));
  function step(dt) {
    clock+=dt;
    biting=Math.max(0,biting-dt);flash=Math.max(0,flash-dt);
    const steer=stick.x+key("ArrowRight","KeyD")-key("ArrowLeft","KeyA","KeyQ");
    const go=stick.y+key("ArrowUp","KeyW","KeyZ")-key("ArrowDown","KeyS");
    yaw-=clamp(steer,-1,1)*2.12*dt;
    speed=clamp(go,-.73,1)*4.37;
    const focus=range();
    if(speed>0 && focus.d<1.68 && focus.near && Math.abs(steer)<.15) speed=0;
    else if(speed>0 && !steer && focus.d<6 && focus.d>.1){
      const target=Math.atan2(-focus.dx,-focus.dz)-yaw;
      const angle=Math.atan2(sin(target),cos(target));
      if(Math.abs(angle)<.45)yaw+=angle*(1-Math.exp(-dt*3));
    }
    const closing=-(focus.dx*sin(yaw)+focus.dz*cos(yaw));
    const l=speed>0 && closing>focus.d*.92 ? Math.min(dt*speed,Math.max(0,focus.d-1.67)) : dt*speed;
    move(cat.position,-sin(yaw)*l,-cos(yaw)*l,.44);
    steps+=l*3.5;
    const {d,dx,dz,near}=range();
    // Lift above the ears on approach so the mouse remains visible.
    const elevated=T.MathUtils.smoothstep(4.2-d,0,2.52);
    lift+= (elevated-lift)*(1-Math.exp(-dt*12));
    if(!near && d<2.82 && score>0 && flash<.01 && d>.2){
      const a=Math.atan2(dx,dz)+sin(clock*2)*.62;
      move(mouse.position,sin(a)*dt*1.35,cos(a)*dt*1.35,.34);
      mouseBody.rotation.y=a+PI;
    } else mouseBody.rotation.y=-PI/2+sin(clock*2)*.24;
    if(near){
      ui("hint").textContent=getComputedStyle(ui("touch")).display!=="none"?"Mords maintenant !":"Espace pour mordre";
      ui("hint").hidden=false;
    } else {
      ui("hint").hidden=clock>expiry||!note;
      ui("hint").textContent=note;
    }
  }
  function draw(){
    const t=clock;
    const bob=Math.min(1,Math.abs(speed)*.27);
    cat.rotation.y=yaw;
    body.position.y=sin(t*3)*.016+Math.abs(sin(steps))*bob*.049;
    body.position.z=-.32*sin(biting/.29*PI);
    head.rotation.x=-.48*sin(biting/.29*PI);
    tail.rotation.z=.093*sin(t*3);
    tail.rotation.y=.33*sin(t*2.7+.3);
    paws.forEach((v,i)=>{
      const stride=steps+(i===0||i===3?0:PI);
      v.position.y=Math.max(0,sin(stride))*bob*.14;
      v.position.z=(i%2?.48:-.4)+cos(stride)*.159*bob;
    });
    mouseBody.position.y=Math.abs(sin(t*4.4))*.025;
    marker.position.y=1+.1*sin(t*3);
    arrow.rotation.y=t*1.8;
    const p=cat.position, backDist=wide?5.8:5.1-lift*2.15;
    camera.position.set(p.x+sin(yaw)*backDist,wide?8.8:3.74+lift*3.2,p.z+cos(yaw)*backDist);
    const look=wide?1.74:1.74-lift*.82;
    camera.lookAt(p.x-sin(yaw)*look,wide?0:.45*(1-lift),p.z-cos(yaw)*look);
    walls.forEach(w=>w.visible=camera.position.dot(w.position)<54);
    for(const o of obstacles){
      const dx=o.x-p.x,dz=o.z-p.z,behind=dx*sin(yaw)+dz*cos(yaw);
      o.p.visible=behind<.45 || Math.abs(dx*cos(yaw)-dz*sin(yaw))>
        .57+Math.abs(o.rx*cos(yaw))+Math.abs(o.rz*sin(yaw)) || behind>backDist+2;
    }
    camera.updateMatrixWorld();
    const pos=mouse.position.clone();
    pos.y=.45;pos.project(camera);
    const pointer=ui("pointer");
    pointer.hidden=phase!=="playing"|| (pos.z<1&&Math.abs(pos.x)<.91&&Math.abs(pos.y)<.8);
    if(!pointer.hidden){
      const {dx,dz}=range();
      const a=Math.atan2(dx*sin(yaw)+dz*cos(yaw),dx*cos(yaw)-dz*sin(yaw));
      pointer.style.left=(50+cos(a)*40)+"%";pointer.style.top=(46+sin(a)*28)+"%";
      pointer.style.transform="translate(-50%,-50%) rotate("+a+"rad)";
    }
    renderer.render(scene,camera);
  }
  function resize(){
    camera.aspect=innerWidth/innerHeight;
    camera.fov=camera.aspect<.74?62:51;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,1.55,Math.sqrt(1024000/(innerWidth*innerHeight))));
    renderer.setSize(innerWidth,innerHeight,false);
    draw();
  }
  window.addEventListener("resize",resize);
  let last=performance.now();
  function frame(t){
    const dt=clamp((t-last)/1000,0,.12);
    last=t;
    if(phase==="playing"){step(dt);draw()}
    requestAnimationFrame(frame);
  }
  resize();
  requestAnimationFrame(frame);
})();
