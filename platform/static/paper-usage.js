(() => {
  "use strict";
  const $=id=>document.getElementById("pgu-"+id);
  const en=document.documentElement.lang==="en";
  const tr=(a,b)=>en?a:b;
  const fmt=(v,places=0)=>v.toLocaleString(en?"en-US":"zh-CN",{maximumFractionDigits:places});
  const money=v=>"¥"+v.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
  const text=(id,value)=>{$(id).textContent=value;};
  const kinds={recognition:tr("Reading","识别"),grading:tr("Grading","判分"),verification:tr("Independent check","独立核验")};
  const names=Object.values(kinds),quiz=tr("Quizzes","周测"),final=tr("Finals","期末"),total=tr("Total","合计");
  const fields=$("fields");
  const data=$("data");
  const calibration=[
    // Measured totals. Divide by pages or answers, never by the number of requests.
    [tr("First reading","普通页初读"),10,14970,4809],
    [tr("Dense reading & reread","密集页识别含复读"),5,12949,6972],
    [tr("Quiz grading","周测判分"),6,5186,2128],
    [tr("Long-answer grading","长答判分"),3,7393,2025],
    [tr("Quiz verification","周测核验分摊"),6,1762,852],
    [tr("Long-answer verification","长答核验分摊"),3,3777,1281],
    [tr("Quiz rereads and ink checks","周测局部复读与逐行核对"),10,8770,2723]
  ];
  function appendRow(body,cells,css=""){
    const row=document.createElement("tr");
    row.className=css;
    cells.forEach((value,i)=>{
      const cell=document.createElement(i?"td":"th");
      if(!i)cell.scope="row";
      if(value instanceof Node)cell.append(value);
      else cell.textContent=value;
      row.append(cell);
    });
    body.append(row);
  }
  function csv(filename,rows){
    const escape=value=>{
      let s=String(value);
      if(typeof value==="string"&&/^\s*[=+\-@＝＋－＠]/u.test(s))s="'"+s;
      return '"'+s.replaceAll('"','""')+'"';
    };
    const contents=rows.map(r=>r.map(escape).join(",")).join("\r\n");
    const link=document.createElement("a");
    link.download=filename;
    link.href=URL.createObjectURL(new Blob(["\ufeff",contents],{type:"text/csv;charset=utf-8"}));
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
  function pair(input=0,output=0){
    return {input,output,tokens:input+output};
  }
  const sum=parts=>parts.reduce((a,b)=>pair(a.input+b.input,a.output+b.output),pair());
  const times=(a,n)=>pair(a.input*n,a.output*n);
  function unit(i,count){
    const [,n,input,output]=calibration[i];
    return pair(input*count/n,output*count/n);
  }
  function paper(label,copies,regular,dense,short,long,checkPages=0){
    const stages=[0,2,4].map((i,k)=>sum([unit(i,k?short:regular),unit(i+1,k?long:dense)]));
    if(checkPages)stages[0]=sum([stages[0],unit(6,checkPages)]);
    const each=sum(stages);
    return {label,copies,each,base:times(each,copies),stages:stages.map(s=>times(s,copies))};
  }
  function plan(x){
    const q=paper(quiz,x.students*x.quizzes,x.quizPages,0,x.quizItems,0,x.quizPages);
    const f=paper(final,x.students*x.finals,x.examPages-x.dense-(x.localTF?1:0),x.dense,x.short-x.localTF,x.long);
    const stages=q.stages.map((s,i)=>sum([s,f.stages[i]]));
    const base=sum(stages),allow=times(base,x.factor);
    const off=(allow.input+4*allow.output)/1e6;
    return {q,f,base,allow,stages,off,peak:2*off};
  }
  function showPlan(){
    const x=Object.fromEntries(Array.from(new FormData(fields),([k,v])=>[k,Number(v)]));
    const invalid=Array.from(fields.querySelectorAll("input")).find(f=>!f.validity.valid);
    const problem=invalid?invalid.parentElement.textContent.trim()+" · "+invalid.validationMessage:
      !x.quizzes&&!x.finals?tr("Set at least one quiz or final.","至少安排一次周测或期末。"):
      x.dense>x.examPages?tr("Dense pages must fit within the final.","密集计算页不能超过期末总页数。"):
      x.finals&&x.localTF&&(x.localTF<4||x.localTF>x.short||x.examPages<=x.dense)?
        tr("Set aside one regular page and 4–20 of the short items for the local table.","本地判断表需占一张普通页，题数为 4 至 20，且不超过判断与短答题数。"):
      x.finals&&!x.short&&!x.long?tr("Add at least one item to the final.","期末至少需要一道题。"):"";
    text("error",problem);
    $("error").hidden=!problem;
    $("estimate").hidden=!!problem;
    text("design","");
    if(problem)return;
    const {q,f,base,allow,stages,off,peak}=plan(x);
    text("design",tr(`Quiz ${x.quizPages} pp · Final ${x.examPages} pp`,`周测 ${x.quizPages} 页 · 期末 ${x.examPages} 页`));
    if(x.localTF&&x.finals)$("design").append(tr(` · ${x.localTF} local T/F`,` · 本地判断 ${x.localTF} 题`));
    text("total",fmt(allow.tokens));
    text("off",money(off));text("peak",money(peak));
    text("equation",tr("Base ","基础用量 ")+fmt(base.tokens)+" × "+fmt(x.factor,2));
    $("totals").replaceChildren();
    for(const v of [q,f])appendRow($("totals"),[v.label,fmt(v.copies),fmt(v.each.tokens,2),fmt(v.base.tokens),fmt(v.base.tokens*x.factor)]);
    appendRow($("totals"),[total,fmt(q.copies+f.copies),"—",fmt(base.tokens),fmt(allow.tokens)],"pgu-sum");
    $("bar").replaceChildren();$("legend").replaceChildren();
    stages.forEach((s,k)=>{
      const segment=document.createElement("span"),caption=document.createElement("span");
      segment.style.width=(base.tokens?100*s.tokens/base.tokens:0)+"%";
      caption.textContent=names[k]+" "+fmt(s.tokens*x.factor);
      $("bar").append(segment);$("legend").append(caption);
    });
    text("message",tr(`Allowance includes ${fmt(allow.input)} input and ${fmt(allow.output)} output tokens. DeepSeek Flash, without cache discounts. The full final is an estimate.`,
      `预留后输入 ${fmt(allow.input)}、输出 ${fmt(allow.output)} token。按 DeepSeek Flash 未命中缓存计价。期末整卷为推算。`));
    $("export").onclick=()=>{
      const lines=[
        [tr("Assessment","考试类型"),tr("Copies","份数"),tr("Tokens per copy","每份 token"),
          ...names.map(n=>tr("Base · ","基础 · ")+n),tr("Base tokens","基础 token"),tr("Multiplier","倍数"),
          tr("Planned tokens","预留后 token"),tr("Planned input","预留后输入"),tr("Planned output","预留后输出")],
        ...[q,f,{label:total,copies:q.copies+f.copies,stages,base}].map(v=>[v.label,v.copies,v.each?+v.each.tokens.toFixed(2):"",
          ...v.stages.map(s=>Math.round(s.tokens)),Math.round(v.base.tokens),x.factor,Math.round(v.base.tokens*x.factor),
          Math.round(v.base.input*x.factor),Math.round(v.base.output*x.factor)]),
        [],[tr("Pricing","计价"),tr("Uncached input / 1M","每百万未命中输入"),tr("Output / 1M","每百万输出"),tr("CNY incl. multiplier","预留后人民币")],
        [tr("Off-peak","空闲"),1,4,+off.toFixed(4)],[tr("Peak","高峰"),2,8,+peak.toFixed(4)],
        ["DeepSeek Flash","2026-12-27","https://api-docs.deepseek.com/zh-cn/quick_start/pricing/"],[],
        [tr("Stage","环节"),tr("Planned input","预留后输入"),tr("Planned output","预留后输出"),tr("Planned tokens","预留后 token")],
        ...stages.map((s,i)=>[names[i],Math.round(s.input*x.factor),Math.round(s.output*x.factor),Math.round(s.tokens*x.factor)]),[],
        ...Array.from(fields.querySelectorAll("input"),el=>[el.parentElement.textContent.trim(),x[el.name]]),[],
        [tr("Measured stage","实测环节"),tr("Units","样本单位"),tr("Input","输入"),tr("Output","输出")],...calibration,
        [tr("Full final extrapolated from three answers to a single long question; no full exam measured.","期末整卷由单道长答题的三份作答和周测推算，未实测整卷。")]
      ];
      csv("paper-budget.csv",lines);
    };
  }
  for(const [i,[name,n,a,b]] of calibration.entries()){
    appendRow($("units"),[name,n+(i<2||i===6?tr(" pages"," 页"):tr(" answers"," 题")),fmt(a),fmt(b),fmt((a+b)/n,2)]);
  }
  function listen(form,update){
    form.addEventListener("input",update);
    // A browser may drain microtasks before applying native form defaults.
    form.addEventListener("reset",()=>setTimeout(update,0));
    form.addEventListener("submit",e=>e.preventDefault());
    update();
  }
  listen(fields,showPlan);
  if(!data)return;
  const ledger=JSON.parse(data.textContent);
  const period=$("period");
  function showActual(){
    const {start,end}=Object.fromEntries(new FormData(period));
    const invalid=(start&&end&&start>end)||!period.checkValidity();
    $("recorded").hidden=!!invalid;
    $("dates").hidden=!invalid;
    text("dates",invalid?tr("Check the date range.","请检查日期范围，起始日应早于或等于截止日。"):"");
    if(invalid)return;
    const list=ledger.filter(r=>(!start||r.day>=start)&&(!end||r.day<=end));
    const all=key=>list.reduce((v,r)=>v+r[key],0);
    const calls=all("calls"),tokens=all("input")+all("output");
    const exams=new Set(list.map(r=>r.id)).size;
    text("count",calls?tr(`${fmt(tokens)} tokens · ${exams} assessments · ${fmt(calls)} calls`,`${fmt(tokens)} token · ${exams} 场考试 · ${fmt(calls)} 次请求`):
      tr("No recorded calls in this period.","这段时间没有模型调用记录。"));
    $("save").hidden=!calls;
    $("rows").closest(".pg-table-wrap").hidden=!calls;
    $("rows").replaceChildren();
    const table=[en?["Date","Assessment","Model","Stage","Calls","Input","Cached input","Output","Total","Failed","Usage unavailable"]:
      ["考试日期","考试","模型","环节","请求数","输入","其中缓存命中","输出","合计","失败","用量缺失"]];
    for(const row of list){
      const name=document.createElement("div"),date=document.createElement("small");
      date.textContent=row.day;name.textContent=row.title;name.append(date);
      const stage=document.createElement("div"),model=document.createElement("small");
      model.textContent=row.model;stage.textContent=kinds[row.role]||row.role;stage.append(model);
      const numbers=[row.calls,row.input,row.cached,row.output,row.input+row.output];
      appendRow($("rows"),[name,stage,...numbers.map(v=>fmt(v))]);
      table.push([row.day,row.title,row.model,kinds[row.role]||row.role,...numbers,row.failed,row.unknown]);
    }
    if(calls)appendRow($("rows"),[total,"",...[calls,all("input"),all("cached"),all("output"),tokens].map(v=>fmt(v))],"pgu-sum");
    text("unreported",calls?tr(`${all("failed")} failed requests. ${all("unknown")} requests reported no tokens and contribute no usage to the total.`,
      `请求失败 ${all("failed")} 次，${all("unknown")} 次未返回用量。合计仅含已知 token。`):"");
    $("save").onclick=()=>csv("paper-usage.csv",table);
  }
  function route(){
    const actual=location.hash==="#actual";
    $("plan").hidden=actual;$("actual").hidden=!actual;
    for(const link of document.querySelectorAll("#pg-usage nav a")){
      if(link.hash===(actual?"#actual":"#plan"))link.setAttribute("aria-current","page");
      else link.removeAttribute("aria-current");
    }
  }
  listen(period,showActual);
  window.addEventListener("hashchange",route);
  route();
})();
