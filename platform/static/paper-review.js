(() => {
  "use strict";
  let keys=null;
  const math=node=>window.proseEditor.mathIn(node);
  const fmt=n=>n==null?"—":String(n);
  const option=(select,value,text)=>select.add(new Option(text,value));
  const makeId=()=>[...crypto.getRandomValues(new Uint32Array(4))].join("-");
  // Align the symbols the two readings disagree on, retaining positions in
  // each original textarea even when an answer spans several regions.
  function comparisonHints(segments){
    const hints=new Map(),pages=new Map();
    const record=(seg,hint)=>{
      if(!hints.has(seg))hints.set(seg,[]);
      if(hints.get(seg).length<10)hints.get(seg).push(hint);
    };
    const numbers=(text,seg)=>Array.from(text.matchAll(/[-+−]|\d+|\\(?:sqrt|infty|pm)\b/g),
      m=>({value:m[0].replace("−","-"),start:m.index,end:m.index+m[0].length,seg}));
    for(const seg of segments){
      if(!pages.has(seg.page))pages.set(seg.page,[]);
      pages.get(seg.page).push(seg);
      if(seg.check_lines?.length){
        const lines=seg.text.split("\n");
        for(const n of seg.check_lines){
          if(!Number.isInteger(n)||n<1||n>lines.length||!lines[n-1].length)continue;
          const start=n===1?0:lines.slice(0,n-1).join("\n").length+1;
          record(seg,{start,end:start+lines[n-1].length,line:n});
        }
      }
      const local=seg.formula_check;
      const compare=local?.status==="disagree"&&Array.isArray(local.values);
      if(compare||seg.issues?.includes("check_coefficient_signs")){
        for(const m of seg.text.matchAll(/(\\[a-zA-Z]+|[a-zA-Zλαβμ])_\{?(\d+)\}?\s*=\s*([-+−]?\s*\d+(?:\.\d+)?)/g)){
          // Select just the signed coefficient so replacing it keeps the original spacing.
          const symbol=({"λ":"\\lambda","α":"\\alpha","β":"\\beta","μ":"\\mu"})[m[1]]||m[1];
          const other=compare&&local.values.find(([sym,index])=>sym===symbol&&index===m[2]);
          if(compare&&(!other||m[3].replace(/[\s+]/g,"").replace("−","-")===other[2]))continue;
          const start=m.index+m[0].length-m[3].length;
          record(seg,{start,end:m.index+m[0].length,label:m[0]+(other?"  /  "+other[2]:""),local:!!other});
        }
      }
    }
    for(const parts of pages.values()){
      const second=parts.find(seg=>seg.second_reading)?.second_reading;
      if(!second)continue;
      const a=parts.flatMap(s=>numbers(s.text,s)),b=numbers(second);
      if(!a.length||a.length>750||b.length>750)continue;
      const len=Array.from({length:a.length+1},()=>new Uint16Array(b.length+1));
      for(let i=a.length-1;i>=0;i--)for(let j=b.length-1;j>=0;j--)
        len[i][j]=a[i].value===b[j].value?1+len[i+1][j+1]:Math.max(len[i+1][j],len[i][j+1]);
      let i=0,j=0;
      while(i<a.length||j<b.length){
        if(i<a.length&&j<b.length&&a[i].value===b[j].value){i++;j++;continue;}
        const x=i,y=j;
        while((i<a.length||j<b.length)&&!(i<a.length&&j<b.length&&a[i].value===b[j].value)){
          if(j===b.length||(i<a.length&&len[i+1][j]>=len[i][j+1]))i++;else j++;
        }
        const first=a[x]||a.at(-1),last=i>x?a[i-1]:first;
        const piece=(s,u,v)=>s.slice(u,Math.min(u+5,v)).map(t=>t.value).join(" ")+(v-u>5?"…":"")||"∅";
        record(first.seg,{start:first.start,end:last.seg===first.seg?last.end:first.end,
          label:piece(a,x,i)+"  /  "+piece(b,y,j)});
      }
    }
    return hints;
  }
  function viewer(ctx,sheet,answer,seg,quick=true,onSave=null) {
    const {tr,pageUrl}=ctx;
    if(!sheet?.pages.length)throw new Error(tr("This copy was re-split. Review the new page assignments.","试卷已重新分卷，请核对新归属。"));
    const page=seg?.page||sheet.pages[0].page;
    const pages=sheet.pages.map(p=>({page:p.page,url:pageUrl(sheet.file_id,p.page),label:tr("PDF page ","PDF 第 ")+p.page}));
    const params=new URLSearchParams({source:seg?.source||"",sheet:sheet.id,qid:answer.qid,revision:answer.id});
    window.paperViewer.open({pages,page,box:seg?.box,quickUrl:quick&&seg?.source?pageUrl(sheet.file_id,page)+"?"+params:"",
        title:tr("Copy ","试卷 ")+sheet.ordinal+" · "+(ctx.questions.find(q=>q.id===answer.qid)?.label||tr("Unassigned","待归属")),
        qid:answer.qid,questions:answer.qid?ctx.questions:[],onError:ctx.fail,
        locate:async qid=>{
          const {answer:target}=await ctx.get("answer/"+sheet.id+"?qid="+encodeURIComponent(qid));
          if(!target?.segments.length)throw new Error(tr("This question has no linked region yet.","这道题尚未关联答题区域。"));
          return ()=>viewer(ctx,sheet,target,target.segments[0],false);
        },
        editable:!!onSave,onSave:onSave||undefined});
  }
  function prose(ctx,title,text,open=false) {
    const d=ctx.el("details","pg-fold");
    d.open=open;
    d.append(ctx.el("summary","",title),ctx.el("div","pgr-prose",text));
    math(d);return d;
  }
  function formula(node,piece){
    if(piece.tex===undefined)node.append(document.createTextNode(piece.raw));
    else{
      const span=document.createElement("span");
      if(piece.display)span.className="pgr-display";
      try{
        window.katex.render(piece.tex,span,{displayMode:!!piece.display,throwOnError:false,trust:false,strict:"ignore",maxSize:20,maxExpand:1000});
      }catch(e){span.textContent=piece.raw;}
      node.append(span);
    }
  }
  // Literal alternatives only. Never infer the intended vector from the key,
  // discard the surrounding calculation or apply an edit without a teacher.
  function columnVectors(text){
    const result=[];
    for(const m of text.matchAll(/\\begin\{([bp]?matrix|array)\}(\{c\})?([^&]{1,360}?)\\end\{\1\}/g)){
      if((m[1]==="array")!==!!m[2])continue;
      const cells=m[3].trim().split("\\\\").map(x=>x.replace(/\s/g,"").replace(/−/g,"-"));
      if(cells.length<2||cells.length>8||!cells.every(x=>/^[+-]?(?:\d{1,6}(?:\.\d{1,6}|\/\d{1,6})?[a-zA-Z]?|[a-zA-Z]|\\frac\{[+-]?\d{1,6}\}\{\d{1,6}\})$/.test(x)))continue;
      const start=m.index+m[0].indexOf(m[3]);
      result.push({cells,start,end:start+m[3].length,left:m.index,right:m.index+m[0].length,
        short:cells.map(x=>x.replace(/\\frac\{([^}]+)\}\{([^}]+)\}/,"$1/$2")).join(", ")});
    }
    return result;
  }
  function vectorChoices(ctx,input,second){
    const {el,tr,button}=ctx;
    const alternatives=columnVectors(second),initial=new Set(columnVectors(input.value).map(x=>x.short));
    const different=new Map(alternatives.filter(v=>!initial.has(v.short)).map(v=>[v.short,v]));
    if(!different.size)return null;
    const panel=el("details","pgr-vector-options");
    const title=el("summary","",tr("Check column vectors","对照列向量")+" · "+different.size);
    const hint=el("p","pg-small pg-muted"),buttons=el("div","pg-actions");
    hint.setAttribute("aria-live","polite");panel.append(title,hint,buttons);
    let undo=null;
    const current=()=>columnVectors(input.value).find(v=>v.left<=input.selectionStart&&v.right>=input.selectionEnd);
    const replace=(start,end,text)=>{
      input.setRangeText(text,start,end,"select");
      input.dispatchEvent(new Event("input"));
      input.focus();update();
    };
    const update=()=>{
      if(!panel.open)return;
      const target=current();
      hint.textContent=target?tr(`Selected (${target.short}). Check the scan and choose a second reading to replace this column.`,
        `当前列 (${target.short})。对照笔迹后，点击复读结果替换这一列。`):
        tr("Place the cursor inside a column in the transcript to compare it with the second reading.","把光标放在下方原文的列向量内，再对照原卷选择复读结果。");
      buttons.replaceChildren();
      for(const item of [...different.values()].slice(0,12)){
        const b=button("("+item.short+")",()=>{
          const v=current();
          if(!v||item.cells.length!==v.cells.length)return;
          const text=item.cells.join("\\\\");
          undo={start:v.start,prior:input.value.slice(v.start,v.end),end:v.start+text.length,
            after:input.value.slice(0,v.start)+text+input.value.slice(v.end)};
          replace(v.start,v.end,text);
        },"btn pgr-vector-option");
        b.disabled=!target||item.cells.length!==target.cells.length||item.short===target.short;
        buttons.append(b);
      }
      if(undo&&undo.after===input.value)buttons.append(button(tr("Undo replacement","撤销替换"),()=>{
        const last=undo;undo=null;replace(last.start,last.end,last.prior);
      },"pg-link pgr-vector-undo"));
    };
    panel.ontoggle=update;
    for(const event of ["input","click","keyup","select"])input.addEventListener(event,update);
    return panel;
  }
  // Display the exact working line alongside the crop. Keep a multi-line
  // formula together even when the caret is inside a matrix environment.
  function linePreview(ctx,input){
    const {el,tr}=ctx;
    const wrapper=el("div","pgr-live");
    const label=el("div","pg-small pg-muted"),content=el("div","pgr-live-formula");
    wrapper.append(label,content);
    let previous="",timer;
    function update(){
      const text=input.value,pos=input.selectionStart;
      let left=pos?text.lastIndexOf("\n",pos-1)+1:0,right=text.indexOf("\n",pos);
      if(right===-1)right=text.length;
      const delimiters=/(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$|(?<!\\)\$(?!\$)[\s\S]*?(?<!\\)\$(?!\$)|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)/g;
      for(const m of text.matchAll(delimiters)){
        if(m.index>right)break;
        if(m.index+m[0].length<=left)continue;
        left=Math.min(left,m.index);
        right=Math.max(right,m.index+m[0].length);
      }
      const line=text.slice(left,right);
      const number=text.slice(0,left).split("\n").length;
      wrapper.hidden=!line.trim()||line.length>6000||!/(?:\$|\\[[(])/.test(line);
      if(wrapper.hidden)return;
      label.textContent=tr("Line ","第 ")+number+tr(" · transcription"," 行 · 转写预览");
      if(previous===line)return;
      previous=line;
      content.textContent=line;
      math(content);
      content.scrollLeft=0;content.scrollTop=0;
    }
    const schedule=()=>{clearTimeout(timer);timer=setTimeout(()=>{if(wrapper.isConnected)update();},85);};
    for(const event of ["input","select","keyup","click"])input.addEventListener(event,schedule);
    update();
    return {wrapper,update};
  }
  function answerBody(ctx,container,sheet,res) {
    const {el,tr,button}=ctx;
    for(const seg of res.view||[]){
      const block=el("section","pgr-region");
      const sourceButton=button(tr("p. ","第 ")+seg.page+(tr(" · Original"," 页 · 原卷")),()=>viewer(ctx,sheet,res.answer,seg),"pg-link pgr-source");
      if(sheet&&!res.sourceInBar)block.append(sourceButton);
      if(seg.kind==="diagram"&&sheet){
        const img=el("img","pgr-diagram");
        img.src=ctx.pageUrl(sheet.file_id,seg.page)+"?"+new URLSearchParams({sheet:sheet.id,qid:res.answer.qid,source:seg.source,revision:res.answer.id});
        img.alt=tr("Handwritten diagram","手绘图形");img.loading="lazy";
        block.append(img);
      }
      const written=el("div","pgr-handwriting");
      for(const para of seg.paragraphs){
        const line=el("div","pgr-line");
        for(const piece of para.pieces){
          const flags=piece.indexes.map(i=>seg.annotations[i]).filter(n=>n.status!=="correct");
          const text=el(flags.length?"mark":"span");
          text.dataset.notes=piece.indexes.map(i=>seg.annotations[i].id).join(" ");
          formula(text,piece);line.append(text);
          for(const i of piece.markers){
            const note=seg.annotations[i];
            if(note.status!=="correct"&&sheet){
              const btn=button(note.id,()=>viewer(ctx,sheet,res.answer,seg),"pgr-badge");
              btn.title=tr("View original evidence","查看原卷依据");line.append(btn);
            }
          }
        }
        written.append(line);
      }
      block.append(written);
      if(seg.second_reading)block.append(prose(ctx,tr("Check second reading · digits differ","核对第二次转写 · 数字存在差异"),seg.second_reading));
      container.append(block);
    }
    if(!res.view?.length||res.answer.status==="blank"){
      container.append(el("p","pg-muted",res.answer.status==="blank"?tr("Teacher-confirmed blank.","教师已确认空白。"):
          tr("No linked handwriting yet. Select the region on the scan.","尚未关联手写区域，请在原卷框选。")));
    }
  }
  function evidenceCard(ctx,q,i,sheet,ans,compact=false) {
    const {el,tr,button}=ctx;
    const card=el("section","pgr-op-item"),top=el("div","pg-row");
    if(!i){
      card.append(el("p","pg-warn",tr("No evidence for this criterion.","本项缺少依据。")));return card;
    }
    top.append(el("strong","",i.id+"　"+fmt(i.score)+" / "+q.criteria.find(c=>c.id===i.id)?.points));
    const seg=ans.segments.find(s=>s.source===i.source);
    if(sheet&&seg)top.append(button(tr("Original","原卷"),()=>viewer(ctx,sheet,ans,seg),"pg-link"));
    card.append(top,el("div","pgr-prose",i.reason));
    const detail=compact?el("details","pgr-evidence"):card;
    if(compact)detail.append(el("summary","",tr("Quoted work & reference","作答原文与参考依据")));
    if(i.quote)detail.append(el("blockquote","pgr-prose",i.quote));
    detail.append(el("p","pg-muted pg-small",tr("Reference · ","依据 · ")+i.reference));
    if(compact)card.append(detail);
    return card;
  }
  function opinion(ctx,container,q,result,sheet,ans) {
    const {el,tr}=ctx;
    container.append(el("strong","pgr-op-score",fmt(result?.score)+" / "+q.points));
    if(!result){container.append(el("p","pg-muted",tr("No reliable score yet.","暂无可靠建议分。")));return;}
    container.append(el("p","",result.summary));
    for(const i of result.items)container.append(evidenceCard(ctx,q,i,sheet,ans));
    if(result.problems.length)container.append(el("p","pg-warn",result.problems.join(" · ")));
    math(container);
  }
  async function past(ctx,runId){
    const {tr,el,dialog,sheets}=ctx;
    const data=await ctx.get("history/"+runId);
    const sheet=sheets.find(s=>s.id===data.run.sheet_id);
    const {body}=dialog(tr("Grading history","历史评分")+" · v"+data.run.version,"pg-wide");
    body.append(prose(ctx,data.question.label+" · "+tr("Question","题目"),data.question.prompt),
      prose(ctx,tr("Reference","标准答案"),data.question.reference));
    if(!data.linked)body.append(el("p","pg-warn",tr("Pages reassigned. Previous location disabled.","页面已重分，旧位置已停用。")));
    answerBody(ctx,body,sheet,data);
    const cols=el("div","pg-pair");
    for(const [k,t] of [["standard",tr("Standard","标准评分")],["independent",tr("Independent","独立核验")]]){
      const r=data.run.result[k];if(!r)continue;
      const c=el("div","pgr-opinion");c.append(el("h3","",t));
      opinion(ctx,c,data.question,r,sheet,data.answer);cols.append(c);
    }
    body.append(cols);
  }
  function canUpdateAnswer(ctx){
    const c=ctx.controls;
    return c.tab==="review"&&c.mode==="formal"&&!c.bid&&!ctx.progress.active;
  }
  async function refreshAnswer(ctx,sheet,q,result){
    const entry=result.entry;
    if(ctx.current()&&entry&&canUpdateAnswer(ctx)&&entry.sheet_id===sheet.id&&entry.qid===q.id&&
        Number.isInteger(result.epoch)&&result.epoch>=ctx.a.epoch&&result.epoch<=ctx.a.epoch+1){
      sheet.answers[q.id]=entry;
      ctx.a.epoch=result.epoch;
      return ctx.moveWithinReview();
    }
    return ctx.refresh();
  }
  function editTranscript(ctx,sheet,q,res,advance){
    const {el,tr,button,dialog,confirm,dirty}=ctx;
    let edited=false;
    const change=()=>{edited=true;dirty(true);};
    const student=ctx.roster.find(r=>r.student_id===sheet.student_id);
    const copyName=student?student.number:tr("Copy ","临时卷 ")+sheet.ordinal;
    const {d,body}=dialog(tr("Check handwriting","校对手写作答")+" · "+q.label+" · "+copyName,"pg-wide pgr-editor",async()=>
      !edited||await confirm(tr("Discard these transcription edits?","放弃转写修改？")));
    d.addEventListener("close",()=>dirty(false));
    const ans=res.answer;
    const segments=structuredClone(ans.segments);
    const regionList=el("div","pgr-edit-list");
    const template=el("input");template.type="checkbox";
    template.checked=ctx.files.some(f=>f.id===sheet.file_id&&f.state==="template");
    const label=el("label","pg-inline");
    label.append(template,document.createTextNode(tr(" Use these boxes as layout hints for future scans"," 将这些位置用于后续扫描卷的版式定位")));
    function addRegion(){
      viewer(ctx,sheet,ans,{page:sheet.pages[0].page},false,(page,box)=>{
        segments.push({page,box,kind:"writing",text:""});change();paint();
      });
    }
    function paint(){
      regionList.replaceChildren();
      const inputs=new Map();
      function guides(){
        const hints=comparisonHints(segments);
        for(const [seg,{input,guide,preview}] of inputs){
          guide.replaceChildren();
          guide.hidden=!hints.has(seg);
          if(guide.hidden)continue;
          if(hints.get(seg).some(h=>h.line))guide.append(el("span","pg-small",
            tr("Check these equations on the scan. Keep any student errors.","这些等式前后不一致。请核对笔迹，保留学生原有的错误。")));
          if(hints.get(seg).some(h=>h.local))guide.append(el("span","pg-small",
            tr("Transcript / local reading · check the original","转写 / 本机识别 · 点击定位后对照原卷")));
          else if(hints.get(seg).some(h=>!h.line))guide.append(el("span","pg-small",seg.second_reading||!seg.issues?.includes("check_coefficient_signs")?
            tr("First / second reading · select to locate","初读 / 复读 · 点击定位"):tr("Check signs against the scan","对照原卷核实正负号")));
          for(const h of hints.get(seg)){
            const chip=el("button","pgr-symbol",h.line?tr("Check line ","核对第 ")+h.line+tr(""," 行"):h.label);
            chip.type="button";
            chip.onclick=()=>{
              input.focus();input.setSelectionRange(h.start,h.end);
              // Bring the start of a long matrix line into view in a wrapped textarea.
              const copy=input.cloneNode();
              copy.style.cssText="position:absolute;visibility:hidden;pointer-events:none;height:1px;min-height:0;overflow-y:scroll";
              copy.style.width=input.getBoundingClientRect().width+"px";
              copy.value=input.value.slice(0,h.start)+" ";
              input.parentElement.append(copy);
              input.scrollTop=Math.max(0,copy.scrollHeight-input.clientHeight/2);
              copy.remove();
              preview.update();
            };
            guide.append(chip);
          }
        }
      }
      for(const [idx,seg] of segments.entries()){
        const card=el("section","pgr-edit"),bar=el("div","pg-row");
        const buttons=el("div","pg-actions");
        buttons.append(button(tr("Adjust box","调整区域"),()=>viewer(ctx,sheet,ans,seg,false,(page,box)=>{
          if(page!==seg.page||JSON.stringify(box)!==JSON.stringify(seg.box))delete seg.source;
          seg.page=page;seg.box=box;change();paint();
        }),"pg-link"));
        if(idx>0)buttons.append(button(tr("Move up","上移"),()=>{
          segments.splice(idx,1);segments.splice(idx-1,0,seg);change();paint();
        },"pg-link"));
        if(segments.length>1)buttons.append(button(tr("Unlink","取消关联"),async()=>{
          if(!await confirm(tr("Unlink this region in the new revision?","在新修订中取消此区域关联？")))return;
          segments.splice(idx,1);change();paint();
        },"pg-link"));
        bar.append(el("strong","",`${idx+1} · PDF ${seg.page}`),buttons);
        const pair=el("div","pg-pair pgr-edit-pair");
        const img=el("img","pgr-crop");
        img.alt=tr("Source region","原卷区域");
        if(seg.source&&!q.tf_cell){
          img.src=ctx.pageUrl(sheet.file_id,seg.page)+"?"+new URLSearchParams({source:seg.source,sheet:sheet.id,qid:q.id,revision:ans.id});
        }else{
          img.src=ctx.pageUrl(sheet.file_id,seg.page)+"?"+new URLSearchParams({sheet:sheet.id,preview:seg.box.join(",")});
        }
        img.tabIndex=0;
        img.onclick=()=>viewer(ctx,sheet,ans,seg,false);
        img.onkeydown=e=>{if(e.key==="Enter")img.click();};
        const field=el("div","pg-form");
        const local=seg.formula_check;
        if(local?.box?.length===4&&local.status!=="agree"&&seg.source){
          const detail=el("img","pgr-formula-crop");
          detail.alt=tr("Handwritten coefficients","原卷中的系数");
          detail.src=ctx.pageUrl(sheet.file_id,seg.page)+"?"+new URLSearchParams({sheet:sheet.id,preview:local.box.join(",")});
          detail.onerror=()=>{detail.hidden=true;};
          field.append(detail);
        }
        const input=el("textarea");input.rows=6;input.value=seg.text;
        input.spellcheck=false;input.setAttribute("aria-label",tr("Transcription","转写原文")+" "+(idx+1));
        const guide=el("div","pgr-guide");
        const preview=linePreview(ctx,input);
        inputs.set(seg,{input,guide,preview});
        input.oninput=()=>{
          if(seg.text.split("\n").length!==input.value.split("\n").length)delete seg.check_lines;
          seg.text=input.value;change();guides();
        };
        const kind=el("select");
        option(kind,"writing",tr("Text / mathematics","文字与数学"));
        option(kind,"diagram",tr("Diagram · send region for grading","图形 · 批改时附区域图"));
        kind.value=seg.kind==="diagram"?"diagram":"writing";
        kind.onchange=()=>{seg.kind=kind.value;change();};
        const reread=button(tr("Reread this region","重新识别此区域"),async()=>{
          const {job_id}=await ctx.act("crop",{answer_id:ans.id,sheet_id:sheet.id,qid:q.id,page:seg.page,box:seg.box});
          const result=await ctx.awaitJob(job_id);
          if(!d.open)return;
          const look=dialog(tr("Proposed transcription","新转写建议"),"pg-wide");
          look.body.append(el("p","pg-pre",result.text),el("p","pg-warn",result.issues.join(" · ")),
            button(tr("Use this draft","采用这份草稿"),()=>{
              seg.text=result.text;seg.kind=result.kind;delete seg.check_lines;change();look.d.close();paint();
            },"btn primary"));
        },"pg-link");
        if(q.tf_cell){
          const choices=el("div","pg-actions");
          for(const letter of ["T","F"]){
            choices.append(button(letter,()=>{
              input.value=letter;
              input.dispatchEvent(new Event("input"));
            },"btn"));
          }
          input.rows=1;
          field.append(choices,input);
        }else{
          field.append(guide,preview.wrapper,input);
          const choices=seg.second_reading&&vectorChoices(ctx,input,seg.second_reading);
          if(choices)field.append(choices);
          field.append(kind,reread);
        }
        pair.append(img,field);card.append(bar,pair);
        if(seg.second_reading)card.append(prose(ctx,tr("Second reading · check differing numbers","第二次转写 · 核对数字差异"),seg.second_reading));
        if(seg.first_text&&seg.first_text!==seg.text)card.append(prose(ctx,tr("Original reading including deleted work","查看含划去内容的初次转写"),seg.first_text));
        regionList.append(card);
      }
      guides();
    }
    async function save(status,next=false){
      if(!segments.length)throw new Error(tr("Select a source area first.","请先选择原卷区域。"));
      if(q.tf_cell&&status==="ready"&&(segments.length!==1||!["T","F"].includes(segments[0].text.trim())))
        throw new Error(tr("Select T or F for this cell, or confirm it is blank.","请选择本格的 T、F 或确认空白。"));
      if(status==="blank"&&!await confirm(tr("Confirm this area is blank? The prior reading stays in history.",
        "确认答题区为空白？原识别版本将保留。")))return;
      const payload=segments.map(s=>({...s,text:status==="blank"?"":s.text,kind:status==="ready"&&s.kind!=="diagram"?"writing":s.kind}));
      const recheck=!res.cell.confirmed&&res.cell.flags.includes("recognition");
      const result=await ctx.act("edit",{sheet_id:sheet.id,qid:q.id,answer_id:ans.id,segments:payload,status,
        template:template.checked,recheck,with_entry:canUpdateAnswer(ctx)});
      dirty(false);d.close();ctx.controls.bid="";
      if(next)Object.assign(ctx.controls,advance,{continueEdit:advance});
      if(!next)ctx.notify(result.unchanged?tr("No edits. Marks kept.","转写未变，保留原评分。"):
        status==="review"?tr("Flagged for review.","已留待复核。"):
        Object.keys(result.recalculated||{}).length?tr("Revision saved. Regrading this answer only.","已保存修订，仅重算此题。"):
        tr("Transcription checked.","已确认转写。"));
      await refreshAnswer(ctx,sheet,q,result);
    }
    body.append(el("p","pg-small pg-muted",tr("Keep mistakes as written. Saving retains the previous reading and its source.",
      "保留原作答中的错误。保存后仍可查看上一版转写和原卷位置。")),regionList);
    const actions=el("div","pg-actions");
    actions.append(button(tr("+ Link another region","＋ 关联另一处作答"),addRegion));
    for(const h of res.template||[]){
      const p=sheet.pages.find(p=>p.position===h.position);
      if(p)actions.append(button(tr("Use template on p. ","套用模板 · 第 ")+p.page,()=>viewer(ctx,sheet,ans,
          {page:p.page,box:h.box},false,(page,box)=>{
            const ix=segments.findIndex(s=>s.page===page);
            if(ix<0)segments.push({page,box,kind:"writing",text:""});
            else {segments[ix].box=box;delete segments[ix].source;}
            change();paint();
          })));
    }
    const footer=el("div","pg-row pgr-edit-actions");
    const flags=el("div","pg-actions"),submit=el("div","pg-actions");
    flags.append(button(tr("Flag for review","保留待核"),()=>save("review"),"pg-link"),
      button(tr("Confirm blank","确认空白"),()=>save("blank"),"pg-link"));
    submit.append(button(advance?tr("Save & close","确认并关闭"):tr("Save & verify transcription","保存并确认转写"),()=>save("ready"),advance?"btn":"btn primary"));
    if(advance)submit.append(button(tr("Verify & next →","确认并校对下一题 →"),()=>save("ready",true),"btn primary pgr-verify-next"));
    const primary=submit.querySelector(".primary");
    primary.title="Ctrl + Enter";
    primary.setAttribute("aria-keyshortcuts","Control+Enter Meta+Enter");
    d.addEventListener("keydown",e=>{
      if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)&&!e.isComposing&&!e.repeat&&d.matches(":modal")&&
          [...document.querySelectorAll("dialog[open]")].at(-1)===d){
        e.preventDefault();primary.click();
      }
    });
    footer.append(flags,submit);
    body.append(actions,label);d.append(footer);paint();
  }
  async function unassigned(root,ctx,sheet) {
    const {el,tr,button,act}=ctx;
    const res=await ctx.get("answer/"+sheet.id);
    const card=el("section","pg-block");
    card.append(el("h2","",tr("Unassigned handwriting","未归属的作答片段")));
    for(const seg of res.answer.segments){
      const row=el("div","pg-actions"),select=el("select","pg-field");
      for(const q of ctx.questions)option(select,q.id,q.label);
      const doIt=async (qid,reason="")=>{
        const x=await act("assign",{sheet_id:sheet.id,answer_id:res.answer.id,source:seg.source,qid,reason});
        if(x.remaining)await ctx.refresh();else await ctx.go("scans");
      };
      const reason=el("input","pg-field");reason.placeholder=tr("Reason if not an answer","非作答内容需说明原因");
      row.append(button(tr("Original","原卷"),()=>viewer(ctx,sheet,res.answer,seg)),select,
         button(tr("Assign","关联到本题"),()=>doIt(select.value),"btn primary"),reason,
         button(tr("Exclude from answer","标记为非作答"),()=>doIt("",reason.value)));
      card.append(el("p","pg-pre",seg.text),row);
    }
    card.append(button(tr("Back to scans","返回扫描页"),()=>ctx.go("scans"),"pg-link"));
    root.replaceChildren(card);
  }
  function comparison(ctx,sheet,q,res,choose,propose) {
    const {el,tr,button,dialog}=ctx;
    const {d,body}=dialog(tr("Compare recommendations","比较两份评分建议")+" · "+q.label,"pgr-compare");
    const r=res.cell.result;
    const grid=el("div","pg-pair pgr-op-options");
    const opinions=[r.standard,r.independent];
    const adjustments=r.independent?.adjusted||[];
    const changes=[],matches=[];
    for(const item of q.criteria){
      const pair=opinions.map(o=>o?.items.find(i=>i.id===item.id));
      const differs=!pair[0]||!pair[1]||pair[0].score!==pair[1].score||adjustments.includes(item.id);
      (differs?changes:matches).push({id:item.id,pair});
    }
    for(const [key,title] of [["standard",tr("Standard rubric","标准答案对照")],["independent",tr("Independent check","独立数学核验")]]){
      const col=el("section","pgr-opinion"),result=r[key];
      col.append(el("h3","",title));
      const line=el("div","pg-row");
      line.append(el("strong","pgr-op-score",fmt(result?.score)+" / "+q.points));
      if(result?.score!=null && !res.cell.blocked){
        line.append(button(key==="standard"?tr("Use standard","本份采用标准评分"):tr("Use independent","本份采用核验建议"),
          async()=>{if(await choose(key))d.close();},"btn pgr-pick"));
      }
      col.append(line);
      if(!result)col.append(el("p","pg-muted",tr("No recommendation.","暂无建议。")));
      else if(result.score==null){
        const why=el("details","pgr-evidence pg-warn");
        const repeated=result.problems.some(code=>code.endsWith("check_repeated_deduction"));
        why.append(el("summary","",repeated?tr("Blocked · possible double deduction","疑似重复扣分，已拦截"):
          tr("Blocked · check the evidence","依据未通过校验，已拦截")),el("p","pg-small",result.problems.join(" · ")));
        col.append(why);
      }
      if(result?.summary)col.append(el("p","pgr-prose",result.summary));
      if(key==="independent"&&adjustments.length)col.append(el("p","pgr-credit",
        tr("Verified follow-through credit · ","已验算并保留连带步骤分 · ")+adjustments.join(", ")));
      grid.append(col);
    }
    body.append(grid);
    function compareItems(group,dest){
      for(const row of group){
        const line=el("div","pg-pair pgr-op-row");
        for(const item of row.pair)line.append(evidenceCard(ctx,q,item,sheet,res.answer,true));
        dest.append(line);
      }
    }
    if(changes.length){
      const changed=el("div","pgr-changes");
      changed.append(el("strong","",tr("Different or adjusted marks","分歧与连带调整")+" · "+changes.map(x=>x.id).join(", ")));
      compareItems(changes,changed);body.append(changed);
    }
    if(matches.length){
      const same=el("details","pg-fold pgr-matches");
      same.append(el("summary","",tr(`Same marks · ${matches.length} criteria`,`同分项 · ${matches.length} 项`)));
      compareItems(matches,same);body.append(same);
    }
    if(r.verification){
      const v=r.verification;
      const proof=el("details","pg-fold");
      const verdict={valid:tr("Valid","成立"),invalid:tr("Invalid","不成立"),uncertain:tr("Uncertain","待核")};
      proof.append(el("summary","",tr("Mathematical findings","数学核验依据")+" · "+(verdict[v.verdict]||v.verdict)),
        el("p","pgr-method",v.method));
      for(const [key,en,zh] of [["conditions","Conditions","条件"],["derivation","Derivation","推导"],["gaps","Gaps","缺口"],
          ["result","Result","结果"],["requirements","Method requirements","方法要求"],["contributions","Contributions","采分贡献"]]){
        const val=v[key];
        proof.append(el("p","pgr-prose",tr(en,zh)+" · "+(Array.isArray(val)?val.join(" · "):val)));
      }
      body.append(proof);
      if(v.verdict==="valid")body.append(button(tr("Propose this method for the whole class…","为全班本题起草补充规则…"),async()=>{d.close();await propose();},"pg-link"));
    }
    if(r.initial_independent){
      const previous=el("details","pg-fold");
      previous.append(el("summary","",tr("Before applying the policy","查看调整前的模型建议")));
      const original=el("div","pgr-original-opinion");
      opinion(ctx,original,q,r.initial_independent,sheet,res.answer);previous.append(original);body.append(previous);
    }
    math(body);
  }
  function eligible(sh,item) {
    const v=sh.answers[item.id];
    return sh.confirmed&&!sh.unassigned&&v?.state==="done"&&!v.review&&!v.confirmed&&
      v.score===item.points&&!v.flags.length&&v.status==="ready";
  }
  function bulkEntry(sh,item,mode) {
    const entry=sh.answers[item.id];
    return {sheet_id:sh.id,qid:item.id,choice:"standard",answer_id:entry.id,run_id:entry.run_id,
      batch_id:entry.batch_id,decision_id:entry.decision_id,mode};
  }
  function tableStrip(ctx,s,q,table,included,locate) {
    const {tr,el,button,questions,controls:c}=ctx;
    const pairs=table.cells.map(cell=>[cell,questions.find(item=>item.id===cell.qid)]);
    if(!pairs.length||pairs.some(([cell,item])=>!item||cell.revision!==s.answers[item.id]?.id))return null;
    const area=el("section","pgr-table-row");
    area.setAttribute("aria-label",tr("Review this T/F table","整排核对判断题"));
    const scroller=el("div","pgr-table-scroll"),strip=el("div","pgr-table-strip");
    strip.style.minWidth=pairs.length*33+"px";
    const boxes=table.cells.map(v=>v.box);
    const left=boxes[0][0],right=boxes.at(-1)[2],top=Math.min(...boxes.map(b=>b[1])),bottom=Math.max(...boxes.map(b=>b[3]));
    const preview=[left,Math.max(0,top-.004),right,Math.min(1,bottom+.004)];
    const image=el("img");
    image.src=ctx.pageUrl(s.file_id,table.page)+"?"+new URLSearchParams({sheet:s.id,preview:preview.join(",")});
    image.alt=tr("Original handwriting, in column order","原卷整排笔迹，按列排列");
    const row=el("div","pgr-table-cells");
    const full=[];
    for(const [cell,item] of pairs){
      const v=s.answers[item.id],available=included(s,item),flag=v.confirmed?"✓":v.review?"!":"";
      const state=v.confirmed?tr("Confirmed","已确认"):v.review?tr("Check","需核对"):tr("Unconfirmed","待确认");
      const jump=button("",()=>locate(s,item),"pgr-table-cell");
      jump.append(el("small","",String(item.tf_cell.column)),el("span","",cell.text+flag));
      jump.setAttribute("aria-label",item.label+" · "+cell.text+" · "+state);
      jump.title=jump.getAttribute("aria-label");
      if(q.id===item.id)jump.setAttribute("aria-current","true");
      if(v.review&&!v.confirmed)jump.classList.add("pg-warn");
      jump.disabled=!available||q.id===item.id;
      row.append(jump);
      if(available&&eligible(s,item))full.push(item);
    }
    strip.append(image,row);scroller.append(strip);area.append(scroller);
    requestAnimationFrame(()=>{
      const active=row.querySelector("[aria-current]");
      if(active)scroller.scrollLeft=active.offsetLeft-(scroller.clientWidth-active.offsetWidth)/2;
    });
    const foot=el("div","pg-row");
    foot.append(el("small","pg-muted",tr("! Check  ·  ✓ Confirmed","! 需核对　✓ 已确认")));
    if(full.length>1){
      const names=full.map(item=>item.tf_cell.column).join(", ");
      const approve=button(tr(`Confirm ${full.length} full marks in this row`,`确认本表 ${full.length} 格满分`),async()=>{
        const preview=el("figure","pgr-table-confirm-preview");
        const copy=el("canvas");
        copy.width=image.naturalWidth;copy.height=image.naturalHeight;
        copy.getContext("2d").drawImage(image,0,0);
        copy.setAttribute("aria-label",image.alt);
        const line=el("div");
        for(const [cell,item] of pairs)line.append(el("span","",full.includes(item)?cell.text:"—"));
        preview.append(copy,line);
        if(!await ctx.leave()||!await ctx.confirm(tr(
          `Confirm full marks on this copy in columns ${names}? Other cells stay unchanged.`,
          `确认本份试卷第 ${names} 格满分？其余格保留当前状态。`),preview))return;
        await ctx.act("bulk",{answers:full.map(item=>bulkEntry(s,item,c.mode))});
        const next=pairs.find(([,item])=>included(s,item)&&s.answers[item.id].review&&!s.answers[item.id].confirmed);
        if(next)c.qid=next[1].id;
        await ctx.refresh();
      },"pg-link pgr-table-confirm");
      approve.disabled=true;
      image.onload=()=>{approve.disabled=false;};
      if(image.complete&&image.naturalWidth)approve.disabled=false;
      foot.append(approve);
    }
    area.append(foot);
    return area;
  }
  async function mount(root,ctx){
    if(keys)document.removeEventListener("keydown",keys);
    const {tr,el,button,controls:c,questions,roster,sheets,a,v}=ctx;
    if(!sheets.length||!questions.length){
      const empty=el("div","pg-empty");empty.append(el("h2","",tr("No copies to review yet","还没有待复核的试卷")),
        button(tr("Open scans","打开扫描卷"),()=>ctx.go("scans"),"btn primary"));
      root.replaceChildren(empty);return;
    }
    const students=new Map(roster.map(r=>[r.student_id,r]));
    const allSheets=c.bid?sheets.filter(s=>Object.values(s.answers).some(a=>a.batch_id===c.bid)):sheets;
    const everyone=allSheets.length?allSheets:sheets;
    const single=everyone.length===1;
    if(single)c.search="";
    const selected=everyone.find(s=>s.id===c.sid)||everyone[0];
    if(c.qid===""&&selected.unassigned&&c.sid)return unassigned(root,ctx,selected);
    const q=questions.find(q=>q.id===c.qid)||
      questions.find(item=>everyone.some(sh=>included(sh,item)))||questions[0];
    c.qid=q.id;
    function included(s,question=q){
      const ans=s.answers[question.id];
      if(!ans)return false;
      if(c.bid&&ans.batch_id!==c.bid)return false;
      return ({all:true,review:(ans.review&&ans.state!=="ungraded")||!s.confirmed||!!s.unassigned,alternative:ans.flags.includes("alternative"),
        recognition:ans.status==="review"||ans.flags.includes("recognition")||!!s.unassigned,
        deductions:ans.score!=null&&ans.score<question.points,unconfirmed:!ans.confirmed})[c.filter]??true;
    }
    const list=everyone.filter(s=>included(s));
    const label=sh=>students.get(sh.student_id)?.number||tr("Copy ","临时卷 ")+sh.ordinal;
    const matches=sh=>!c.search||(label(sh)+" "+(students.get(sh.student_id)?.name||""))
      .toLowerCase().includes(c.search.trim().toLowerCase());
    const s=list.find(s=>s.id===c.sid&&matches(s))||list.find(matches)||list[0];
    c.sid=s?.id||"";
    ctx.setLocation();
    // Keep the current layout visible until the requested answer has arrived.
    let res;
    if(s){
      const path="answer/"+s.id+"?"+ctx.query()+"&qid="+encodeURIComponent(q.id)+"&epoch="+a.epoch;
      res=await ctx.get(path);
      if(!ctx.current())return;
      if(res.refresh || ctx.sameBoard && (res.answer.id!==s.answers[q.id].id ||
         res.cell.run_id!==s.answers[q.id].run_id || res.cell.state!==s.answers[q.id].state)){
        return ctx.refresh();
      }
    }
    const grid=el("div","pgr-shell");
    const tools=el("div","pgr-controls");
    const mode=el("select","pg-field");
    mode.setAttribute("aria-label",tr("Review order","批改顺序"));
    option(mode,"question",tr("By question","按题批改"));option(mode,"student",tr("By student","按学生批改"));mode.value=c.order;
    const quiz=el("select","pg-field pgr-select");
    quiz.setAttribute("aria-label",tr("Current question","当前题目"));
    for(const item of questions)option(quiz,item.id,`${item.label} · ${item.points} ${tr("pts","分")}`);
    quiz.value=q.id;
    const filter=el("select","pg-field");
    filter.setAttribute("aria-label",tr("Filter copies","筛选试卷"));
    for(const [val,en,zh] of [["all","All copies","全部试卷"],["review","Needs review","待复核"],["alternative","Alternative methods","不同解法"],
      ["recognition","Recognition issues","识别疑点"],["deductions","Deductions","有扣分"],["unconfirmed","Unconfirmed","尚未确认"]])option(filter,val,tr(en,zh));
    filter.value=c.filter;
    const switchTo=async (patch)=>{
      if(!await ctx.leave()){mode.value=c.order;quiz.value=q.id;filter.value=c.filter;return;}
      Object.assign(c,patch);ctx.setLocation();
      grid.inert=true;
      try{
        if("mode" in patch || "bid" in patch)await ctx.refresh();
        else await ctx.moveWithinReview();
      }finally{grid.inert=false;}
    };
    mode.onchange=()=>switchTo({order:mode.value});
    quiz.onchange=()=>switchTo({qid:quiz.value});
    filter.onchange=()=>switchTo({filter:filter.value});
    const progress=el("span","pgr-progress pg-small pg-muted");
    progress.setAttribute("role","status");
    mode.hidden=single||questions.length===1;
    quiz.hidden=questions.length===1;
    filter.hidden=single&&c.filter==="all";
    tools.append(mode,quiz,filter,progress);
    if(c.mode==="trial"||c.bid)tools.append(button((c.mode==="trial"?tr("Trial","试批"):tr("Batch","当前批次"))+" · "+tr("Show all formal marks","查看正式批改"),
      ()=>switchTo({mode:"formal",bid:"",filter:"all"}),"pg-link"));
    const side=el("aside","pgr-copies"),answer=el("section","pgr-answer"),score=el("section","pgr-score");
    const region=el("div","pgr-grid");region.append(side,answer,score);
    if(single){region.classList.add("pgr-single");side.hidden=true;}
    grid.append(tools,region);root.replaceChildren(grid);
    const locate=(sheet,question)=>switchTo({sid:sheet.id,qid:question.id});
    if(!s){
      const empty=el("div","pg-empty");
      const remaining=questions.find(item=>everyone.some(sh=>included(sh,item)));
      if(remaining){
        empty.append(el("p","pg-muted",tr("No matches for this question.","本题没有符合条件的作答。")),
          button(tr("Next matching question →","下一道匹配题目 →"),()=>switchTo({qid:remaining.id}),"btn primary"));
      }else if(c.filter==="recognition"){
        empty.append(el("p","pg-muted",tr("No further transcription checks in this selection.","当前范围内没有待校对的转写。")),
          button(tr("Open grading runs →","进入试批与重批 →"),()=>ctx.go("trial",{filter:"all",sid:"",qid:null}),"btn primary"));
      }else if(["review","unconfirmed"].includes(c.filter)){
        const pending=questions.find(item=>everyone.some(sh=>{
          const cell=sh.answers[item.id];
          return cell&&!cell.confirmed&&cell.state==="done"&&(!c.bid||cell.batch_id===c.bid);
        }));
        empty.append(el("p","pg-muted",tr("No more answers match this filter.","当前筛选下没有其他作答。")),
          pending?button(tr("Review remaining marks →","继续确认其余评分 →"),()=>switchTo({qid:pending.id,filter:"unconfirmed",search:""}),"btn primary"):
            button(c.mode==="trial"?tr("Trial report →","查看试批报告 →"):tr("View results →","查看成绩 →"),
              ()=>ctx.go(c.mode==="trial"?"trial":"results"),"btn primary"));
      }else empty.append(el("p","pg-muted",tr("No copies match this filter.","没有符合条件的试卷。")));
      if(c.filter!=="all")empty.append(button(tr("Show all copies","查看全部试卷"),()=>switchTo({filter:"all",search:""}),"pg-link"));
      region.replaceChildren(empty);return;
    }
    const person=students.get(s.student_id);
    const byStudent=c.order==="student";
    const menu=el("div","pgr-list");
    const heading=el("div","pg-row");
    heading.append(el("h3","",tr("Students","学生")),el("span","pg-small pg-muted",""+list.length));
    const search=el("input","pg-field pgr-search");search.type="search";search.placeholder=tr("ID or name","学号或姓名");
    search.value=c.search||"";
    search.autocomplete="off";
    search.setAttribute("aria-label",search.placeholder);
    const buttons=[];
    for(const sh of list){
      const item=sh.answers[q.id];
      const b=button("",()=>locate(sh,q),"pgr-person");
      const status=item.confirmed?"✓":!sh.confirmed||item.status==="review"?"?":item.flags.includes("alternative")?"◇":item.review&&item.state==="done"?"!":item.score==null?"·":"";
      b.append(el("span","pgr-state",status),el("span","pgr-number",label(sh)),el("span","pgr-mark",fmt(item.score)));
      if(item.confirmed)b.classList.add("pgr-done");
      if(item.review&&!item.confirmed)b.classList.add("pgr-check");
      if(sh.id===s.id)b.setAttribute("aria-current","true");
      b.title=students.get(sh.student_id)?.name||label(sh);menu.append(b);buttons.push([b,sh]);
    }
    const noMatch=el("p","pg-muted pg-small",tr("No matches","没有匹配的学生"));
    const inScope=el("p","pgr-search-hint pg-small",tr("Choose a match or press Enter.","请选择匹配的学生或按回车。"));
    side.append(heading,search,noMatch,inScope,menu);
    const chooser=button("",()=>{
      const open=region.classList.toggle("pgr-choose-open");
      chooser.setAttribute("aria-expanded",String(open));
      if(open){
        centerCurrent();
        search.focus({preventScroll:true});
      }
    },"pg-link pgr-choose");
    if(!single){
      side.id="pgr-people";
      chooser.setAttribute("aria-controls",side.id);
      chooser.setAttribute("aria-expanded","false");
      progress.before(chooser);
      side.addEventListener("keydown",e=>{
        if(e.key==="Escape"&&region.classList.contains("pgr-choose-open")){
          e.preventDefault();chooser.click();chooser.focus();
        }
      });
    }
    const {answer:ans,cell}=res;
    const r=cell.result;
    const allow=!cell.blocked&&s.confirmed&&!s.unassigned&&!!v.confirmed;
    const sequence=[];
    function add(sh,item){
      if(!included(sh,item))return;
      const entry=sh.answers[item.id];
      const read=entry.status==="review";
      const decide=sh.confirmed&&!sh.unassigned&&!entry.confirmed&&!read&&["done","failed"].includes(entry.state);
      if(read||decide||sh===s&&item===q)sequence.push({sh,item,read,decide});
    }
    if(byStudent)for(const sh of everyone)for(const item of questions)add(sh,item);
    else for(const item of questions)for(const sh of everyone)add(sh,item);
    const position=sequence.findIndex(x=>x.sh===s&&x.item===q);
    const following=[...sequence.slice(position+1),...sequence.slice(0,position)];
    const next=(role="decide")=>{
      const target=following.find(x=>x[role]&&matches(x.sh));
      return target?{sid:target.sh.id,qid:target.item.id}:null;
    };
    let syncBulk=()=>{},syncNext=()=>{};
    function searchList(){
      c.search=search.value;
      const visible=new Set(everyone.filter(matches));
      for(const [b,sh] of buttons)b.hidden=!visible.has(sh);
      const shown=list.filter(sh=>visible.has(sh));
      noMatch.hidden=!!shown.length;
      inScope.hidden=visible.has(s)||!shown.length;
      const outside=!!c.search.trim()&&!visible.has(s);
      score.inert=outside;answer.inert=outside;
      region.classList.toggle("pgr-outside",outside);
      const work=sequence.filter(it=>visible.has(it.sh));
      const read=work.filter(it=>it.read).length,decide=work.filter(it=>it.decide).length;
      const position=outside?tr(`${shown.length} matches`,`匹配 ${shown.length} 份`):
        tr(`Copy ${shown.indexOf(s)+1} / ${shown.length}`,`第 ${shown.indexOf(s)+1} / ${shown.length} 份`);
      chooser.textContent=position;
      chooser.setAttribute("aria-label",tr("Switch student","切换学生")+" · "+position);
      const pending=[
        read?tr(`${read} to transcribe`,`待校对 ${read} 题`):"",
        decide?tr(`${decide} answers to confirm`,`待确认 ${decide} 题`):""].filter(Boolean).join(" · ");
      progress.replaceChildren();
      if(!single)progress.append(el("span","pgr-desktop-pos",position+(pending?" · ":"")));
      if(pending)progress.append(pending);
      syncBulk();syncNext();
      centerCurrent();
    }
    function centerCurrent(){
      const chosen=menu.querySelector('[aria-current]:not([hidden])');
      if(!chosen)return;
      const row=chosen.getBoundingClientRect(),box=menu.getBoundingClientRect();
      menu.scrollTop+=row.top-box.top+(row.height-menu.clientHeight)/2;
      if(menu.scrollWidth>menu.clientWidth)menu.scrollLeft+=row.left-box.left+(row.width-menu.clientWidth)/2;
    }
    search.oninput=searchList;
    search.onkeydown=e=>{
      if(e.key!=="Enter"||e.isComposing)return;
      e.preventDefault();
      const first=buttons.find(([b])=>!b.hidden);
      if(first)first[0].click();
    };
    searchList();
    const formal=()=>ctx.go("trial");
    const raw=()=>viewer(ctx,s,ans,ans.segments[0],false);
    const pdfLink=button(tr("View PDF","查看原卷"),raw,"pg-link pgr-pdf");
    const standalone=single&&questions.length===1&&filter.hidden&&c.mode==="formal"&&!c.bid;
    if(standalone)tools.hidden=true;
    else tools.append(pdfLink);
    const head=el("div","pg-row pgr-title");
    const caption=/^\d+(?:[. (]*[a-z]\)?)?$/i.test(q.label)?tr("Question ","第 ")+q.label+tr(""," 题"):q.label;
    head.append(el("h2","",caption),
      el("span","pg-muted pg-small",(person?person.number+" "+person.name:label(s))+" · "+tr("Rev. ","转写 v")+ans.revision));
    const refs=el("div","pgr-refs");
    refs.append(prose(ctx,tr("Question","题面"),q.prompt+"\n"+q.special),prose(ctx,tr("Reference","参考答案"),q.reference));
    const sourceInBar=ans.segments.length===1;
    const aBar=el("div","pgr-answer-bar");
    aBar.append(button(tr("Edit transcription","校对转写"),()=>edit(),"pg-link"));
    if(standalone)refs.append(pdfLink);
    if(sourceInBar){
      const seg=ans.segments[0];
      refs.append(button(tr("p. ","第 ")+seg.page+tr(" · Original"," 页 · 笔迹"),()=>viewer(ctx,s,ans,seg),"pg-link pgr-source"));
    }
    refs.append(aBar);
    answer.setAttribute("aria-label",tr("Student answer","学生作答"));
    answer.append(head,refs);
    if(!s.confirmed||s.unassigned){
      answer.append(button(!s.confirmed?tr("Confirm student identity before signing off →","请先确认学生身份 →"):tr("Assign loose handwriting →","请先关联未分题的片段 →"),
        ()=>s.unassigned&&s.confirmed?ctx.openAnswer(s.id,""):ctx.go("scans",{scanId:s.id}),"pg-link pg-warn"));
    }
    if(ans.status==="review"){
      const flags=el("div","pgr-alert");
      const numeric=ans.issues.includes("numeric_readings_differ");
      const captions={
        check_handwriting:tr("Handwriting or crossed-out work","字迹或涂改"),
        check_page:tr("Check the scan and page sequence","请核对扫描页和页序"),
        check_numeric_lines:tr("Compare the inconsistent equations with the scan","请对照原卷核实不一致的等式"),
        check_coefficient_signs:tr("Check coefficient signs","请核对系数正负号"),
        uncertain_table_cell:tr("Blank, correction or ambiguous T/F entry","判断格空白、涂改或字母不清"),
        formula_disagreement:tr("Different coefficient readings","系数识别不一致，请对照笔迹"),
        formula_uncertain:tr("Unclear formula","公式字迹不清"),
        ink_unresolved:tr("Uncertain edits","涂改后保留的内容有疑点"),
        ink_check_failed:tr("Could not verify the edits","未能核实涂改内容"),
        blank_page:tr("Check blank page","请核实空白页"),
        no_visible_ink:tr("No visible handwriting","未见笔迹"),
        crossed_out_text:tr("Crossed-out text","划去的文字"),
        crossed_out_work:tr("Crossed-out working","划去的步骤"),
        overwritten_symbols:tr("Overwritten symbols","重描的符号"),
        missing_region:tr("Link the answer area","请关联作答区域"),
        manual_page:tr("Page needs manual transcription","此页需人工转写"),
        relink_required:tr("Check the page and region","请确认页码和区域"),
        numeric_reading_failed:tr("Second reading failed","数字复读失败"),
        blank:tr("Confirm the blank area","请确认空白区域"),blank_answer:tr("Check for blank parts","请核实空白小问")};
      flags.append(el("strong","",numeric?tr("The two numeric readings differ.","两次识别的数字不一致。"):tr("Check transcription","请核对转写")),
         el("div","pg-small",ans.issues.filter(x=>x!=="numeric_readings_differ")
           .map(x=>Object.hasOwn(captions,x)?captions[x]:x.replaceAll("_"," ")).join(" · ")));
      answer.append(flags);
    }
    const edit=async()=>{
      if(!await ctx.leave())return;
      if(manual||choice!==(cell.decision?.choice||"standard")){
        manual=false;choice=cell.decision?.choice||"standard";renderAnswer(choice);drawItems();
      }
      editTranscript(ctx,s,q,res,ans.status==="review"?next("read"):null);
    };
    const body=el("div","pgr-response");
    const strip=q.tf_cell&&res.table&&tableStrip(ctx,s,q,res.table,included,locate);
    if(strip)answer.append(strip);
    answer.append(body);
    const renderAnswer=key=>{
      body.replaceChildren();
      if(q.tf_cell&&sourceInBar){
        const seg=ans.segments[0];
        const sample=el("img","pgr-tf-sample");
        sample.alt=tr("Original table cell ","原卷判断格 ")+q.tf_cell.column;
        sample.src=ctx.pageUrl(s.file_id,seg.page)+"?"+new URLSearchParams({sheet:s.id,preview:seg.box.join(",")});
        const original=button("",()=>viewer(ctx,s,ans,seg,false),"pg-link");
        original.append(sample);
        body.append(original);
      }
      answerBody(ctx,body,s,{...res,sourceInBar,view:res.views?.[key]||res.view});
    };
    renderAnswer(cell.decision?.choice||"standard");
    if(r?.checks?.length){
      const checks=el("details","pg-fold");
      checks.append(el("summary","",tr("Calculation checks","程序验算")+" · "+r.checks.length));
      for(const ch of r.checks)checks.append(el("p",ch.ok?"pg-small":"pg-warn pg-small",ch.quote+"　"+ch.detail));
      answer.append(checks);
    }
    if(r?.initial){
      const retry=el("details","pg-fold");
      retry.append(el("summary","",tr("Follow-through checked · original rejected marks","连带错误已复查 · 查看被拦截的初评")));
      retry.addEventListener("toggle",()=>{
        if(!retry.open || retry.childElementCount>1)return;
        const original=el("div","pgr-opinion");
        opinion(ctx,original,q,r.initial,s,ans);retry.append(original);
      });
      answer.append(retry);
    }
    const hist=el("details","pg-fold pgr-history");
    hist.append(el("summary","",tr("History","修订与评分历史")+" · "+(res.history.runs.length+res.history.answers.length)));
    for(const h of res.history.answers)hist.append(prose(ctx,tr("Transcription ","转写 ")+h.revision,h.segments.map(s=>s.text).join("\n")));
    for(const h of res.history.runs)hist.append(button(`v${h.version} · ${fmt(h.result.standard.score)} / ${q.points} · ${new Date(h.created*1000).toLocaleString()}`,
      ()=>past(ctx,h.id),"pg-link pgr-history-action"));
    for(const h of res.history.decisions)hist.append(el("div","pg-small",`v${h.version} · ${h.mode} · ${h.choice} · ${h.score}　${h.reason}`));
    answer.append(hist);
    const top=el("div","pg-row pgr-scoretop");
    const total=el("div","pgr-total");
    const scoreBody=el("div","pgr-score-body");
    top.append(el("h3","",cell.confirmed?tr("Confirmed","已确认"):tr("Score","评分")),total);score.append(top,scoreBody);
    if(cell.previous || (cell.decision?.choice==="manual")){
      const old=cell.previous||cell.decision;
      scoreBody.append(el("div","pgr-alert",tr("Previous decision","原教师决定")+` · ${old.score} / ${q.points}　${old.reason}`));
    }
    const run=async verify=>{
      if(!await ctx.confirm(verify?tr("Run a new independent check for this answer?","对当前作答重新独立核验？"):
         tr("Regrade this answer? Previous decisions will remain in history.","重新批改这份作答？原教师结论保留在历史中。")))return;
      if(!await ctx.leave())return;
      await ctx.act("batch",{mode:c.mode,sheet_ids:[s.id],qid:q.id,single:true,confirmed:true,force:true,verify,request_id:makeId()});
      c.bid="";ctx.dirty(false);await ctx.refresh();
    };
    if(!r){
      const messages={recognition:tr("Check handwriting before grading.","请先核对原卷转写。"),pending:tr("Queued","排队中"),
        running:tr("Grading…","批改中…"),ungraded:tr("No current score.","暂无当前版本评分。"),blocked:tr("Check the transcription.","请核对转写。"),
        failed:tr("Model unavailable. No mark assigned.","模型调用失败，未给分。"),stale:tr("This result has expired.","该结果已过期。")};
      scoreBody.append(el("p","pg-muted",messages[cell.state]||"—"));
      if(ans.status==="review")scoreBody.append(button(tr("Check handwriting","校对原卷"),edit,"btn primary"));
      else if(cell.state==="ungraded")scoreBody.append(button(tr("Grading runs","试批与正式批改"),formal));
      else if(cell.state==="failed")scoreBody.append(button(tr("Retry","重试"),async()=>{await ctx.act("retry",{job_id:cell.job_id});await ctx.refresh();}));
    }
    const items=el("div","pgr-items"),footer=el("div","pgr-footer");
    let choice=cell.decision?.choice||"standard",values=[],reason,manual=false;
    async function propose(){
      const task=await ctx.act("supplement",{sheet_id:s.id,qid:q.id,answer_id:ans.id,run_id:cell.run_id});
      const data=await ctx.awaitJob(task.job_id);
      const dlg=ctx.dialog(tr("Accept this method for all copies","全班本题接受此解法"));
      const text=el("textarea","pg-field");text.rows=6;text.value=data.proposal;
      dlg.body.append(text,el("p","pg-muted",tr("Review this addition. Save a new policy, then compare and regrade the whole question.",
        "核对补充说明后保存新版本，再比较并统一重批本题。")),button(tr("Add to question","加入单题规则"),async()=>{
        if(!text.value.trim())return;
        const qs=structuredClone(questions);
        const target=qs.find(i=>i.id===q.id);
        target.special=[target.special,text.value.trim()].filter(Boolean).join("\n");
        if(await ctx.saveVersion({questions:qs,policy:v.policy,confirmed:true,reason:tr("Accepted method · ","补充解法 · ")+q.label})){
          dlg.d.close();await ctx.go("trial");
        }
      },"btn primary"));
    }
    const choose=async key=>{
      if(manual&&!await ctx.leave())return false;
      choice=key;manual=false;ctx.dirty(key!==(cell.decision?.choice||"standard"));renderAnswer(key);drawItems();return true;
    };
    if(r?.verification||r?.flags.includes("alternative")){
      const alt=el("div","pgr-alt");
      alt.append(el("strong","",tr(r.flags.includes("alternative")?"Alternative method":"Independent check",r.flags.includes("alternative")?"不同解法":"独立核验")+
        `　${fmt(r.standard.score)} → ${fmt(r.independent?.score)}`),
        el("p","pgr-prose",r.verification?.method||r.standard.summary),
        button(tr("Compare","比较建议"),()=>comparison(ctx,s,q,res,choose,propose),"pg-link"));
      scoreBody.append(alt);
    }
    if(r?.flags.some(x=>["equivalent_relation","false_relation","instruction","reference","recognition","math_uncertain","invalid_evidence","numeric_disagreement","check_omission","check_trivial_solution","check_partial"].includes(x))){
      const coeffs=r.checks?.find(ch=>ch.kind==="linear_relation")?.coefficients?.join(", ");
      const captions={instruction:tr("Ignore written grading instructions","忽略卷中改分指令"),reference:tr("Check the answer key","请核对标准答案"),
        equivalent_relation:tr("The written relation gives a valid tuple. Check the deduction.","学生写的关系式成立。请核实是否应扣分。")+" ("+coeffs+")",
        false_relation:tr("The written relation fails an exact check. Check the marks.","等式代入后不成立，请核实得分。"),
        recognition:tr("Check the scan","请核对原卷"),math_uncertain:tr("Unresolved mathematics","数学判断待核"),
        invalid_evidence:tr("Check scores and evidence","分数或依据未通过校验"),numeric_disagreement:tr("Calculation mismatch","程序验算分歧"),
        check_omission:tr("Verify any missing steps against the scan","请核实原卷是否确实缺少这一步"),
        check_partial:tr("Check partial marks against the full-or-zero rule","请核对部分分是否符合满分或零分规则"),
        check_trivial_solution:tr('Check “no trivial solution”. A homogeneous system always has the zero solution.',
          '请核对“没有平凡解”的表述。齐次方程组总有零解。')};
      scoreBody.append(el("p","pgr-alert",r.flags.map(k=>captions[k]).filter(Boolean).join(" · ")));
    }
    scoreBody.append(items);score.append(footer);
    const updateTotal=()=>{
      const value=manual?values.every(x=>x.score.value!==""&&x.score.checkValidity())?
          Math.round(values.reduce((n,x)=>n+x.score.valueAsNumber,0)*10000)/10000:null:
          choice==="manual"?cell.decision?.score:r?.[choice]?.score;
      total.textContent=fmt(value)+" / "+q.points;
    };
    function manualEdit(focusId,comment=false){
      if(!manual){
        manual=true;ctx.dirty(true);drawItems();
      }
      const field=values.find(x=>x.id===focusId)||values[0];
      if(field)(comment?field.comment:field.score).focus();
    }
    async function commit(){
      const data={sheet_id:s.id,qid:q.id,mode:c.mode,answer_id:ans.id,run_id:cell.run_id,batch_id:cell.batch_id,
        decision_id:(cell.decision||cell.previous)?.id||"",choice:manual?"manual":choice,reason:reason?.value||"",reviewed:true};
      if(manual) {
        if(values.some(v=>!v.score.reportValidity())||!reason.reportValidity())return;
        data.items=values.map(x=>({id:x.id,score:x.score.valueAsNumber,reason:x.comment.value,source:x.source.value,
          quote:x.old?.source===x.source.value?x.old.quote||"":""}));
      }
      if((cell.review||cell.previous)&&!await ctx.confirm(tr("Confirm your decision after checking the flagged evidence?","已核对疑点并确认本题评分？")))return;
      const advance=next();
      grid.inert=true;
      try{
        const result=await ctx.act("decide",{...data,with_entry:canUpdateAnswer(ctx)});
        if(c.tab!=="review"||!grid.isConnected)return;
        ctx.dirty(false);
        if(advance)Object.assign(c,advance);
        else ctx.notify(tr("All available marks in this selection have been checked.","当前范围内可确认的评分已处理完。"));
        await refreshAnswer(ctx,s,q,result);
        document.querySelector(".pgr-confirm")?.focus({preventScroll:true});
      }finally{grid.inert=false;}
    }
    function drawItems(){
      items.replaceChildren();footer.replaceChildren();values=[];reason=null;
      updateTotal();
      if(!r&&cell.state!=="failed")return;
      const mark=choice==="manual"?cell.decision:r?.[choice];
      if(choice==="independent")items.append(el("span","pg-small pgr-method",tr("Independent recommendation","独立核验建议")));
      for(const criterion of q.criteria){
        const i=mark?.items?.find(x=>x.id===criterion.id);
        const row=el("article","pgr-item");
        const line=el("div","pg-row");
        const partial=i?.score!=null && i.score<criterion.points;
        const id=el("strong",partial?"pgr-minus":"",`${i?.score==null?"?":partial?"−":"✓"}  ${criterion.id}`);
        line.append(id);row.append(line);
        if(manual){
          const scoreInput=el("input","pgr-amount");
          scoreInput.type="number";scoreInput.required=true;scoreInput.step="0.0001";scoreInput.min=0;scoreInput.max=criterion.points;
          scoreInput.value=i?.score??"";
          scoreInput.setAttribute("aria-label",criterion.id+" "+tr("score","得分"));scoreInput.oninput=updateTotal;
          const comment=el("textarea","pg-field");comment.rows=2;comment.value=i?.reason||"";
          comment.setAttribute("aria-label",criterion.id+" "+tr("comment","评语"));
          const source=el("select","pg-field");
          for(const [ix,seg] of ans.segments.entries())option(source,seg.source,`PDF ${seg.page} · ${tr("region","区域")} ${ix+1}`);
          if(i?.source)source.value=i.source;
          line.append(scoreInput,el("span","pg-muted","/ "+criterion.points));
          row.append(el("div","pg-small",criterion.full),comment,source);
          values.push({id:criterion.id,score:scoreInput,comment,source,old:i});
        }else{
          const b=button(fmt(i?.score)+" / "+criterion.points,()=>manualEdit(criterion.id),"pgr-points");
          b.title=tr("Adjust this mark","修改得分");b.disabled=!allow;line.append(b);
          const note=el("p","pgr-reason",i?.reason||criterion.full);
          note.ondblclick=()=>{if(allow)manualEdit(criterion.id,true);};
          if(partial || i?.score==null)row.append(note);
          const details=el("details","pgr-evidence");
          details.append(el("summary","",tr("Evidence","评分依据")));
          if(!partial&&i?.score!=null)details.append(note);
          if(i?.quote)details.append(el("blockquote","pgr-prose",i.quote));
          details.append(el("div","pg-small",tr("Key · ","标准答案 · ")+criterion.reference));
          if(i?.caused_by)details.append(el("p","pg-warn",tr("Follows ","连带错误源于 ")+i.caused_by));
          const seg=ans.segments.find(seg=>seg.source===i?.source)||ans.segments[0];
          const original=button(tr("Original","原卷"),()=>viewer(ctx,s,ans,seg),"pg-link pg-small");
          if(seg)(partial?row:details).append(original);
          row.append(details);
          row.onmouseenter=()=>answer.querySelectorAll("[data-notes]").forEach(n=>n.classList.toggle("pgr-highlight",n.dataset.notes.split(" ").includes(criterion.id)));
          row.onmouseleave=()=>answer.querySelectorAll(".pgr-highlight").forEach(n=>n.classList.remove("pgr-highlight"));
        }
        items.append(row);
      }
      if(manual || cell.previous?.choice==="manual" || cell.decision?.choice==="manual"){
        reason=el("textarea","pg-field");reason.rows=2;reason.required=true;
        reason.placeholder=tr("Reason for adjustment (required)","改分原因（必填）");reason.value=cell.decision?.reason||"";
        reason.oninput=()=>ctx.dirty(true);
        footer.append(reason);
      }
      updateTotal();
      const bar=el("div","pg-row");
      if(allow)bar.append(button(manual?tr("Cancel edit","取消编辑"):tr("Adjust marks","手动调整"),()=>{
        if(manual){manual=false;ctx.dirty(choice!==(cell.decision?.choice||"standard"));drawItems();}else manualEdit();
      },"pg-link"));
      if(allow && (manual||mark?.score!=null) && (manual||!r?.flags.includes("recognition"))){
        const checked=cell.confirmed&&!manual&&choice===cell.decision?.choice;
        const nextButton=button("",
          async()=>{
            if(cell.confirmed&&!manual&&choice===cell.decision?.choice){
              const n=next();if(n)await switchTo(n);else await ctx.go(c.mode==="trial"?"trial":"results");return;
            }
            await commit();
          },"btn primary pgr-confirm");
        syncNext=()=>{
          const complete=c.mode==="trial"?tr("Trial report →","试批报告 →"):tr("View results →","查看成绩 →");
          nextButton.textContent=checked?(next()?tr("Next pending →","下一项待办 →"):complete):
            next()?tr("Confirm & next →","确认并继续 →"):tr("Confirm mark","确认得分");
        };
        syncNext();
        nextButton.title="Ctrl + Enter";
        nextButton.setAttribute("aria-keyshortcuts","Control+Enter Meta+Enter");
        bar.append(nextButton);
      }
      footer.append(bar);
      math(items);
    }
    drawItems();
    if(!q.tf_cell&&ans.status!=="review"&&v.confirmed&&!["pending","running"].includes(cell.state)){
      const more=el("details","pg-fold pgr-more");
      more.append(el("summary","",tr("Regrade options","重批选项")),
        button(tr("Regrade this answer","重批本题"),()=>run(false),"pg-link"),
        button(tr("Independent verification","独立核验"),()=>run(true),"pg-link"));
      scoreBody.append(more);
    }
    const eligibleFull=buttons.filter(([,sh])=>eligible(sh,q));
    const visibleFullMarks=()=>eligibleFull.filter(([b])=>!b.hidden).map(([,sh])=>sh);
    if(eligibleFull.length){
      const bulk=button("",async()=>{
        const eligible=visibleFullMarks();
        if(!eligible.length)return;
        if(!await ctx.confirm(tr(`Confirm ${eligible.length} issue-free answers to ${q.label}?`,`确认本题 ${eligible.length} 份无疑点满分作答？`))||!await ctx.leave())return;
        await ctx.act("bulk",{answers:eligible.map(sh=>bulkEntry(sh,q,c.mode))});
        await ctx.refresh();
      },"pg-link pgr-bulk");
      syncBulk=()=>{
        const n=visibleFullMarks().length;
        bulk.hidden=!n;
        bulk.textContent=tr(`Confirm ${n} full marks`,`确认 ${n} 份满分`);
      };
      side.append(bulk);syncBulk();centerCurrent();
    }
    keys=e=>{
      if(!grid.isConnected||grid.inert||document.querySelector("dialog[open]")||e.isComposing)return;
      if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){
        if(e.target===search||score.inert||e.repeat)return;
        e.preventDefault();footer.querySelector(".pgr-confirm")?.click();return;
      }
      if(e.target.closest("input,textarea,select,[contenteditable]")||
         e.target.closest("button")&&!e.target.closest(".pgr-person,.pgr-confirm"))return;
      if(!["ArrowDown","ArrowUp"].includes(e.key))return;
      const scope=list.filter(matches);
      const nextSheet=scope[scope.indexOf(s)+(e.key==="ArrowDown"?1:-1)];
      if(nextSheet){e.preventDefault();locate(nextSheet,q);}
    };
    document.addEventListener("keydown",keys);
    const resume=c.continueEdit;
    c.continueEdit=null;
    if(resume?.sid===s.id&&resume.qid===q.id&&ans.status==="review")await edit();
  }
  window.paperReview={mount,history:past};
})();
