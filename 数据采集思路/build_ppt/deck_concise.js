const pptxgen = require("pptxgenjs");

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Agent 数据采集设计";
pres.title = "自学 Agent 数据采集思路（简版）";

const W = 13.33, H = 7.5, M = 0.6;
const F = "Microsoft YaHei";
const BG = "FFFFFF", DARK = "0F2E33";
const PRI = "0F5E68", PRI_T = "EAF3F4";
const ACC = "C2410C", ACC_D = "F2B04C", ACC_T = "FBF0DD";
const TXT = "1F2937", MUT = "64748B", LIN = "D9E2E5";
const MUT_D = "9FB8BC";

function base(dark = false) {
  const s = pres.addSlide();
  s.background = { color: dark ? DARK : BG };
  return s;
}
function kicker(s, txt, dark = false) {
  s.addText(txt, { x: M, y: 0.42, w: 10, h: 0.32, fontFace: F, fontSize: 12, bold: true,
    color: dark ? ACC_D : PRI, charSpacing: 3, margin: 0 });
}
function pageNo(s, n) {
  s.addText(String(n), { x: W - 0.95, y: 7.05, w: 0.5, h: 0.3, fontFace: F,
    fontSize: 12, color: MUT, align: "right", margin: 0 });
}
function vstack(items) {
  return items.map((it, i) => ({ text: it.t, options: { ...(it.o || {}), breakLine: i < items.length - 1 } }));
}

/* ---------- S1 封面 ---------- */
(() => {
  const s = base(true);
  kicker(s, "组会汇报 · 简版（详细版 14 页另存）", true);
  s.addText([
    { text: "把自学 Agent 设计成", options: { breakLine: true } },
    { text: "“可观测的学习环境”", options: {} }
  ], { x: M, y: 2.0, w: 11.5, h: 2.1, fontFace: F, fontSize: 40, bold: true, color: "FFFFFF", margin: 0, lineSpacing: 58 });
  s.addText("让研究数据从正常学习中自然产生", { x: M, y: 4.2, w: 10, h: 0.5, fontFace: F, fontSize: 17, color: MUT_D, margin: 0 });
  s.addShape(pres.shapes.LINE, { x: M, y: 5.0, w: 2.8, h: 0, line: { color: PRI, width: 2 } });
  s.addText("下学期 ·《人工智能中的数学》（13 周 · 约 200 人）· 6 人团队 · 2026-10",
    { x: M, y: 5.2, w: 11, h: 0.4, fontFace: F, fontSize: 13, color: MUT_D, margin: 0 });
  s.addNotes("简版汇报：7页讲完——要什么、怎么采、行不行、怎么落、请判断。细节都在V2.1文档，会后再逐条过。");
})();

/* ---------- S2 一件事 + 四种读法 ---------- */
(() => {
  const s = base(true);
  kicker(s, "01 · 我们需要什么数据", true);
  s.addText([
    { text: "Agent 侧只做一件事：", options: { color: MUT_D, breakLine: true } },
    { text: "完整记录“学生与 AI 的交互底账”，并自动判定对错。", options: { color: "FFFFFF" } }
  ], { x: M, y: 1.5, w: 12.1, h: 1.9, fontFace: F, fontSize: 28, bold: true, margin: 0, lineSpacing: 44 });
  s.addText("学姐的四个研究问题，就是这份底账的四种读法：",
    { x: M, y: 3.6, w: 11, h: 0.45, fontFace: F, fontSize: 15, color: ACC_D, margin: 0 });
  const reads = [
    ["RQ1 · 按时间读", "用法与找错能力\n13 周内变强了吗"],
    ["RQ2 · 按学生读", "不同用法模式\n谁学得更扎实"],
    ["RQ3 · 两侧对照读", "作业（允许 AI）\nvs 周测/期末"],
    ["RQ4 · 对面谈读", "交互中的表现\n是不是真懂"]
  ];
  reads.forEach((r, i) => {
    const x = M + i * 3.11;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 4.25, w: 2.9, h: 1.7, rectRadius: 0.08,
      fill: { color: "16404A" }, line: { color: "2E6570", width: 1 } });
    s.addText(r[0], { x: x + 0.22, y: 4.45, w: 2.5, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: ACC_D, margin: 0 });
    s.addText(r[1], { x: x + 0.22, y: 4.95, w: 2.5, h: 0.85, fontFace: F, fontSize: 12.5, color: "FFFFFF", margin: 0, lineSpacing: 18 });
  });
  s.addText("课程侧数据（周测 · 作业 · 对话记录 · 微问卷）照常收集——Agent 只补“看不见的那一半”。",
    { x: M, y: 6.35, w: 12.1, h: 0.45, fontFace: F, fontSize: 13.5, color: MUT_D, margin: 0 });
  pageNo(s, 2);
  s.addNotes("核心一页：一份底账、四种读法。RQ3 是结果对照——不判定作业谁做的，落差本身就是依赖度的度量。");
})();

