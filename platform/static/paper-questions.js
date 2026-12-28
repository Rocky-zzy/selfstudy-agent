(() => {
  "use strict";
  let handle, replace, suggested;
  const opt=(parent,value,text)=>parent.add(new Option(text,value));
  function mount(root,ctx) {
    const {el,button,dialog,confirm,tr,v,a,act,notify,fail,dirty,awaitJob}=ctx;
    const local = ctx.model_configured === false;
    const toolbar=el("div","pg-row pg-subhead");
    const title=el("div");
    title.append(el("h2","",tr("Questions & rubric","试题与采分点")),
      el("span","pg-muted pg-small",v.confirmed?tr("Confirmed · v","已确认 · v")+v.version:
      tr("Add each scored part, then confirm its criteria.","录入各计分小问，再确认采分点。")));
    const actions=el("div","pg-actions");
    const notice=el("div","pg-note");
    const editor=el("div");
    const bottom=el("div","pg-row pg-savebar");
    const reason=el("input","pg-field");
    reason.placeholder=tr("Reason for changes (optional)","变更原因（可选）");
    reason.maxLength=1500;reason.addEventListener("input",()=>dirty(true));
    let source=a.source_quiz;
    const save=async confirmed=>{
      const questions=handle.read();
      if (!questions.length)throw new Error(tr("Add a question first.","请先添加试题。"));
      const res=await ctx.saveVersion({questions,policy:v.policy,reason:reason.value,confirmed,source_quiz:source});
      if(res && confirmed)await ctx.go(ctx.files.length?"trial":"scans");
    };
    const suggest=async (id,question)=>{
      const original=JSON.stringify(question);
      const task=await act("suggest",{question});
      const result=await awaitJob(task.job_id);
      if(!editor.isConnected)return;
      if(JSON.stringify(handle.read().find(q=>q.id===id))!==original){
        notify(tr("The question changed. The proposal is available in Tasks.","试题已改动。请到后台任务查看原建议。"));return;
      }
      if(question.criteria.length && !await confirm(tr("Replace this draft rubric with the proposed criteria?",
            "用新建议替换这道题当前的采分点草稿？")))return;
      suggested(id,result.criteria);
      warnings(result.warnings);
    };
    function warnings(list) {
      notice.replaceChildren();
      for(const message of list||[])notice.append(el("div","",message));
      notice.hidden=!notice.childElementCount;
    }
    suggested=(id,criteria)=>{handle.replaceCriteria(id,criteria);handle.focus(id);dirty(true);};
    replace=(questions,flags=[],initial=false)=>{
      handle=window.paperEditor.mount(editor,{questions,total:a.total,onChange:()=>dirty(true),onSuggest:local?null:suggest});
      warnings(flags);
      if(!initial)dirty(true);
    };
    async function importQuestions(){
      let edited=false;
      const {body,d}=dialog(tr("Import materials","导入试题与答案"),"pg-wide",
        ()=>!edited||confirm(tr("Discard materials not yet imported?","放弃尚未导入的内容？")));
      const nav=el("div","pg-actions");
      const form=el("form","pg-form");
      form.autocomplete="off";
      const sourceBlock=el("div","pg-form");
      const detail=el("div","pg-muted pg-small");
      const load=el("button","btn primary",tr("Read materials","读取材料"));
      form.append(nav,sourceBlock,detail,load);body.append(form);
      const inputs={};
      let kind="text",bank;
      function label(parent,name,control) {
        const l=el("label","",name);l.append(control);parent.append(l);
      }
      function textArea(name,title) {
        const value=inputs[name]||el("textarea");
        value.rows=6;value.name=name;value.placeholder=tr("Paste text and LaTeX…","粘贴文字与 LaTeX…");
        inputs[name]=value;label(sourceBlock,title,value);
      }
      const ai=el("input");ai.type="checkbox";
      const aiLabel=el("label","pg-inline");
      if(local)aiLabel.textContent=tr("AI is not configured. Use text, a text-based PDF or a T/F table.",
        "尚未配置 AI。可以粘贴文字、导入含文字的 PDF 或添加判断表。");
      else aiLabel.append(ai,document.createTextNode(tr(" Use AI for scanned or complex layouts · "," 使用 AI 处理扫描件或复杂版式 · ")+a.models.provider));
      async function choose(next){
        kind=next;
        for(const node of nav.children)node.setAttribute("aria-pressed",String(node.dataset.source===next));
        sourceBlock.replaceChildren();
        load.textContent=next==="tf"?tr("Add table","添加判断表"):tr("Read materials","读取材料");
        detail.textContent=tr("The imported copy stays private to this assessment.","导入的副本仅保存在本次考试中。");
        if(next==="tf"){
          for(const [name,title,type,initial] of [
            ["tablePage",tr("Page per copy, counting the cover","判断表位于每份卷的第几页（含封面）"),"number","1"],
            ["tablePoints",tr("Points per cell","每题分值"),"number","2"],
            ["tableKey",tr("Key from left to right · 4–20 cells","从左到右输入标准答案 · 4 至 20 格"),"text",""]]){
            const input=inputs[name]||el("input");
            if(!inputs[name])input.value=initial;
            input.type=type;input.name=name;input.required=true;
            if(type==="number"){
              input.min=name==="tablePage"?"1":"0.0001";
              input.max=name==="tablePage"?"3200":"100000";
              input.step=name==="tablePage"?"1":"0.0001";
            }else input.placeholder="T F T F …";
            inputs[name]=input;label(sourceBlock,title,input);
          }
          detail.textContent=tr("Use only for a fixed page with one ruled two-row table in its upper half. Check the order on the first copy. Only the second row counts, other notes are ignored. This page stays local. The rest of a mixed paper uses your recognition service.",
            "适用于固定页码、上半页只有一张两行等宽判断表的试卷。请先核对首份卷的列序。仅按表内第二行评分，忽略页边草稿。此页在本机读取，混合试卷其他页仍使用已选识别服务。");
        }else if(next==="text"){
          textArea("questions",tr("Questions and points","试题与分值"));
          textArea("answers",tr("Answer key","标准答案"));
          sourceBlock.append(aiLabel);
        } else if(next==="files"){
          for(const name of ["questions","answers"]){
            const field=inputs[name+"File"]||el("input");
            field.type="file";field.accept=".pdf,.docx,.txt,.tex,.md";field.name=name;
            inputs[name+"File"]=field;
            label(sourceBlock,name==="questions"?tr("Question paper","试题文件"):tr("Answer key","标准答案文件"),field);
          }
          sourceBlock.append(aiLabel);
        }else{
          sourceBlock.append(el("p","pg-muted",tr("Reading question bank…","读取题库中…")));
          bank=bank||await ctx.get("sources");
          if(kind!==next)return;
          const select=el("select");
          select.name="paper";opt(select,"",tr("Select an assembled paper","选择已组试卷"));
          for(const p of bank.papers)opt(select,p.id,p.day+" · "+p.title);
          sourceBlock.replaceChildren();label(sourceBlock,tr("Assembled paper","已组试卷"),select);
          const list=el("div","pg-bank-list");
          sourceBlock.append(el("strong","",tr("Or choose approved paper questions","或选择已审核的纸质试题")),list);
          for(const q of bank.questions){
            const l=el("label","pg-inline"),check=el("input");
            check.type="checkbox";check.name="bank";check.value=q.id;
            l.append(check,document.createTextNode(` ${q.code} · ${q.title} (${q.points})`));list.append(l);
          }
          select.onchange=()=>list.querySelectorAll("input").forEach(x=>x.disabled=!!select.value);
          if(!bank.questions.length)list.append(el("p","pg-muted",tr("No approved questions yet.","暂无已审核的试题。")));
        }
      }
      for(const [key,caption] of [["text",tr("Paste","粘贴文字")],["files",tr("PDF / DOCX","上传文件")],["bank",tr("Question bank","题库与试卷")],["tf",tr("T/F table","判断表")]]){
        const b=button(caption,()=>choose(key),"btn ghost");
        b.dataset.source=key;nav.append(b);
      }
      form.addEventListener("input",()=>{edited=true;});
      await choose(kind);
      form.onsubmit=async e=>{
        e.preventDefault();load.disabled=true;
        try{
          let result;
          if(kind==="tf"){
            const page=inputs.tablePage.valueAsNumber,points=inputs.tablePoints.valueAsNumber;
            const key=inputs.tableKey.value.toUpperCase().replace(/[\s,，]+/g,"");
            if(!/^[TF]{4,20}$/.test(key))throw new Error(tr("Enter 4 to 20 letters, T or F.","请填写 4 至 20 个 T 或 F。"));
            const original=handle.read(),prior=original.filter(q=>q.tf_cell?.page===page);
            if(prior.length&&!await confirm(tr("Replace this page’s table, including edited prompts?","替换该页已有判断表及编辑过的题面？")))return;
            const keep=original.filter(q=>q.tf_cell?.page!==page);
            const rows=Array.from(key,(reference,i)=>({id:`TF${page}_${i+1}`,label:`TF ${page}.${i+1}`,
              prompt:tr(`True or false, item ${i+1}`,`判断题第 ${i+1} 题`),reference,points,tf_cell:{page,column:i+1,count:key.length}}));
            if(keep.length+rows.length>250||rows.some(r=>keep.some(q=>q.id===r.id||q.label===r.label)))
              throw new Error(tr("Check question count or duplicate labels.","请检查题目总数或重复题号。"));
            replace([...keep,...rows]);handle.focus(rows[0].id);d.close();return;
          }
          if(kind==="bank"){
            const data=new FormData(form);
            result=await ctx.request("/material",{paper_id:data.get("paper")||"",question_ids:data.getAll("bank")});
          }else{
            const formdata=new FormData(form);formdata.set("ai",ai.checked?"1":"0");
            detail.textContent=ai.checked?tr("Reading with the configured model…","正在使用指定模型读取…"):tr("Reading…","正在读取…");
            result=await ctx.form("material",formdata);
          }
          if(!d.open)return;
          if(!result.questions?.length)throw new Error(tr("No questions found. Add question numbers or use AI import.","未识别到题目。请添加题号或选择 AI 读取。"));
          if(handle.read().some(q=>q.prompt||q.reference) && !await confirm(tr("Replace the question draft with this import?","用这次导入的内容替换当前试题草稿？")))return;
          replace(result.questions,result.warnings);source=result.source_quiz||"";
          d.close();
        }catch(err){fail(err);}
        finally {load.disabled=false;}
      };
    }
    const imp=button(tr("Import","导入材料"),importQuestions,v.questions.length?"btn":"btn primary");
    if(!ctx.files.length)actions.append(imp);
    const all=button(tr("Suggest missing criteria","生成缺少的采分点"),async()=>{
      const qs=handle.read().filter(q=>!q.criteria.length);
      if(!qs.length)throw new Error(tr("Each question already has criteria.","每道题都已有采分点。"));
      if(qs.some(q=>!(q.points>0)||!q.prompt||!q.reference))throw new Error(tr("Complete the prompts, references and points first.","请先补齐题面、答案与分值。"));
      if(!await confirm(tr(`Generate proposals for ${qs.length} questions with ${a.models.grading}?`,`使用 ${a.models.grading} 为 ${qs.length} 道题生成建议？`)))return;
      const tasks=await Promise.all(qs.map(async q=>[q,await act("suggest",{question:q})]));
      const warningsAll=[];
      for(const [q,task] of tasks){
        try {
          const result=await awaitJob(task.job_id);
          if(!editor.isConnected)return;
          if(JSON.stringify(handle.read().find(x=>x.id===q.id))===JSON.stringify(q))handle.replaceCriteria(q.id,result.criteria);
          warningsAll.push(...(result.warnings||[]));
        }catch(err){warningsAll.push(q.label+" · "+err.message);}
      }
      warnings(warningsAll);
    });
    if(!local)actions.append(all);
    toolbar.append(title,actions);
    const saveButtons=el("div","pg-actions");
    saveButtons.append(button(tr("Save draft","保存草稿"),()=>save(false)),
      button(tr("Confirm rubric","确认评分表")+" →",()=>save(true),"btn primary"));
    bottom.append(reason,saveButtons);
    root.append(toolbar,notice,editor,bottom);
    replace(v.questions,v.warnings,true);
  }
  window.paperQuestions={mount,replace:(...args)=>replace(...args),suggested:(...args)=>suggested(...args)};
})();
