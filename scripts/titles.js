// Render captions after the 3D pass. Let Chromium shape Unicode and bidi text.
export function titles(w,h,lang,cues,proof=[]){
  const out=document.createElement('canvas');
  out.width=w; out.height=h;
  const g=out.getContext('2d',{alpha:false});
  out.lang=lang;
  const segment=(s,granularity)=>Array.from(new Intl.Segmenter(lang,{granularity}).segment(s),p=>p.segment);
  const max=w*.79;
  const cache=new Map();
  function layout(s){
    if(cache.has(s)) return cache.get(s);
    for(let sz=54;sz>=36;sz-=2){
      const size=sz*w/1080;
      const font='750 '+size+'px "Avenir Next","Helvetica Neue",Arial,"Noto Sans","DejaVu Sans",sans-serif';
      g.font=font;
      const width=x=>g.measureText(x.trim()).width;
      const tokens=(/\s/u.test(s)?s.match(/\S+\s*/gu):segment(s,'word'));
      let rows=[],line='';
      for(const token of tokens){
        for(const word of width(token)>max?segment(token,'grapheme'):[token]){
          if(line.trim() && width(line+word)>max){rows.push(line.trim());line='';}
          line+=word;
        }
      }
      if(line.trim()) rows.push(line.trim());
      if(rows.length===2){
        let cost=Infinity;
        for(let i=1;i<tokens.length;i++){
          const a=tokens.slice(0,i).join('').trim(),b=tokens.slice(i).join('').trim();
          if(!a || !b || /^[,.:;!?%。，！？]/u.test(b))continue;
          const wa=width(a),wb=width(b),delta=Math.abs(wa-wb);
          if(Math.max(wa,wb)<=max && delta<cost){rows=[a,b];cost=delta;}
        }
      }
      if(rows.length<=2 || (rows.length==3 && sz<=42)){
        const res={rows,font,size,width:Math.max(...rows.map(x=>g.measureText(x).width))};
        cache.set(s,res);return res;
      }
    }
    throw Error('Split long narration caption: '+s.slice(0,40));
  }
  cues.forEach(c=>layout(c.text));
  return (canvas,time)=>{
    g.drawImage(canvas,0,0);
    const ref=proof.findLast(item=>time>=item.at);
    if(ref){
      g.save();
      const unit=w/1080, y=h*.082;
      g.font='bold '+(33*unit)+'px Menlo,Consolas,"DejaVu Sans Mono",monospace';
      const text=ref.file+(ref.symbol?' / '+ref.symbol:'');
      let label=text;
      const prefix=ref.tag+'   ';
      while(label.length>1&&g.measureText(prefix+label).width>w*.818)label=label.slice(1);
      if(label!==text)label='…'+label;
      const len=g.measureText(prefix+label).width;
      const left=w*.5-len/2;
      g.fillStyle='rgba(8,19,30,.91)';
      g.beginPath();g.roundRect(left-21*unit,y-34*unit,len+42*unit,68*unit,17*unit);g.fill();
      g.textBaseline='middle';g.textAlign='left';g.direction='ltr';
      g.fillStyle='#73edca';g.fillText(ref.tag,left,y);
      g.fillStyle='#fff9eb';g.fillText(label,left+g.measureText(prefix).width,y);
      g.restore();
    }
    const cue=cues.find(c=>time>=c.start && time<c.end);
    if(cue){
      const {rows,font,size,width}=layout(cue.text);
      const cy=h*(cue.y??.806),x=w*.48,dy=size*1.24,pad=.022*w;
      const y=cy-(rows.length-1)*dy/2;
      const height=rows.length*dy+pad*1.45;
      g.beginPath();g.roundRect(x-width/2-pad,cy-height/2,width+2*pad,height,pad*.88);
      g.fillStyle='rgba(10,18,33,.88)';g.fill();
      g.font=font;g.textAlign='center';g.textBaseline='middle';
      g.direction=/^[\s\d.,!?…]*[\u0590-\u08ff]/u.test(cue.text)?'rtl':'ltr';
      g.fillStyle='#fffaf0';
      rows.forEach((s,i)=>g.fillText(s,x,y+i*dy+size*.035));
    }
    return out.toDataURL('image/jpeg',.97).split(',')[1];
  };
}