/* ---------- S3 怎么采 ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 可以怎么采");
  s.addText([
    { text: "一个原则：", options: { bold: true, color: PRI } },
    { text: "让研究需要的数据，成为好的教学动作的自然产物。", options: { color: TXT } }
  ], { x: M, y: 1.5, w: 12.1, h: 0.7, fontFace: F, fontSize: 24, bold: true, margin: 0, lineSpacing: 34 });
  s.addText("学生看到的是好用的学习助手，研究者看到的是测量仪器。底账在三个时刻靠自然记录不完整，用三个手段补全：",
    { x: M, y: 2.3, w: 12.1, h: 0.45, fontFace: F, fontSize: 13.5, color: MUT, margin: 0 });
  const rows = [
    ["A · 补在“AI 之前”", "初始答案与草稿自动留痕；只有空手要答案时，才问一句“做到哪一步了”——不强制先答"],
    ["B · 补在“分歧处”", "学生与 AI 不一致时怎么解决（接受 / 拒绝 / 验证 / 挂起）——信息量最高的窗口"],
    ["C · 补在“验证时”", "课程“三步校验”变成可记录的操作——点击必须产出可检验的新东西，否则只是表演"]
  ];
  rows.forEach((r, i) => {
    const y = 3.0 + i * 1.06;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y, w: 3.1, h: 0.86, rectRadius: 0.07,
      fill: { color: PRI_T }, line: { color: PRI, width: 1 } });
    s.addText(r[0], { x: M + 0.15, y, w: 2.85, h: 0.86, fontFace: F, fontSize: 14.5, bold: true, color: PRI, valign: "middle", margin: 0 });
    s.addText(r[1], { x: 4.0, y, w: 8.6, h: 0.86, fontFace: F, fontSize: 13.5, color: TXT, valign: "middle", margin: 0, lineSpacing: 19 });
  });
  s.addText("负担：主动输入每次 ≤30 秒、每会话 ≤2 次；其余全部静默记录，学生零感知。",
    { x: M, y: 6.45, w: 12.1, h: 0.45, fontFace: F, fontSize: 13.5, bold: true, color: PRI, margin: 0 });
  pageNo(s, 3);
  s.addNotes("A/B/C的身份是同一份底账的三个补全手段，不是三个功能。原则一句话：数据=好教学动作的副产品。");
})();

/* ---------- S4 可行吗 ---------- */
(() => {
  const s = base();
  kicker(s, "03 · 可行吗");
  s.addText("四个角度都过得去", { x: M, y: 0.72, w: 11, h: 0.6, fontFace: F, fontSize: 26, bold: true, color: TXT, margin: 0 });
  const rows = [
    ["教育", "采集动作 = 好家教本来就会做的动作；采集同时就是三步校验的训练", "注意交互摩擦：每任务新增 ≤2 轮，超标降频"],
    ["伦理", "被动采集为主 + 治理齐备（双库分离 · 匿名 · 随时退出）", "但三件事需组会表态（见第 5 页 Q3）"],
    ["AI 技术", "数学答案可自动判对错；模型中途漂移有每周“金丝雀”重放检测", "证明/概念题走人工裁决，每周 30 分钟封顶"],
    ["人力 6 人", "三档推进、先试点后扩大；止步任何一档，已有数据仍然可用", "关键前提：学生自愿持续使用（试点第 0 项指标）"]
  ];
  rows.forEach((r, i) => {
    const y = 1.6 + i * 1.32;
    s.addText(r[0], { x: M, y, w: 2.1, h: 1.1, fontFace: F, fontSize: 18, bold: true, color: PRI, valign: "middle", margin: 0 });
    s.addText([
      { text: r[1], options: { fontSize: 14, color: TXT, breakLine: true } },
      { text: r[2], options: { fontSize: 12.5, color: i === 1 ? ACC : MUT } }
    ], { x: 2.95, y, w: 9.75, h: 1.1, fontFace: F, margin: 0, lineSpacing: 20, valign: "middle" });
    if (i < 3) s.addShape(pres.shapes.LINE, { x: M, y: y + 1.2, w: W - 2 * M, h: 0, line: { color: LIN, width: 0.75 } });
  });
  pageNo(s, 4);
  s.addNotes("四视角各一行结论+一行注意。伦理的三件事和人力前提（自愿使用）留给判断页。");
})();

