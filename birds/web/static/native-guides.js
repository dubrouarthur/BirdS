import { sheet } from "./lazy.js";

// Work in native slide fractions. The threshold is always three *displayed* CSS pixels.
export function snapAxis(value, size, pixels, targets) {
  let best=Infinity, line, position=value;
  function consider(at, offset) {
    const next=at-offset, distance=Math.abs(next-value)*pixels;
    if (distance>3+1e-8 || distance>=best || next < -1e-10 || next+size>1+1e-10) return;
    best=distance;
    position=Math.min(1-size,Math.max(0,next));
    line=at;
  }
  consider(.5,size/2);
  consider(0,0);
  consider(1,size);
  for (const [start,span] of targets) {
    consider(start,0);
    consider(start+span,size);
    consider(start+span/2,size/2);
    consider(start+span,0);
    consider(start,size);
  }
  // Avoid a dirty edit from a negligible floating-point difference on a stationary axis.
  return {position:Math.abs(position-value)<1e-12 ? value : position,line};
}

export function guides(grip,block,rect,nodes,current,pointerId) {
  sheet("native-guides.css");
  const owner=grip.parentElement, surface=owner.parentElement;
  const x=[], y=[];
  // Cache only direct neighbours on this slide, never the individual cells of a table.
  for (const [id,node] of nodes) {
    if (owner===node || node.parentElement!==surface) continue;
    const b=current(id);
    x.push([b.x,b.w]);
    y.push([b.y,b.h]);
  }
  function ruler(axis,size,pixels,targets,prop) {
    const mark=document.createElement("span");
    mark.className="ne-guide ne-guide-"+axis;
    mark.setAttribute("aria-hidden","true");
    function move(patch,free) {
      if (free) return mark.remove();
      const {position,line}=snapAxis(patch[axis],size,pixels,targets);
      if (line===undefined) return mark.remove();
      patch[axis]=position;
      mark.style[prop]=line===1 ? "calc(100% - 1px)" : line*100+"%";
      if (!mark.parentNode) surface.append(mark);
    }
    return {move,mark};
  }
  const lines=[ruler("x",block.w,rect.width,x,"left"), ruler("y",block.h,rect.height,y,"top")];
  const events=new AbortController();
  let point;
  function cancel() {
    grip.onpointercancel?.({pointerId,type:"pointercancel"});
    if (grip.hasPointerCapture(pointerId)) grip.releasePointerCapture(pointerId);
  }
  function key(e) {
    if (e.key==="Escape" && e.type==="keydown") {
      e.preventDefault();
      e.stopPropagation();
      cancel();
    }
    if (e.key==="Alt" && point) grip.onpointermove({...point,pointerId,altKey:e.type==="keydown"});
  }
  const options={signal:events.signal,capture:true};
  window.addEventListener("keydown",key,options);
  window.addEventListener("keyup",key,options);
  window.addEventListener("blur",cancel,{signal:events.signal});
  document.addEventListener("lostpointercapture",e=>{
    if (e.pointerId===pointerId && !grip.isConnected) cancel();
  },options);
  return {
    move(patch,{clientX,clientY,altKey}) {
      point={clientX,clientY};
      for (const line of lines) line.move(patch,altKey);
    },
    end() {
      events.abort();
      for (const line of lines) line.mark.remove();
    },
  };
}
