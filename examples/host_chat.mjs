// Optional hook specifically for the prior Chat HTML prototype. Integrate equivalent logic
// in the real component lifecycle. send() is the existing authenticated agent request function.
import {renderAnalysis} from './inline.mjs';
export function connectHostChat(send, resolveFile) {
  const previousAnalyze=analyze, previousRender=render;
  render=function(){
    previousRender();
    state.thread.forEach((item,i)=>{
      if (!item.biologic) return;
      const row=document.getElementById('message-'+i);
      if(!row)return;
      for(const p of row.querySelectorAll(':scope > p:not(.question)'))p.remove();
      const target=document.createElement('div');
      row.querySelector('.agentTitle').after(target);
      renderAnalysis(target,item.biologic,resolveFile);
    });
  };
  let busy=false;
  analyze=async function(q,mode) {
    if(busy)return notify('上一条分析正在运行，请稍候。');
    const thread=state.thread, prior=thread.at(-1)?.biologic?.meta?.run_id;
    const item={q,mode,hits:[],context:'分析中',paragraphs:['正在处理这条请求…']};
    busy=true;thread.push(item);state.assistant=true;state.draft='';render();showLatest();
    try{
      const message=await send({prompt:q,reply_to:prior});
      if(!message){
        thread.splice(thread.indexOf(item),1);
        if(thread===state.thread)return previousAnalyze(q,mode);
        return;
      }
      item.context=message.meta?.synthetic?'合成验证':'电化学分析';
      item.paragraphs=[message.markdown];item.biologic=message;
    } catch {
      item.context='未完成';item.paragraphs=['未能完成这次分析，请核对输入与连接。'];
    } finally {
      busy=false;if(thread===state.thread){render();showLatest();}
    }
  };
}