/* ---------- S5 怎么落 ---------- */
(() => {
  const s = base();
  kicker(s, "04 · 怎么落");
  s.addText("三档推进，下学期启动", { x: M, y: 0.72, w: 11, h: 0.6, fontFace: F, fontSize: 26, bold: true, color: TXT, margin: 0 });
  const tiers = [
    ["L-最小", "几周 · 1-2 人", "现成模型 + 规范提示词\n对话留档 + 题库打标签", "已能回答 RQ2 大部分\n与 RQ3 课程级落差"],
    ["L-中", "一学期 · 2 开发", "两波交付：先上四件套\n（验错 · 阶梯 · 引出 · 留档）\n再热更新补全其余", "补上 RQ1 核心观测\n（分歧 · 验证 · 判断变化）"],
    ["L-全", "远期 · 视试点", "错误注入 · 理解探针库\n（粘贴比对降为可选）", "错误识别率与\n技能转化率的精细测量"]
  ];
  tiers.forEach((t, i) => {
    const x = M + i * 4.13, hl = i === 1;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.55, w: 3.85, h: 3.3, rectRadius: 0.07,
      fill: { color: hl ? PRI_T : "FFFFFF" }, line: { color: hl ? PRI : LIN, width: hl ? 2 : 1 } });
    s.addText(t[0], { x: x + 0.25, y: 1.75, w: 2.0, h: 0.5, fontFace: F, fontSize: 19, bold: true, color: hl ? PRI : TXT, margin: 0 });
    s.addText(t[1], { x: x + 0.25, y: 2.28, w: 3.35, h: 0.35, fontFace: F, fontSize: 12.5, bold: true, color: MUT, margin: 0 });
    s.addText(t[2], { x: x + 0.25, y: 2.75, w: 3.4, h: 1.15, fontFace: F, fontSize: 12, color: TXT, margin: 0, lineSpacing: 16 });
    s.addText(t[3], { x: x + 0.25, y: 3.95, w: 3.4, h: 0.8, fontFace: F, fontSize: 11.5, color: MUT, margin: 0, lineSpacing: 15 });
  });
  s.addText([
    { text: "节奏：", options: { bold: true, color: PRI } },
    { text: "本学期做准备（伦理材料 · 搭建 · 题库标签 · 开课前试运行）→ 下学期 L-最小全量 + 试点班先跑四件套 → 按“自愿使用 + 8 项仪表”验收 → 再扩大。", options: { color: TXT } }
  ], { x: M, y: 5.1, w: 12.1, h: 0.7, fontFace: F, fontSize: 13.5, margin: 0, lineSpacing: 20 });
  s.addText([
    { text: "6 人分工：", options: { bold: true, color: PRI } },
    { text: "开发 2 · 课程对接与打标签 1 · 错误库与探针 1 · 数据治理与伦理材料 1 · 分析与访谈 1。", options: { color: TXT } }
  ], { x: M, y: 5.85, w: 12.1, h: 0.5, fontFace: F, fontSize: 13.5, margin: 0, lineSpacing: 20 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.55, w: W, h: 0.62, fill: { color: ACC_T }, line: { type: "none" } });
  s.addText("周测保持纸质（无 AI 最硬的保证），只需按题目录入分数——标签在出题时顺手打。",
    { x: M, y: 6.55, w: 12.1, h: 0.62, fontFace: F, fontSize: 13, color: TXT, valign: "middle", margin: 0 });
  pageNo(s, 5);
  s.addNotes("三档、节奏、分工、纸质周测的处理，一页说完。四件套先行是最小可用路径。");
})();

