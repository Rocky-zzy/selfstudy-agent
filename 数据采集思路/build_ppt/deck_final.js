const pptxgen = require("pptxgenjs");

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Agent 数据采集设计";
pres.title = "自学 Agent 数据采集方案（优化版）";

const W = 13.33, H = 7.5, M = 0.6;
const F = "Microsoft YaHei";
const BG = "FFFFFF", DARK = "0F2E33";
const PRI = "0F5E68", PRI_T = "EAF3F4";
const ACC = "C2410C", ACC_D = "F2B04C", ACC_T = "FBF0DD";
const TXT = "1F2937", MUT = "64748B", LIN = "D9E2E5";
const MUT_D = "9FB8BC";

const shadow = () => ({ type: "outer", color: "1F2937", blur: 7, offset: 2, angle: 60, opacity: 0.14 });

function base(dark = false) {
  const s = pres.addSlide();
  s.background = { color: dark ? DARK : BG };
  return s;
}
function kicker(s, txt, dark = false) {
  s.addText(txt, { x: M, y: 0.42, w: 10.5, h: 0.32, fontFace: F, fontSize: 12, bold: true,
    color: dark ? ACC_D : PRI, charSpacing: 3, margin: 0 });
}
function title(s, txt, dark = false) {
  s.addText(txt, { x: M, y: 0.75, w: W - 2 * M, h: 0.62, fontFace: F, fontSize: 26, bold: true,
    color: dark ? "FFFFFF" : TXT, margin: 0 });
}
function pageNo(s, n) {
  s.addText(String(n), { x: W - 0.95, y: 7.05, w: 0.5, h: 0.3, fontFace: F,
    fontSize: 12, color: MUT, align: "right", margin: 0 });
}
function hline(s, x, y, w, c = LIN) {
  s.addShape(pres.shapes.LINE, { x, y, w, h: 0, line: { color: c, width: 0.75 } });
}
function card(s, x, y, w, h, fill = "FFFFFF", borderC = LIN, borderW = 0.75) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06,
    fill: { color: fill }, line: { color: borderC, width: borderW } });
}
function chip(s, x, y, w, h, t, fill = "FFFFFF", tc = TXT, bold = false, fs = 12) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.07,
    fill: { color: fill }, line: { color: fill === "FFFFFF" ? LIN : PRI, width: 1 } });
  s.addText(t, { x: x + 0.05, y, w: w - 0.1, h, fontFace: F, fontSize: fs, bold,
    color: tc, align: "center", valign: "middle", margin: 0 });
}
function vstack(items) {
  return items.map((it, i) => ({ text: it.t, options: { ...(it.o || {}), breakLine: i < items.length - 1 } }));
}

/* ---------- 1 封面 ---------- */
(() => {
  const s = base(true);
  kicker(s, "组会汇报 · 自学 Agent 的数据采集方案", true);
  s.addText([
    { text: "把自学 Agent 设计成", options: { breakLine: true } },
    { text: "“可观测的学习环境”", options: {} }
  ], { x: M, y: 2.0, w: 11.5, h: 2.1, fontFace: F, fontSize: 40, bold: true, color: "FFFFFF", margin: 0, lineSpacing: 58 });
  s.addText("让高质量研究数据在学习过程中自然产生", { x: M, y: 4.2, w: 10, h: 0.5, fontFace: F, fontSize: 17, color: MUT_D, margin: 0 });
  s.addShape(pres.shapes.LINE, { x: M, y: 5.0, w: 2.8, h: 0, line: { color: PRI, width: 2 } });
  s.addText("下学期运行 ·《人工智能中的数学》（13 周 · 约 200 人）· 2026-10-08",
    { x: M, y: 5.2, w: 11, h: 0.4, fontFace: F, fontSize: 13, color: MUT_D, margin: 0 });
  s.addNotes("开场定调：三段——设计目标、怎么采集（机制与实例）、需要确定的事。讲解模式扩展附在最后。");
})();

