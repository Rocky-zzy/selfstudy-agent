(() => {
  "use strict";
  const app = document.querySelector("#pg-app");
  const base = window.mathUrl("/api/teacher/paper-grading/" + encodeURIComponent(app.dataset.id));
  const tr = (en, zh) => document.documentElement.lang === "en" ? en : zh;
  const el = (tag, css, text) => {
    const n = document.createElement(tag);
    if (css) n.className = css;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const $ = (s, root=document) => root.querySelector(s);
  const controls = { tab:"", sid:"", qid:"", mode:"formal", bid:"", filter:"all", order:"question" };
  const notice = $("#pg-notice"), panel = $("#pg-panel"), live = $("#pg-live");
  let snapshot, pendingEdits = false, loading = 0, lastTab = "", lastCount = 0, timer, pollBusy = false;
  const dirty = v => { pendingEdits = !!v; };
  function notify(text, error=false) {
    clearTimeout(timer);
    notice.textContent = text;
    notice.hidden = !text;
    notice.className = error ? "pg-error" : "pg-success";
    if (text && !error) timer = setTimeout(() => { notice.hidden = true; }, 5500);
  }
  function fail(error) {
    const msg = error?.message || String(error);
    const dlg = [...document.querySelectorAll("dialog[open]")].at(-1);
    if (dlg) {
      let n = $("[data-pg-error]",dlg);
      if (!n) { n=el("div","pg-error"); n.dataset.pgError=""; n.setAttribute("role","alert"); dlg.prepend(n); }
      n.textContent=msg;
      n.scrollIntoView({block:"nearest"});
    } else {
      notify(msg,true);
      notice.scrollIntoView({block:"nearest"});
    }
  }
  function button(text, fn, css="btn") {
    const b = el("button",css,text);
    b.type="button";
    b.onclick=async () => {
      if (b.disabled) return;
      b.disabled=true;
      try { await fn(b); } catch(e) { fail(e); } finally { b.disabled=false; }
    };
    return b;
  }
  function dialog(title, css="", beforeClose) {
    const trigger=document.activeElement;
    const d=el("dialog","pg-dialog "+css);
    d.setAttribute("aria-label",title);
    d.dataset.paperPrivate="";
    const head=el("header","pg-row pg-dialog-header");
    const close=async () => { if (!beforeClose || await beforeClose()) d.close(); };
    const x=button("×",close,"pg-close");
    x.setAttribute("aria-label",tr("Close","关闭"));
    head.append(el("h2","",title),x);
    const body=el("div","pg-dialog-body");
    d.append(head,body); document.body.append(d);
    d.addEventListener("cancel",e=>{e.preventDefault();close();});
    d.onclose=()=>{d.remove(); if(trigger?.isConnected) trigger.focus({preventScroll:true});};
    d.showModal();
    return {d,body,close};
  }
  function confirm(text,preview=null) {
    return new Promise(resolve=>{
      const {d,body}=dialog(tr("Confirm change","确认操作"),"pg-confirm");
      const bar=el("div","pg-actions");
      const cancel=button(tr("Cancel","取消"),()=>d.close());
      const ok=button(tr("Confirm","确认"),()=>d.close("yes"),"btn primary");
      bar.append(cancel,ok);
      if(preview instanceof HTMLElement)body.append(preview);
      body.append(el("p","pg-pre",text),bar);
      d.addEventListener("close",()=>resolve(d.returnValue==="yes"));
      cancel.focus();
    });
  }
  async function leave() {
    if (!pendingEdits || await confirm(tr("Discard unsaved changes?","放弃未保存的修改？"))) {
      dirty(false); return true;
    }
    return false;
  }
  async function request(path, body, signal) {
    const options={method:body===undefined?"GET":"POST",cache:"no-store",signal};
    if (body instanceof FormData) { options.body=body; options.headers={"X-Paper-Request":"1"}; }
    else if (body!==undefined) { options.body=JSON.stringify(body); options.headers={"Content-Type":"application/json"}; }
    const r=await fetch(base+path,options);
    if (r.status===401) { throw new Error(tr("Your session expired. Sign in again.","登录已过期，请重新登录。")); }
    const result=await r.json().catch(()=>({error:tr("Request failed","请求失败")+" ("+r.status+")"}));
    if (!r.ok) throw new Error(result.error || String(r.status));
    return result;
  }
  const get=key=>request("/"+key);
  const pageUrl=(fid,page)=>base+"/files/"+encodeURIComponent(fid)+"/"+page;
  const act=(action,data={})=>request("/actions/"+action,{version:snapshot.a.version,epoch:snapshot.a.epoch,...data});
  async function awaitJob(id) {
    let result;
    do {
      await new Promise(ok=>setTimeout(ok,1000));
      result=await get("jobs/"+id);
      if (["failed","stale"].includes(result.state)) throw new Error(result.error || tr("Task failed.","任务失败。"));
      if (snapshot.a.paused) throw new Error(tr("Tasks are paused. Resume from Tasks.","任务已暂停，请在任务面板恢复。"));
    } while (result.state!=="done");
    return result.result;
  }
  const form=async (key,fd)=>{
    fd.set("version",snapshot.a.version);
    const val=await request("/"+key,fd);
    return val.job_id?awaitJob(val.job_id):val;
  };
  async function upload(file,expected,manual,pilot=false) {
    const fd=new FormData();
    fd.set("file",file); fd.set("expected",expected||0); fd.set("manual",manual?"1":"0");
    fd.set("pilot",pilot?"1":"0");
    const res=await form("scans",fd);
    notify(res.reused?tr("Previously uploaded. Existing pages reused.","已上传过，沿用现有页面。"):
      (manual?tr("Local processing only. Check the proposed groups before entering answers.","仅在本地分卷，请核对页面归属后录入作答。"):tr("Recognition queued. You may close the page.","已加入识别队列，可以关闭页面。")));
  }
  async function saveVersion(payload) {
    let out=await act("version",payload);
    if (!out.saved && out.acknowledge) {
      if (!await confirm(out.warnings.join("\n")+"\n\n"+tr("Apply with question-specific rules taking precedence?",
          "确认按单题要求优先的顺序应用？"))) return false;
      out=await act("version",{...payload,acknowledge:out.acknowledge});
    }
    if (!out.saved) return false;
    const recheck=out.impact?.length&&snapshot.batches.length&&payload.confirmed;
    notify(tr("Saved policy v","已保存规则 v")+out.version+(recheck?
      tr(` · ${out.impact.length} questions affected. `,` · 影响 ${out.impact.length} 题。`):""));
    if(recheck){
      clearTimeout(timer);
      notice.append(button(tr("View regrading scope →","查看重批范围 →"),async()=>{
        if(!await leave())return;
        notify("");await go("trial");
      },"pg-link"));
    }
    dirty(false); await refresh();
    return true;
  }
  async function openPolicy() {
    const discard=pendingEdits;
    if (!snapshot || !await leave()) return;
    if(discard)await refresh();
    const {v,a,versions,provider,defaults,options}=snapshot;
    window.paperPolicy.open({policy:v.policy,versions,models:a.models,provider,defaults,options,
      questionCount:v.questions.length,copyCount:snapshot.sheets.length,
      confirm,fail,dirty,disabled:!v.questions.length,
      onSave:(policy,reason)=>saveVersion({questions:v.questions,policy,reason,confirmed:!!v.confirmed}),
      onRestore:async (version,reason)=>{
        const old=versions.find(x=>x.version===version);
        return saveVersion({restore:version,reason,confirmed:!!old?.confirmed});
      },
      onModels:async (models)=>{
        await act("models",{models,provider});
        dirty(false); await refresh(); return true;
      }});
  }
  function updateProgress(p) {
    $("#pg-jobs span").textContent=p.failures.length?"· "+p.failures.length+" !":p.active?"· "+p.active:"";
    $("#pg-jobs").classList.toggle("pg-warn",!!p.failures.length);
    const done=p.counts.reduce((s,c)=>s+(c.state==="done"?c.n:0),0);
    const status=snapshot.a.paused?tr("Paused","已暂停"):p.active?
      tr("Working","处理中")+" · "+done+" / "+(done+p.active+p.failures.length):
      p.failures.length?p.failures.length+tr(" failed"," 项失败"):"";
    if(!status){live.replaceChildren();return;}
    if(!live.firstElementChild)live.append(button("",jobsDialog,"pg-link"));
    live.firstElementChild.textContent=status+" · "+tr("View tasks","查看任务");
    live.firstElementChild.classList.toggle("pg-warn",!!p.failures.length);
  }
  function jobsDialog() {
    const {body,d}=dialog(tr("Processing tasks","处理任务"),"pg-wide");
    async function paint() {
      const p=await get("progress");
      if (!d.open) return;
      const top=el("div","pg-row");
      top.append(el("strong","",p.active+tr(" active or queued"," 项处理中或等待中")),
        button(p.paused?tr("Resume","恢复领取"):tr("Pause new tasks","暂停领取"),async()=>{
          await act("pause",{paused:!p.paused}); snapshot.a.paused=!p.paused; await paint();
        }));
      body.replaceChildren(top);
      const byKind = {page:tr("Recognition","扫描识别"),layout:tr("Local grouping","本地分卷"),grade:tr("Grading","批改"),material:tr("Import","导入"),
        crop:tr("Reread","区域复读"),suggest:tr("Rubric","评分表"),supplement:tr("Alternative","补充解法")};
      const states={done:tr("Completed","完成"),failed:tr("Failed","失败"),pending:tr("Queued","排队"),
        running:tr("Running","运行中"),stale:tr("Superseded","已过期")};
      const tags=el("div","pg-actions");
      for (const r of p.counts) tags.append(el("span","pg-status",`${byKind[r.kind]} · ${states[r.state]} ${r.n}`));
      body.append(tags);
      for(const r of p.failures){
        const line=el("div","pg-row pg-task");
        line.append(el("span","",`${byKind[r.kind]} ${r.qid||r.page||""} · ${r.error}`),
          button(tr("Retry","重试"),async()=>{await act("retry",{job_id:r.id});await paint();}));
        body.append(line);
      }
      if(p.metrics.length){
        body.append(el("h3","",tr("Model usage","模型用量")));
        for(const m of p.metrics) body.append(el("p","pg-small",
          `${m.role} · ${m.model} · ${m.requests} ${tr("calls","次")} · ${m.input+m.output} tokens · ${m.seconds}s · ${m.failed} ${tr("failed","失败")} · ${m.cost===null?tr("Cost not reported","未返回费用"):m.cost}`));
      }
      const jobs=(await request("")).extras.filter(x=>x.state==="done");
      if(!d.open)return;
      if(jobs.length) {
        const old=el("details","pg-fold");
        old.append(el("summary","",tr("Completed drafts & rereads","已完成的建议与复读")));
        for(const j of jobs){
          const row=el("p","pg-row");
          row.append(el("span","",`${byKind[j.kind]} ${j.qid||""} · v${j.version} · ${new Date(j.created*1000).toLocaleString()}`),
            button(tr("View","查看"),async()=>{
              const val=(await get("jobs/"+j.id)).result;
              const view=dialog(tr("Task result","任务结果"),"pg-wide");
              view.body.append(el("pre","pg-pre",JSON.stringify(val,null,2)));
              if(["material","suggest"].includes(j.kind) && j.version===snapshot.a.version) {
                view.body.append(button(tr("Load into editor","载入编辑器"),async()=>{
                  if(!await leave())return;
                  d.close();view.d.close();await go("questions");
                  if(j.kind==="suggest")window.paperQuestions.suggested(j.qid,val.criteria);
                  else window.paperQuestions.replace(val.questions,val.warnings);
                },"btn primary"));
              }
            },"pg-link"));
          old.append(row);
        }
        body.append(old);
      }
      body.append(button(tr("Refresh tasks","刷新任务"),paint,"pg-link"));
    }
    paint().catch(fail);
    d.addEventListener("close",()=>{if(!pendingEdits)refresh();});
  }
  function query() {
    const params=new URLSearchParams({mode:controls.mode});
    if (controls.bid) params.set("batch",controls.bid);
    return params.toString();
  }
  function setLocation() {
    let hash=controls.tab;
    if(hash==="review"){
      const p=new URLSearchParams(query());
      if(controls.sid)p.set("sheet",controls.sid);
      if(controls.qid!==null)p.set("qid",controls.qid);
      p.set("order",controls.order);p.set("filter",controls.filter);
      hash+="?"+p.toString();
    }
    history.replaceState({},"","#"+hash);
    lastTab=hash;
  }
  function fromLocation() {
    const [tab,param]=location.hash.slice(1).split("?");
    controls.tab=["questions","scans","trial","review","results"].includes(tab)?tab:"";
    if(tab==="review"){
      const p=new URLSearchParams(param);
      Object.assign(controls,{sid:p.get("sheet")||"",qid:p.has("qid")?p.get("qid"):null,
        mode:p.get("mode")==="trial"?"trial":"formal",bid:p.get("batch")||"",
        order:p.get("order")==="student"?"student":"question",filter:p.get("filter")||"all"});
    } else {controls.mode="formal";controls.bid="";}
  }
  async function go(tab,patch={}) {
    if (!await leave()) return;
    if(tab==="review"&&controls.tab==="trial"&&controls.filter==="recognition"&&!("filter" in patch))
      Object.assign(controls,{filter:"all",sid:"",qid:null});
    if(tab!=="review")Object.assign(controls,{bid:"",mode:"formal",search:"",continueEdit:null});
    Object.assign(controls,{tab},patch);
    setLocation();await refresh();
  }
  async function openAnswer(sid,qid,runId) {
    if(runId) return window.paperReview.history(context(),runId);
    return go("review",{sid,qid,filter:"all",bid:"",mode:"formal"});
  }
  function context() {
    return {...snapshot,controls,tr,el,button,dialog,confirm,leave,dirty,fail,notify,act,get,request,awaitJob,
      pageUrl,base,query,form,upload,go,openAnswer,openPolicy,refresh,setLocation,saveVersion,
      questions:snapshot.v.questions,reviewBatch:(bid,mode)=>go("review",{bid,mode,sid:"",qid:null,filter:"all"})};
  }
  async function refresh(background=false, sameBoard=false) {
    const token=++loading;
    try {
      const state=sameBoard?snapshot:await request(controls.tab==="review"?"?"+query():"");
      if (token!==loading || (background===true &&
        (pendingEdits || $("dialog[open]") || panel.contains(document.activeElement))))return;
      snapshot=state;
      const {a,v,sheets,files,progress,batches}=state;
      lastCount=progress.active;
      if(!controls.tab)controls.tab=state.archives[0]?.epoch===a.epoch?"results":
        !v.confirmed?"questions":!files.length || !sheets.length || files.some(f=>f.state!=="ready") || sheets.some(s=>!s.confirmed)?"scans":
        batches.some(b=>b.mode==="formal")?"review":"trial";
      setLocation();
      document.querySelectorAll("[data-pg-tab]").forEach(a=>{
        if(a.dataset.pgTab===controls.tab)a.setAttribute("aria-current","page");
        else a.removeAttribute("aria-current");
      });
      $("#pg-policy span").textContent=v.version?"v"+v.version:"";
      updateProgress(progress);
      const ctx=context();
      ctx.current=()=>token===loading;
      ctx.sameBoard=sameBoard;
      ctx.moveWithinReview=()=>refresh(false,true);
      if(controls.tab!=="review")panel.replaceChildren();
      switch(controls.tab) {
        case "questions": await window.paperQuestions.mount(panel,ctx);break;
        case "scans": window.paperScans.mount(panel,ctx);break;
        case "trial": window.paperTrial.mount(panel,ctx);break;
        case "review": await window.paperReview.mount(panel,ctx);break;
        case "results": await window.paperResults.mount(panel,ctx);break;
      }
    }catch(e){
      if(token!==loading)return;
      if(sameBoard)return refresh();
      fail(e);
    }
  }
  async function poll() {
    if (!snapshot || pollBusy || document.hidden) return;
    pollBusy=true;
    try {
      const p=await get("progress");
      const changed = p.active!==lastCount || p.epoch!==snapshot.a.epoch || p.version!==snapshot.a.version;
      snapshot.a.paused=p.paused;updateProgress(p);
      if(changed && !pendingEdits && !$("dialog[open]") && (p.active===0 || !lastCount) &&
         !panel.contains(document.activeElement)) await refresh(true);
      else if(changed && !p.active && !p.failures.length){
        live.replaceChildren(button(tr("Results ready · Refresh","结果已就绪 · 刷新"),async()=>{if(await leave())await refresh();},"pg-link"));
      }
    } catch(e){if(!notice.textContent)fail(e);}
    finally {pollBusy=false;}
  }
  $("#pg-jobs").onclick=jobsDialog;
  $("#pg-policy").onclick=()=>openPolicy().catch(fail);
  document.querySelectorAll("[data-pg-tab]").forEach(a=>a.onclick=e=>{e.preventDefault();go(a.dataset.pgTab);});
  window.addEventListener("hashchange",async()=>{
    if(!await leave()){history.replaceState({},"","#"+lastTab);return;}
    fromLocation();await refresh();
  });
  window.addEventListener("beforeunload",e=>{if(pendingEdits){e.preventDefault();e.returnValue="";}});
  document.querySelector("[data-teacher-language]")?.addEventListener("click",e=>{
    if(!pendingEdits)return;
    e.stopImmediatePropagation();e.preventDefault();
    leave().then(ok=>{if(ok)document.querySelector("[data-teacher-language]").click();});
  },true);
  document.addEventListener("teacher-language:save-library",e=>{e.detail.fields=[];});
  const showTasks=location.hash==="#tasks";
  fromLocation();refresh().then(()=>{if(showTasks&&snapshot)jobsDialog();});
  setInterval(poll,3500);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)poll();});
})();