/* ---------- S6 请判断 ---------- */
(() => {
  const s = base(true);
  kicker(s, "05 · 请组会判断", true);
  s.addText("四个问题", { x: M, y: 0.72, w: 11, h: 0.65, fontFace: F, fontSize: 28, bold: true, color: "FFFFFF", margin: 0 });
  const qs = [
    ["Q1", "一份底账、四种读法——数据需求认不认？有漏的吗？哪个最优先？（最想听学姐的意见）"],
    ["Q2", "采集思路可行吗——底账 + 三个补全手段（AI 前 · 分歧处 · 验证时）？"],
    ["Q3", "伦理三件事：让 AI 故意出错，做不做？静默记录范围划在哪？知情同意书扩写？"],
    ["Q4", "起步：本学期做准备，下学期 L-最小 + 试点班四件套——行不行？"]
  ];
  qs.forEach((q, i) => {
    const y = 1.65 + i * 1.18;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y, w: 12.13, h: 0.98, rectRadius: 0.08,
      fill: { color: "16404A" }, line: { color: "2E6570", width: 1 } });
    s.addText(q[0], { x: M + 0.32, y, w: 0.85, h: 0.98, fontFace: F, fontSize: 21, bold: true, color: ACC_D, valign: "middle", margin: 0 });
    s.addText(q[1], { x: M + 1.25, y, w: 10.6, h: 0.98, fontFace: F, fontSize: 14.5, color: "FFFFFF", valign: "middle", margin: 0, lineSpacing: 21 });
  });
  pageNo(s, 6);
  s.addNotes("四个判断题：需求、思路、伦理、节奏。Q1最想听研究侧意见，Q3是伦理表态。");
})();

/* ---------- S7 细节与下一步 ---------- */
(() => {
  const s = base();
  kicker(s, "06 · 细节已备好");
  s.addText("设计细节都在 V2 方案里，组会后逐条过", { x: M, y: 0.72, w: 12, h: 0.6, fontFace: F, fontSize: 24, bold: true, color: TXT, margin: 0 });
  const items = [
    ["机制 A/B/C 全规格", "引出话术规范 · 分歧七类终点 · 三步校验交互化 · 验证建议淡出与移交曲线"],
    ["判定与治理", "任务三级（可自动验 / 需人工 / 不可验）· 双库分离 · 知情同意逐项 · 漂移金丝雀"],
    ["对接与验收", "链接键“学生×概念×时间” · 试点“自愿使用 + 8 项仪表” · RQ1 队列级口径"]
  ];
  items.forEach((it, i) => {
    const y = 1.6 + i * 1.05;
    s.addText(it[0], { x: M, y, w: 3.4, h: 0.9, fontFace: F, fontSize: 15, bold: true, color: PRI, valign: "middle", margin: 0 });
    s.addText(it[1], { x: 4.3, y, w: 8.4, h: 0.9, fontFace: F, fontSize: 13, color: MUT, valign: "middle", margin: 0, lineSpacing: 19 });
    if (i < 2) s.addShape(pres.shapes.LINE, { x: M, y: y + 0.95, w: W - 2 * M, h: 0, line: { color: LIN, width: 0.75 } });
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 5.0, w: W, h: 1.45, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "无论今天结论如何：", options: { bold: true, color: PRI } },
    { text: "方向确认 → 按分工排期，细节页即为底稿；方向存疑 → L-最小与打标签不受影响，照样先跑；伦理三件事 → 无论如何需要一个表态。", options: { color: TXT } }
  ], { x: M, y: 5.0, w: 12.1, h: 1.45, fontFace: F, fontSize: 15, valign: "middle", margin: 0, lineSpacing: 24 });
  s.addText("完整材料：《方案 V2.1》· 详细版 PPT（14 页）· 四份脑暴文档 · 审核意见",
    { x: M, y: 6.7, w: 12, h: 0.4, fontFace: F, fontSize: 12.5, color: MUT, margin: 0 });
  pageNo(s, 7);
  s.addNotes("收尾：细节在哪、两种结论的下一步、伦理表态必须。材料索引一行。");
})();

pres.writeFile({ fileName: "C:/Users/27059/Desktop/数据采集思路/组会汇报_自学Agent数据采集_简版_20261005.pptx" })
  .then(() => console.log("PPTX_DONE"));
