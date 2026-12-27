(() => {
  "use strict";
  async function mount(root,ctx) {
    const {tr,el,button,confirm,act,a,archives,sheets,publication:pub}=ctx;
    const box=el("section","pg-results");
    root.replaceChildren(box);
    const data=await ctx.get("results");
    if(!box.isConnected)return;
    const latest=archives[0];
    const published=archives.find(archive=>archive.id===pub.archive_id);
    const current=latest?.epoch===a.epoch;
    const blockers={unconfirmed_policy:tr("Confirm the rubric","确认评分规则"),unmatched:tr("Check copy identities","核对试卷归属"),
      scanning:tr("Finish scanning","等待扫描完成"),unrecorded:tr("Mark attendance","确认出缺考"),unassigned:tr("Assign loose work","归属散落作答"),
      recognition:tr("Check handwriting","核对转写"),unconfirmed:tr("Confirm marks","确认题目得分"),no_grades:tr("No final scores","暂无完整成绩")};
    const top=el("div","pg-row pg-subhead");
    const info=el("div");
    info.append(el("h2","",tr("Results","成绩确认")),el("p","pg-muted pg-small",tr(
      `${data.count} of ${data.rows.length} graded · Mean ${data.mean??"—"} / ${a.total}`,
      `${data.count} / ${data.rows.length} 人有完整成绩 · 均分 ${data.mean??"—"} / ${a.total}`)));
    const controls=el("div","pg-results-controls");
    const summary=el("div","pg-actions pg-results-tasks");
    const copies=new Map(sheets.map(sheet=>[sheet.id,sheet]));
    const rowsWithCopies=data.rows.filter(row=>row.sheet_id&&row.status!=="absent");
    const attendanceButtons=new Map();
    const missingAttendance=data.rows.find(row=>!row.sheet_id&&row.status==="unrecorded");
    const firstUnmatched=sheets.find(sheet=>!sheet.confirmed);
    const looseCopy=rowsWithCopies.find(row=>copies.get(row.sheet_id)?.unassigned);
    function findAnswer(matches) {
      for(const row of rowsWithCopies){
        const sheet=copies.get(row.sheet_id);
        if(!sheet)continue;
        const question=data.questions.find(q=>matches(sheet.answers[q.id],row,q));
        if(question)return {row,question};
      }
    }
    const handwriting=findAnswer(answer=>answer?.status==="review");
    const missingHandwriting=findAnswer(answer=>!answer);
    const unconfirmed=findAnswer((answer,row,q)=>answer&&answer.status!=="review"&&!row.questions.some(mark=>mark.id===q.id));
    function focus(target) {
      if(target?.closest("tr")?.hidden)resetFilter();
      target?.focus({preventScroll:true});
      target?.scrollIntoView({block:"nearest"});
    }
    async function openCopy(sheetId) {
      await ctx.go("scans",{scanId:sheetId});
      focus(root.querySelector('.pgs-copy-button[aria-current="true"]'));
    }
    function openWork(target) {
      return ctx.openAnswer(target.row.sheet_id,target.question.id);
    }
    function exportLink(type,archive=a.archive_id){
      const link=el("a","btn",type==="xlsx"?"Excel":type==="zip"?tr("All CSVs","全部 CSV"):"CSV");
      link.href=ctx.base+"/export/"+type+"?archive="+encodeURIComponent(archive);
      return link;
    }
    async function commit(action, message){
      if(!await confirm(message))return;
      await act(action,{confirmed:true,archive_id:a.archive_id,published_id:pub.archive_id,comparison_id:data.comparison_id});
      await ctx.refresh();
    }
    const finalize=button(current?tr("Confirmed","已确认"):tr("Confirm class results","确认全班成绩"),()=>commit("finalize",
      tr("Archive these results in your gradebook? Earlier snapshots and any published totals stay unchanged.",
      "将本次成绩归档到教师成绩册？历史版本和已发布总分保持原样。")),"btn primary");
    finalize.disabled=current||Object.keys(data.blockers).length>0||!!data.comparisons.length;
    controls.append(finalize);
    summary.id="pg-result-tasks";
    const tasks={
      unconfirmed_policy:()=>ctx.go("questions"),
      unmatched:firstUnmatched&&(()=>openCopy(firstUnmatched.id)),
      scanning:()=>ctx.go("scans"),
      unrecorded:missingAttendance&&(()=>focus(attendanceButtons.get(missingAttendance.student_id))),
      unassigned:looseCopy&&(()=>ctx.openAnswer(looseCopy.sheet_id,"")),
      recognition:handwriting?()=>openWork(handwriting):missingHandwriting&&(()=>openCopy(missingHandwriting.row.sheet_id)),
      unconfirmed:unconfirmed&&(()=>openWork(unconfirmed)),
    };
    for(const [key,count] of Object.entries(data.blockers)){
      const label=key==="recognition"&&!handwriting&&missingHandwriting
        ?tr("Find missing transcription","查看缺转写的试卷"):blockers[key];
      const text=label+(key==="no_grades"?"":" · "+count);
      summary.append(tasks[key]?button(text,tasks[key],"pg-link"):el("span","pg-warn",text));
    }
    if(data.comparisons.length&&!current)summary.append(button(tr("Check manual grades","核对手工录分"),
      ()=>focus(box.querySelector(".pg-results-comparison summary")),"pg-link"));
    if(summary.childNodes.length){
      finalize.setAttribute("aria-describedby",summary.id);
      controls.append(summary);
    }
    top.append(info,controls);box.append(top);
    const describe=archive=>{
      const n=archives.length-archives.indexOf(archive);
      return tr(`Archive #${n} · Rubric v${archive.version}`,`第 ${n} 次归档 · 规则 v${archive.version}`)+
        " · "+new Date(archive.created*1000).toLocaleString();
    };
    if(archives.length){
      const bar=el("div","pg-official pg-results-archive");
      const gradebook=el("div","pg-results-version");
      gradebook.append(el("strong","",tr("Teacher gradebook","教师成绩册")),
        el("p","pg-muted pg-small",describe(latest)));
      if(!current)gradebook.append(el("p","pg-warn pg-small",tr("Current marks await confirmation.","本次成绩待确认。")));
      const exports=el("div","pg-actions");
      exports.append(exportLink("xlsx"),exportLink("csv"),exportLink("zip"));
      gradebook.append(exports);
      const visibility=el("div","pg-results-version");
      visibility.append(el("strong","",tr("Student visibility","学生可见范围")));
      if(pub.count){
        if(published)visibility.append(el("p","pg-muted pg-small",describe(published)));
        visibility.append(el("p","pg-muted pg-small",tr(
          `${pub.count} students can see their own total.`,`已向 ${pub.count} 名学生发布本人总分。`)));
        if(!current||pub.archive_id!==latest.id)visibility.append(el("p","pg-warn pg-small",tr(
          "Students still see the previous totals.","学生当前看到的是上次发布的总分。")));
        if(current&&pub.archive_id!==latest.id&&data.release_changes){
          const n=data.release_changes.length;
          if(n){
            const diff=el("details","pg-release-diff pg-small");
            diff.append(el("summary","",tr(`Compare changes for ${n} ${n===1?"student":"students"}`,`对照 ${n} 人的总分变化`)));
            const list=el("div");
            const hidden=tr("Not visible","未发布");
            for(const row of data.release_changes)list.append(el("p","",`${row.number}　${row.previous??hidden} → ${row.proposed??hidden}`));
            diff.append(list);visibility.append(diff);
          }else visibility.append(el("p","pg-muted pg-small",tr("All totals are unchanged.","本次归档的总分均无变化。")));
        }
      }else{
        visibility.append(el("p","pg-muted pg-small",tr("Private to the teacher","总分仅教师可见")));
      }
      const release=el("div","pg-actions");
      if(current && pub.archive_id!==a.archive_id)release.append(button(pub.count?tr("Republish totals","重新发布总分"):tr("Publish totals","发布总分"),
        ()=>commit("publish",(pub.count&&data.release_changes?tr(
          `Students with changed totals or visibility · ${data.release_changes.length}\n`,
          `本次有 ${data.release_changes.length} 人的总分或可见范围发生变化。\n`):"")+
          tr("Each student will see only the assessment name, their own total and the maximum. Publish now?",
          "每位学生只能看到考试名称、本人的总分和满分。确认发布？"))));
      if(pub.count)release.append(button(tr("Withdraw","撤回发布"),()=>commit("withdraw",
        tr("Withdraw all visible totals for this assessment?","撤回本场考试已发布的所有总分？")),"btn danger"));
      if(release.childNodes.length)visibility.append(release);
      bar.append(gradebook,visibility);box.append(bar);
      if(archives.length>1){
        const hist=el("details","pg-fold");hist.append(el("summary","",tr("Previous archives","历史成绩")));
        for(const ar of archives.slice(1)){
          const row=el("div","pg-row");
          row.append(el("span","",describe(ar)),exportLink("xlsx",ar.id));
          hist.append(row);
        }
        box.append(hist);
      }
    }
    if(data.comparisons.length){
      const d=el("details","pg-fold pg-results-comparison");d.open=!current;
      d.append(el("summary","",tr("Overlapping manual grade records","发现同场手工录分")));
      for(const c of data.comparisons){
        d.append(el("p","",c.title+" · "+c.day));
        for(const row of c.rows)d.append(el("div",row.changed?"pg-warn":"",""+row.number+"　"+row.previous+" → "+(row.proposed??"—")));
      }
      const label=el("label","pg-inline"),yes=el("input");yes.type="checkbox";yes.checked=current;
      label.append(yes,document.createTextNode(tr(" Keep the manual record and archive a separate paper result."," 已核对差异，保留手工录分并独立归档纸卷。")));
      yes.onchange=()=>finalize.disabled=!yes.checked||current||!!Object.keys(data.blockers).length;
      d.append(label);box.append(d);
    }
    const table=el("table","pg-table");
    const thead=el("thead"),head=el("tr");
    for(const title of [tr("Student","学号"),tr("Total","总分"),tr("Class","班级"),tr("Status","状态"),
      ...data.questions.map(q=>q.label)]){
      const field=el("th","",title);field.scope="col";head.append(field);
    }
    thead.append(head);table.append(thead);
    const tbody=el("tbody");
    const labels={graded:tr("Confirmed","已确认"),absent:tr("Absent","缺考"),unrecorded:tr("Incomplete","未完成")};
    const students=new Map(ctx.roster.map(student=>[student.student_id,student.name]));
    const filters=[];
    for(const r of data.rows){
      const row=el("tr");
      const student=el("th","",r.number);
      student.scope="row";student.title=students.get(r.student_id)||"";
      filters.push({row,status:r.status,key:[r.number,student.title,r.class_code].join(" ").toLowerCase()});
      const status=el("td");
      row.append(student,el("td","pg-total",r.score==null?"—":`${r.score} / ${a.total}`),el("td","",r.class_code),status);
      const marks=new Map(r.questions.map(mark=>[mark.id,mark]));
      for(const q of data.questions){
        const cell=el("td"),mark=marks.get(q.id);
        const text=mark?.blank?tr("Blank · 0","空白 · 0"):String(mark?.score??"—");
        if(r.sheet_id){
          const open=button(text,()=>ctx.openAnswer(r.sheet_id,q.id),"pg-link");
          open.setAttribute("aria-label",`${r.number} · ${q.label} · ${text}`);
          cell.append(open);
        }
        else cell.textContent=text;
        row.append(cell);
      }
      status.append(el("span","pg-small",labels[r.status]));
      if(!r.sheet_id){
        const absent=r.status!=="absent";
        const attendance=button(absent?tr("Mark absent","标为缺考"):tr("Undo","撤销"),async()=>{
          if(absent&&!await confirm(r.number+" · "+tr("Mark this student absent?","确认这名学生缺考？")))return;
          await act("attendance",{student_ids:[r.student_id],absent});await ctx.refresh();
        },"pg-link pg-small");
        attendance.setAttribute("aria-label",`${attendance.textContent} · ${r.number}`);
        attendanceButtons.set(r.student_id,attendance);
        status.append(attendance);
      }
      tbody.append(row);
    }
    const wrap=el("div","pg-table-wrap pg-results-table");
    table.append(tbody);wrap.append(table);
    let resetFilter=()=>{};
    if(data.rows.length>20){
      const bar=el("div","pg-actions pg-results-filter");
      const find=el("input","pg-field"),state=el("select","pg-field");
      find.type="search";find.autocomplete="off";
      find.placeholder=tr("ID, name or class","学号、姓名或班级");
      find.setAttribute("aria-label",find.placeholder);
      state.setAttribute("aria-label",tr("Filter by status","按状态筛选"));
      state.append(new Option(tr("All statuses","所有状态"),""));
      for(const name of ["unrecorded","graded","absent"])state.append(new Option(labels[name],name));
      const count=el("span","pg-small pg-muted");count.setAttribute("role","status");
      const reset=button(tr("Clear","清空"),()=>resetFilter(),"pg-link");
      const scope=el("span","pg-small pg-muted",tr("Filters only affect this table.","仅筛选下表，确认和导出仍按全班处理。"));
      find.value=ctx.controls.resultSearch||"";
      state.value=ctx.controls.resultStatus||"";
      function filterTable(){
        const query=find.value.trim().toLowerCase(),status=state.value;
        Object.assign(ctx.controls,{resultSearch:find.value,resultStatus:status});
        let visible=0;
        for(const item of filters){
          item.row.hidden=Boolean(status&&status!==item.status)||!item.key.includes(query);
          if(!item.row.hidden)visible++;
        }
        count.textContent=visible?tr(`${visible} of ${filters.length} students`,`${visible} / ${filters.length} 人`)
          :tr("No matching students","没有匹配的学生");
        scope.hidden=reset.hidden=!(query||status);
        wrap.scrollTop=0;
      }
      resetFilter=()=>{find.value=state.value="";filterTable();};
      find.addEventListener("input",filterTable);
      state.addEventListener("change",filterTable);
      bar.append(find,state,count,reset,scope);box.append(bar);filterTable();
    }
    box.append(wrap);
  }
  window.paperResults={mount};
})();