/* ---------- 2 设计目标 ---------- */
(() => {
  const s = base();
  kicker(s, "01 · 设计目标");
  title(s, "Agent 侧的设计目标");
  card(s, M, 1.62, 5.95, 1.9, PRI_T);
  s.addText("学生视角", { x: M + 0.28, y: 1.82, w: 5.3, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText("一个好用的学习工具：先问我的想法、给提示而不是直接给答案、可以帮我验证。",
    { x: M + 0.28, y: 2.28, w: 5.35, h: 1.05, fontFace: F, fontSize: 12.5, color: TXT, margin: 0, lineSpacing: 19 });
  card(s, 6.78, 1.62, 5.95, 1.9, "FFFFFF");
  s.addText("系统视角", { x: 7.06, y: 1.82, w: 5.3, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText("一个可观测的学习环境：高质量研究数据在学习过程中自然产生。",
    { x: 7.06, y: 2.28, w: 5.35, h: 1.05, fontFace: F, fontSize: 12.5, color: TXT, margin: 0, lineSpacing: 19 });
  s.addText("设计原则", { x: M, y: 3.85, w: 4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: TXT, margin: 0 });
  const rules = [
    ["① 不增加学生负担", "被动采集为主，主动输入每次 ≤30 秒"],
    ["② 采集动作 = 教学动作", "只用“好家教本来就会做”的动作"],
    ["③ 隐藏测量", "学生感知不到数据采集过程"],
    ["④ 数据即时入档", "逐字记录 + 时间戳，不事后补录"]
  ];
  rules.forEach((r, i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = M + col * 6.18, y = 4.35 + row * 1.15;
    card(s, x, y, 5.95, 1.0, "FFFFFF");
    s.addText(r[0], { x: x + 0.28, y: y + 0.12, w: 5.4, h: 0.36, fontFace: F, fontSize: 13.5, bold: true, color: TXT, margin: 0 });
    s.addText(r[1], { x: x + 0.28, y: y + 0.52, w: 5.4, h: 0.36, fontFace: F, fontSize: 12, color: MUT, margin: 0 });
  });
  pageNo(s, 2);
  s.addNotes("两个视角一句话说清双面性；四条原则是后面所有机制的验收尺。");
})();

/* ---------- 3 需要采集的数据 ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 需要采集的数据");
  title(s, "Agent 负责补采的四类数据");
  const cx = [M, 4.05, 8.0], cw = [3.35, 3.85, 4.7];
  const heads = ["数据类别", "来源", "研究价值"];
  heads.forEach((h, i) => s.addText(h, { x: cx[i] + (i === 0 ? 0 : 0.18), y: 1.6, w: cw[i], h: 0.38,
    fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 }));
  hline(s, M, 2.0, W - 2 * M, PRI);
  const rows = [
    ["① AI 介入前的初始状态", "草稿、答案输入、对话中的自述", "判断 AI 影响的基线（RQ1 / RQ3）"],
    ["② 对 AI 回答的处理过程", "接受 / 修改 / 拒绝 / 复制的行为记录", "使用方式与学习效果的关联（RQ1 / RQ2）"],
    ["③ 验证与理解的证据", "三步校验的产物", "独立判断与真实理解的证据（RQ1 / RQ4）"],
    ["④ Agent 自身的行为记录", "提示级别、立场变化、验证状态", "区分学生差异与 Agent 差异（全部 RQ）"]
  ];
  rows.forEach((r, i) => {
    const y = 2.16 + i * 1.06;
    s.addText(r[0], { x: cx[0], y, w: cw[0], h: 0.95, fontFace: F, fontSize: 12.5, bold: true, color: TXT, valign: "middle", margin: 0, lineSpacing: 17 });
    s.addText(r[1], { x: cx[1] + 0.18, y, w: cw[1], h: 0.95, fontFace: F, fontSize: 12, color: MUT, valign: "middle", margin: 0, lineSpacing: 17 });
    s.addText(r[2], { x: cx[2] + 0.18, y, w: cw[2], h: 0.95, fontFace: F, fontSize: 12, color: MUT, valign: "middle", margin: 0, lineSpacing: 17 });
    if (i < 3) hline(s, M, y + 0.98, W - 2 * M);
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.5, w: W, h: 0.62, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "四类都不需要学生额外填写——", options: { bold: true, color: PRI } },
    { text: "它们在学习发生时被自然留下（课程侧的周测 · 作业 · 对话记录 · 微问卷照常收集）。", options: { color: TXT } }
  ], { x: M, y: 6.5, w: 12.2, h: 0.62, fontFace: F, fontSize: 12.5, valign: "middle", margin: 0 });
  pageNo(s, 3);
  s.addNotes("四类各配来源与价值；第四类最容易被忽略——没有它分不清学生差异和Agent差异。");
})();

/* ---------- 4 学生视角 ---------- */
(() => {
  const s = base();
  kicker(s, "03 · 学生视角");
  title(s, "一个学生的一晚：第 5 周周三，4 题作业（2 题强制校验）");
  const cols = [
    ["第 1 题 · 非强制", PRI_T, PRI, [
      "空手问 AI → 被反问“你现在做到哪一步了？”→ 说了自己算到一半的思路（初始状态被记下）",
      "要了两次提示后拿到完整解答；与自己草稿一致 → 接受",
      "全程无打断；系统静默记下：用法、判断变化、终点类型"
    ]],
    ["第 2 题 · 强制校验（难题）", "FFFFFF", TXT, [
      "自己先做了证明 → 请 AI 检查 → AI 说第 3 步错了 → 反驳 → AI 重新推导后说服学生（分歧处理被记下）",
      "三步校验界面：代特殊值 → 换方法重做 → 前提判断（产物自动判）",
      "校验过程与产物随作业提交——本来就是作业要求的一部分"
    ]],
    ["第 4 题 · 非强制", "FFFFFF", TXT, [
      "赶时间，做完直接交，没碰校验界面（界面在，提醒了一句）",
      "空着就空着——系统不逼你",
      "第 2 题做了校验、第 4 题没用 → 这就是“自愿验证率”的来源"
    ]]
  ];
  cols.forEach((c, i) => {
    const x = M + i * 4.13;
    card(s, x, 1.62, 3.85, 4.3, c[1], i === 0 ? PRI : LIN, i === 0 ? 1.5 : 0.75);
    s.addText(c[0], { x: x + 0.25, y: 1.82, w: 3.35, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: c[2], margin: 0 });
    s.addText(vstack(c[3].map(t => ({ t, o: { fontSize: 12, color: TXT } }))),
      { x: x + 0.25, y: 2.32, w: 3.4, h: 3.45, fontFace: F, margin: 0, lineSpacing: 16.5, paraSpaceAfter: 9, valign: "middle" });
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.15, w: W, h: 0.9, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "学生感知到的：好用的学习工具 + 课程要求的作业流程。", options: { color: TXT, breakLine: true } },
    { text: "学生感知不到的：草稿版本、接受延迟、分歧记录——但数据已经产生。", options: { bold: true, color: PRI } }
  ], { x: M, y: 6.15, w: 12.2, h: 0.9, fontFace: F, fontSize: 12.5, valign: "middle", margin: 0, lineSpacing: 18 });
  pageNo(s, 4);
  s.addNotes("把机制落到一个具体学生的一晚。每栏末行是系统侧视角。底部两句是点题。");
})();

/* ---------- 5 三个机制 ---------- */
(() => {
  const s = base();
  kicker(s, "04 · 数据采集的三个机制");
  title(s, "A · B · C：同一份底账的三个补全手段");
  const cx = [M, 2.5, 7.6], cw = [1.8, 5.0, 5.1];
  const heads = ["机制", "设计", "信息收集效果"];
  heads.forEach((h, i) => s.addText(h, { x: cx[i] + (i === 0 ? 0 : 0.18), y: 1.62, w: cw[i], h: 0.38,
    fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 }));
  hline(s, M, 2.02, W - 2 * M, PRI);
  const rows = [
    ["A · 自动留痕", "做题过程与 AI 前后的答案、修改自动保存；只有空手直接要答案时，才问一句“做到哪一步了”", "对应数据①，学生零感知——判断变化的完整链路"],
    ["B · 分歧窗口", "学生与 AI 答案不一致时，记录学生怎么解决（接受 / 拒绝 / 验证 / 挂起）", "对应数据②，信息量最高的时刻——用 AI 方式的核心变量"],
    ["C · 校验作业化", "课程要求的“三步校验”变成可记录的交互操作，随作业提交", "对应数据③，采集就是练习——负担为零的验证证据"]
  ];
  rows.forEach((r, i) => {
    const y = 2.2 + i * 1.42;
    s.addText(r[0], { x: cx[0], y, w: cw[0], h: 1.3, fontFace: F, fontSize: 12.5, bold: true, color: PRI, valign: "middle", margin: 0, lineSpacing: 17 });
    s.addText(r[1], { x: cx[1] + 0.18, y, w: cw[1], h: 1.3, fontFace: F, fontSize: 12, color: TXT, valign: "middle", margin: 0, lineSpacing: 17 });
    s.addText(r[2], { x: cx[2] + 0.18, y, w: cw[2], h: 1.3, fontFace: F, fontSize: 12, color: MUT, valign: "middle", margin: 0, lineSpacing: 17 });
    if (i < 2) hline(s, M, y + 1.34, W - 2 * M);
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.5, w: W, h: 0.62, fill: { color: ACC_T }, line: { type: "none" } });
  s.addText([
    { text: "负担上限：", options: { bold: true, color: ACC } },
    { text: "Agent 主动发起的输入每次 ≤30 秒、每会话 ≤2 次；其余全部静默记录。", options: { color: TXT } }
  ], { x: M, y: 6.5, w: 12.2, h: 0.62, fontFace: F, fontSize: 12.5, valign: "middle", margin: 0 });
  pageNo(s, 5);
  s.addNotes("A/B/C不是三个功能，是同一份交互底账在三个时刻的补全：AI之前、分歧处、验证时。");
})();

/* ---------- 6 机制B技术实现 ---------- */
(() => {
  const s = base();
  kicker(s, "05 · 机制 B · 技术实现");
  title(s, "分歧窗口怎么自动开");
  card(s, M, 1.62, 12.13, 2.5, "FFFFFF");
  s.addText("分歧判定规则（规则判定，不靠模型猜）", { x: M + 0.3, y: 1.82, w: 8, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  const rules = [
    ["①", "学生答案字段 vs AI 答案", "→ 验错器数值比对，自动判定"],
    ["②", "学生消息出现反驳标记（“不对 / 我觉得错 / 你确定”）", "→ 开分歧窗口，进入挑战流程"],
    ["③", "提交 = 接受 / 继续编辑 = 修改", "→ 事件流自动给出终点"]
  ];
  rules.forEach((r, i) => {
    const y = 2.32 + i * 0.56;
    s.addText([
      { text: r[0] + " ", options: { bold: true, color: PRI } },
      { text: r[1] + "  ", options: { color: TXT } },
      { text: r[2], options: { color: MUT } }
    ], { x: M + 0.3, y, w: 11.5, h: 0.5, fontFace: F, fontSize: 12.5, margin: 0, valign: "middle" });
  });
  card(s, M, 4.32, 12.13, 1.0, PRI_T);
  s.addText([
    { text: "防谄媚：", options: { bold: true, color: PRI } },
    { text: "挑战触发“重推模式”——从零重新推导并与原结论比对：一致才坚持，不一致则改口并记录原因。", options: { color: TXT } }
  ], { x: M + 0.3, y: 4.32, w: 11.55, h: 1.0, fontFace: F, fontSize: 12.5, valign: "middle", margin: 0, lineSpacing: 19 });
  s.addText("分歧的七类解决方式（自动分类）", { x: M, y: 5.55, w: 6, h: 0.36, fontFace: F, fontSize: 12.5, bold: true, color: TXT, margin: 0 });
  const ends = ["验证后接受", "立即接受", "验证后拒绝", "未验证就拒绝", "局部采纳", "转向他人", "挂起"];
  ends.forEach((e, i) => {
    const x = M + (i % 4) * 3.08, y = 5.98 + Math.floor(i / 4) * 0.62;
    chip(s, x, y, 2.85, 0.5, e, i === 0 || i === 2 ? PRI : "FFFFFF", i === 0 || i === 2 ? "FFFFFF" : TXT, i === 0 || i === 2, 12);
  });
  pageNo(s, 6);
  s.addNotes("分歧判定全是规则（数值比对/标记词/事件流），可复现可审计；证明/概念题验错器判不了的记待裁决（量可能极少）。");
})();

/* ---------- 7 机制C作业化 ---------- */
(() => {
  const s = base();
  kicker(s, "06 · 机制 C · 作业内设计");
  title(s, "三步校验，长在作业流程里");
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 1.5, w: W, h: 0.72, fill: { color: ACC_T }, line: { type: "none" } });
  s.addText([
    { text: "课程要求：作业强制三步校验 →", options: { bold: true, color: ACC } },
    { text: " 验证天然发生在每一次作业中——这是整个方案最大的锚点。", options: { color: TXT } }
  ], { x: M, y: 1.5, w: 12.2, h: 0.72, fontFace: F, fontSize: 13.5, valign: "middle", margin: 0 });
  card(s, M, 2.42, 5.95, 1.85, PRI_T, PRI, 1.5);
  s.addText("较难的 2 题 · 强制显式校验", { x: M + 0.28, y: 2.58, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText("通过 Agent 的校验界面完成三步，过程与产物随作业一起提交——负担为零：它本来就是课程要求的作业内容。",
    { x: M + 0.28, y: 3.04, w: 5.4, h: 1.1, fontFace: F, fontSize: 12.5, color: TXT, margin: 0, lineSpacing: 18 });
  card(s, 6.78, 2.42, 5.95, 1.85, "FFFFFF");
  s.addText("其余 2 题 · 引导但不强制", { x: 7.06, y: 2.58, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: TXT, margin: 0 });
  s.addText("同一个界面、同样的引导，但不要求提交——用不用、交不交都行，空着也可以。",
    { x: 7.06, y: 3.04, w: 5.4, h: 1.1, fontFace: F, fontSize: 12.5, color: MUT, margin: 0, lineSpacing: 18 });
  const steps = [
    ["特殊值代入", "输入输出自动判对错"],
    ["换方法重做", "双路径结果自动比对"],
    ["前提判断", "成立 / 不成立，对答案判"]
  ];
  steps.forEach((st, i) => {
    const x = M + i * 4.13;
    card(s, x, 4.45, 3.85, 0.8, "FFFFFF", PRI, 1);
    s.addText([
      { text: st[0] + "  ", options: { bold: true, fontSize: 13, color: PRI } },
      { text: st[1], options: { fontSize: 11.5, color: MUT } }
    ], { x: x + 0.18, y: 4.45, w: 3.55, h: 0.8, fontFace: F, valign: "middle", margin: 0 });
  });
  s.addText([
    { text: "得到三样东西：", options: { bold: true, color: TXT } },
    { text: "① 每周全员、连续 13 周的高质量验证数据（强制题）；② 非强制题上的", options: { color: MUT } },
    { text: "自愿验证率", options: { bold: true, color: ACC } },
    { text: "——空着不是缺失，是数据；③ 作业校验 × 周测找错题 × 交互自发验证，三处互证。", options: { color: MUT } }
  ], { x: M, y: 5.5, w: 12.2, h: 0.95, fontFace: F, fontSize: 12.5, margin: 0, lineSpacing: 19 });
  pageNo(s, 7);
  s.addNotes("强制题数量与难度由出题人定，Agent只保证两类题同一界面——强制与否是唯一差异。");
})();

/* ---------- 8 需要确定的事 ---------- */
(() => {
  const s = base();
  kicker(s, "07 · 请组会确定");
  title(s, "需要确定的事");
  const qs = [
    ["1", "四类数据需求认不认？有无遗漏、哪个最优先？（最想听研究侧意见）"],
    ["2", "获取方式：A 留在 AI 之前 · B 留在分歧处 · C 长在作业里——方向行不行？"],
    ["3", "与学姐对齐：校验产物并入作业提交的形式、强制题的数量与难度选择（课程设计决定）"],
    ["4", "时间线：本学期建成并冻结（含开课前试运行）→ 下学期全程零改动运行"]
  ];
  qs.forEach((q, i) => {
    const y = 1.68 + i * 1.24;
    s.addShape(pres.shapes.OVAL, { x: M, y: y + 0.17, w: 0.66, h: 0.66, fill: { color: PRI }, line: { type: "none" } });
    s.addText(q[0], { x: M, y: y + 0.17, w: 0.66, h: 0.66, fontFace: F, fontSize: 18, bold: true, color: "FFFFFF", align: "center", valign: "middle", margin: 0 });
    s.addText(q[1], { x: 1.6, y, w: 11.1, h: 1.0, fontFace: F, fontSize: 14, color: TXT, valign: "middle", margin: 0, lineSpacing: 21 });
    if (i < 3) hline(s, M, y + 1.14, W - 2 * M);
  });
  pageNo(s, 8);
  s.addNotes("四个方向级判断。定了这四件，下一步就是按时间线排开课前的工作。");
})();

/* ---------- 9 运行方式与数据对接 ---------- */
(() => {
  const s = base();
  kicker(s, "08 · 运行方式");
  title(s, "开课前建成冻结，学期中零改动");
  const phases = [
    ["开学前 · 本学期", "建成全部功能\n开课前试运行 + 验收\n版本冻结（模型 · 策略 · 界面）", PRI_T, true],
    ["学期中 · 13 周", "只运行与记录\n发现的问题记台账\n涉及行为的一律不动", "FFFFFF", false],
    ["学期后", "数据分析\n与课程侧对接\n迭代下一版", "FFFFFF", false]
  ];
  phases.forEach((p, i) => {
    const x = M + i * 4.13;
    card(s, x, 1.62, 3.85, 2.1, p[2], p[3] ? PRI : LIN, p[3] ? 1.5 : 0.75);
    s.addText(p[0], { x: x + 0.25, y: 1.8, w: 3.35, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: p[3] ? PRI : TXT, margin: 0 });
    s.addText(p[1], { x: x + 0.25, y: 2.28, w: 3.35, h: 1.3, fontFace: F, fontSize: 12, color: p[3] ? TXT : MUT, margin: 0, lineSpacing: 18 });
  });
  s.addText("冻结同时是研究效度要求：13 周里所有学生面对同一个测量仪器，行为数据才可比。",
    { x: M, y: 3.95, w: 12.2, h: 0.4, fontFace: F, fontSize: 13, bold: true, color: PRI, margin: 0 });
  card(s, M, 4.5, 12.13, 2.1, "FFFFFF");
  s.addText("数据怎么对接", { x: M + 0.28, y: 4.68, w: 4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "链接键：学生 × 概念 × 时间——课程成绩与 Agent 行为数据按概念对上", o: { fontSize: 12.5, color: TXT } },
    { t: "周测保持纸质（无 AI 最硬的保证），只按题目录入分数；标签在出题时顺手打", o: { fontSize: 12.5, color: TXT } },
    { t: "课程侧四类数据（周测 · 作业 · 对话记录 · 微问卷）照常收集，互不干扰", o: { fontSize: 12.5, color: TXT } }
  ]), { x: M + 0.28, y: 5.14, w: 11.6, h: 1.35, fontFace: F, margin: 0, lineSpacing: 18, paraSpaceAfter: 7 });
  pageNo(s, 9);
  s.addNotes("模型快照固定、每周一组标准交互重放比对（金丝雀）；开课前试运行验收项在方案文档。");
})();

/* ---------- 10 需要人做的事 ---------- */
(() => {
  const s = base();
  kicker(s, "09 · 分工");
  title(s, "需要人做的四类事");
  const rows = [
    ["Agent 建设与验错器", "开课前完成：Agent 本体、答案自动验错、校验界面、日志系统"],
    ["课程侧对接", "贯穿全程：题库打标签（出题时顺手）· 周测按题录分数"],
    ["学期中运行观察", "使用情况 · 模型一致性检查 · 问题台账（只记录，不改系统）"],
    ["学期后分析", "数据整理 · 对接研究侧（学姐方）的分析"]
  ];
  rows.forEach((r, i) => {
    const y = 1.65 + i * 1.13;
    card(s, M, y, 12.13, 0.98, i === 0 ? PRI_T : "FFFFFF");
    s.addText(r[0], { x: M + 0.28, y: y + 0.1, w: 3.4, h: 0.8, fontFace: F, fontSize: 14, bold: true, color: TXT, valign: "middle", margin: 0 });
    s.addText(r[1], { x: 4.55, y: y + 0.1, w: 7.75, h: 0.8, fontFace: F, fontSize: 12.5, color: MUT, valign: "middle", margin: 0, lineSpacing: 18 });
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.35, w: W, h: 0.7, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText("本方案只界定“需要人做什么”，不预设几个人做——投入与人员由项目组统筹。",
    { x: M, y: 6.35, w: 12.2, h: 0.7, fontFace: F, fontSize: 13, bold: true, color: PRI, valign: "middle", margin: 0 });
  pageNo(s, 10);
  s.addNotes("若被问要几个人：工作量在描述里，排人由项目组定。");
})();

/* ---------- 11 讲解模式 N0-N6 ---------- */
(() => {
  const s = base();
  kicker(s, "10 · 扩展 · 讲解模式");
  title(s, "知识点讲解的交互，也能成为可观测的环境");
  const cx = [M, 2.6, 10.9], cw = [1.95, 8.2, 1.85];
  const heads = ["机制", "说明", "干扰度"];
  heads.forEach((h, i) => s.addText(h, { x: cx[i] + (i === 0 ? 0 : 0.18), y: 1.62, w: cw[i], h: 0.38,
    fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 }));
  hline(s, M, 2.02, W - 2 * M, PRI);
  const rows = [
    ["N0 追问类型学", "追问自动分类：澄清 / 深化 / 要例子 / 质疑——自发的理解状态信号", "零"],
    ["N1 呈现层行为", "讲解分段呈现；回滚 / 重读记录；评分原因对齐到段", "近零"],
    ["N2 误解触发与复燃", "讲解警示易错点后，提问再踩同一坑 = 复燃信号 → 进误解档案", "零"],
    ["N3 间隔重现微检", "后续讲解顺带“上次的 X 还记得吗？”——可跳过，跳过也是信号", "低"],
    ["N4 预测-揭示", "讲解设问给可点选的猜测选项，先猜后揭示——点选可选，猜错也有益", "中"],
    ["N5 讲后生成收尾", "“用一句话说说你的理解 / 给个自己的例子”——引导窗口，不强制提交", "中"],
    ["N6 OLM 对照纠错", "展示系统对你的判断，一键纠错——最高置信信号，校准画像", "低"]
  ];
  rows.forEach((r, i) => {
    const y = 2.18 + i * 0.66;
    s.addText(r[0], { x: cx[0], y, w: cw[0], h: 0.6, fontFace: F, fontSize: 12, bold: true, color: PRI, valign: "middle", margin: 0 });
    s.addText(r[1], { x: cx[1] + 0.18, y, w: cw[1], h: 0.6, fontFace: F, fontSize: 12, color: TXT, valign: "middle", margin: 0 });
    s.addText(r[2], { x: cx[2] + 0.18, y, w: cw[2], h: 0.6, fontFace: F, fontSize: 12, color: MUT, valign: "middle", align: "center", margin: 0 });
    if (i < rows.length - 1) hline(s, M, y + 0.62, W - 2 * M);
  });
  pageNo(s, 11);
  s.addNotes("七件全部方向已确认；N0-N2零干扰先上，微任务逐个A/B验收。26条文献依据在《讲解模式可观测框架》文档。");
})();

/* ---------- 12 微任务运行规则 ---------- */
(() => {
  const s = base();
  kicker(s, "11 · 扩展 · 讲解模式");
  title(s, "微任务怎么跑：投放 → 判定 → 入档");
  card(s, M, 1.62, 5.95, 3.5, "FFFFFF");
  s.addText("判定规则（产物 → 证据）", { x: M + 0.28, y: 1.8, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "易错点命中：产物与追问对图谱易错点查表；命中即写入误解档案", o: { fontSize: 12, color: TXT } },
    { t: "ICAP 档位归类：每次互动按行为记档——只读 / 操作 / 生成 / 对话共创", o: { fontSize: 12, color: TXT } },
    { t: "原文对照：复述类产物与讲解原文逐字比对——落在原文内算复述，原文外算用户自己的生成", o: { fontSize: 12, color: TXT } },
    { t: "判定结果只写入画像；界面不出现任何“你懂没懂”的反馈", o: { fontSize: 12, bold: true, color: PRI } }
  ]), { x: M + 0.28, y: 2.26, w: 5.45, h: 2.75, fontFace: F, margin: 0, lineSpacing: 16.5, paraSpaceAfter: 8 });
  card(s, 6.78, 1.62, 5.95, 3.5, "FFFFFF");
  s.addText("投放规则（微任务怎么跑）", { x: 7.06, y: 1.8, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "频率：每会话至多 1 个（起步值）", o: { fontSize: 12, color: TXT } },
    { t: "位置：讲解结束后（N5）· 设问处（N4）· 讲到旧概念时（N3）", o: { fontSize: 12, color: TXT } },
    { t: "形态：N4 点选猜测；N5 单行输入、留空直接继续；N3 三键“记得 / 不记得 / 提示我”", o: { fontSize: 12, color: TXT } },
    { t: "记录：每次投放记 offer / used / skip，连时间戳", o: { fontSize: 12, color: TXT } },
    { t: "验收：A/B 对照满意度不掉且自愿使用达标才保留", o: { fontSize: 12, color: TXT } }
  ]), { x: 7.06, y: 2.26, w: 5.45, h: 2.75, fontFace: F, margin: 0, lineSpacing: 16.5, paraSpaceAfter: 8 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 5.4, w: W, h: 1.0, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "完整链路：", options: { bold: true, color: PRI } },
    { text: "微任务投放 → 用户动作（点选 / 填写 / 跳过）→ 三类判定 → 写入画像 → 影响下一轮讲解的策略选择。", options: { color: TXT } }
  ], { x: M, y: 5.4, w: 12.2, h: 1.0, fontFace: F, fontSize: 13, valign: "middle", margin: 0, lineSpacing: 20 });
  s.addText("判定规则、投放参数与文献依据的完整版，见《讲解模式可观测框架》文档。",
    { x: M, y: 6.6, w: 12, h: 0.35, fontFace: F, fontSize: 11.5, color: MUT, margin: 0 });
  pageNo(s, 12);
  s.addNotes("被问为什么不直接测理解：IOED与流利感错觉表明自评不可靠，判定全是对照式（查表/分类/quote比对）。");
})();

/* ---------- 13 致谢 ---------- */
(() => {
  const s = base(true);
  s.addText("谢谢大家", { x: M, y: 2.9, w: W - 2 * M, h: 1.1, fontFace: F, fontSize: 44, bold: true,
    color: "FFFFFF", align: "center", margin: 0 });
  s.addText("请各位老师同学批评指正", { x: M, y: 4.15, w: W - 2 * M, h: 0.5, fontFace: F, fontSize: 16,
    color: MUT_D, align: "center", margin: 0 });
  s.addShape(pres.shapes.LINE, { x: W / 2 - 1.2, y: 5.1, w: 2.4, h: 0, line: { color: PRI, width: 2 } });
  s.addNotes("收尾。");
})();

pres.writeFile({ fileName: "C:/Users/27059/Desktop/数据采集思路/组会汇报_自学Agent数据采集_优化版_20261008.pptx" })
  .then(() => console.log("PPTX_DONE"));
