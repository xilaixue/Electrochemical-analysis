// Attach to an existing assistant message. No app, external libraries, iframe or HTML injection.
export function renderAnalysis(container, message, resolveFile) {
  const {meta={}, markdown='', artifacts=[]}=message;
  const root=document.createElement('div');
  root.setAttribute('class','bio-reply');
  const el=(tag,parent,text)=>{
    const node=document.createElement(tag); if (text!==undefined) node.textContent=text;
    parent.append(node); return node;
  };
  const names={'plot.png':'拟合与诊断','analysis.xlsx':'Excel','series.csv':'CSV','result.json':'JSON','report.html':'完整报告'};
  function source(file) {
    if (!Object.hasOwn(names,file.name)||!/^[a-f0-9]{24}$/.test(meta.run_id||'')) return;
    const raw=resolveFile?resolveFile(meta.run_id,file.name):file.url;
    if (!raw) return;
    const target=new URL(raw,location.href);
    if (!/^https?:$/.test(target.protocol)||target.origin!==location.origin||target.username||target.password) return;
    return target.href;
  }
  function text(parent,s){
    for (const token of s.split(/(\*\*[^*]+\*\*)/g)){
      const value=token.replace(/\\([\\_*!\[\]<>|~#\x60])/g,'$1');
      if (token.startsWith('**')&&token.endsWith('**')) el('strong',parent,value.slice(2,-2));
      else parent.append(document.createTextNode(value));
    }
  }
  const lines=markdown.split('\n').filter(l=>!l.startsWith('![拟合图与诊断](')&&!l.startsWith('[result.json]('));
  const figure=artifacts.find(f=>f.role==='image'&&f.name==='plot.png');
  function addFigure(){
    const href=figure&&source(figure); if (!href) return;
    const box=el('div',root); box.className='bio-figure';
    const img=el('img',box);img.alt=(meta.synthetic?'合成数据 · ':'')+meta.method+' 曲线与诊断，点按放大';
    img.src=href;img.tabIndex=0;img.setAttribute('role','button');img.setAttribute('aria-pressed','false');
    const toggle=()=>{img.setAttribute('aria-pressed',String(box.classList.toggle('zoom')));};
    img.addEventListener('click',toggle);
    img.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle();}});
    img.addEventListener('error',()=>{box.textContent='图片暂时无法加载，请检查本次消息的附件权限。';});
  }
  let added=false;
  for(let i=0;i<lines.length;i++){
    const line=lines[i];if(!line.trim())continue;
    if(line.startsWith('|')&&lines[i+1]?.startsWith('|---')){
      if(!added){addFigure();added=true;}
      const frame=el('div',root);frame.className='bio-scroll';const table=el('table',frame);
      const row=(str,header)=>{
        const tr=el('tr',table);
        for(const v of str.slice(1,-1).split(/(?<!\\)\|/))text(el(header?'th':'td',tr),v.trim());
      };
      row(line,true);i++;
      while(lines[i+1]?.startsWith('|'))row(lines[++i],false);
    }else{
      const p=el('p',root); if(line.startsWith('- '))p.className='bio-note';
      text(p,line.replace(/^- /,'• '));
    }
  }
  if(!added)addFigure();
  const nav=el('div',root);nav.className='bio-files';
  for(const file of artifacts.filter(f=>f.role==='file')){
    const href=source(file);if(!href)continue;
    const a=el('a',nav,names[file.name]);a.href=href;a.download=file.name;
  }
  container.replaceChildren(root);
}
