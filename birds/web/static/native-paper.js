// Contrast adjustments stay out of the original file.
const rgb = value => /^#[0-9a-f]{6}$/i.test(value);
function luminance(hex) {
  const [r,g,b] = hex.slice(1).match(/../g).map(s=>{
    const n=parseInt(s,16)/255;
    return n<=.04045 ? n/12.92 : ((n+.055)/1.055)**2.4;
  });
  return .2126*r+.7152*g+.0722*b;
}

export function shadeCell(grid,td,fill,widths) {
  if (rgb(fill)) td.style.backgroundColor=fill;
  if (Array.isArray(widths) && widths.length>1 && widths.length<=64 &&
      widths.every(v=>Number.isFinite(v) && v>0 && v<1)) {
    grid.style.gridTemplateColumns=widths.map(v=>"minmax(76px,"+(100*v)+"fr)").join(" ");
  }
}

export function paperInk(node,input,b,background,blocks,current) {
  const {cover,cell,color}=b;
  if (blocks) for(const shape of blocks) {
    if(shape.id===b.id) break;
    if(shape.page!==b.page || shape.preset!=="rect") continue;
    const r=current(shape.id);
    if(rgb(r.fill) && r.x<=b.x && r.y<=b.y && r.x+r.w>=b.x+b.w && r.y+r.h>=b.y+b.h)
      background=r.fill;
  }
  const fill=cover?.fill ?? cell?.fill ?? background;
  if (cover && rgb(fill) && rgb(cover.accent)) {
    node.dataset.cover=cover.part;
    node.style.setProperty("--ne-cover",fill);
    node.style.setProperty("--ne-rule",cover.accent);
  }
  const ink=rgb(color) ? luminance(color) : luminance("#182536");
  input.style.backgroundColor=rgb(background)&&!cell ? background : "";
  if (!rgb(fill)) {
    if (ink>.30) input.style.backgroundColor="#1f2c43";
    return;
  }
  const bg=luminance(fill);
  if ((Math.max(ink,bg)+.05)/(Math.min(ink,bg)+.05)<3) {
    // Keep an explicitly selected color visible even on a similar background.
    if (rgb(color)) input.style.backgroundColor=ink>.18 ? "#101a30" : "#ffffff";
    else input.style.color=bg<.18 ? "#ffffff" : "#101a30";
  }
}
