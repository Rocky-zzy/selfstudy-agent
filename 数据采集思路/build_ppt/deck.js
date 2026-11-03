const pptxgen = require("pptxgenjs");

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Agent 数据采集设计";
pres.title = "自学 Agent 数据采集方案";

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
  s.addText(txt, { x: M, y: 0.42, w: 10.5, h: 0.32, fontFace: F, fontSize: 12, bold: true,
    color: dark ? ACC_D : PRI, charSpacing: 3, margin: 0 });
}
function title(s, txt, dark = false, size = 26) {
  s.addText(txt, { x: M, y: 0.75, w: W - 2 * M, h: 0.62, fontFace: F, fontSize: size, bold: true,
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
function arrow(s, x, y, w, c = MUT) {
  s.addShape(pres.shapes.LINE, { x, y, w, h: 0, line: { color: c, width: 1.5, endArrowType: "triangle" } });
}
function vstack(items) {
  return items.map((it, i) => ({ text: it.t, options: { ...(it.o || {}), breakLine: i < items.length - 1 } }));
}

/* ---------- S1 封面 ---------- */
(() => {
  const s = base(true);
  kicker(s, "组会汇报 · 自学 Agent 的数据采集方案", true);
  s.addText([
    { text: "把自学 Agent 设计成", options: { breakLine: true } },
    { text: "“可观测的学习环境”", options: {} }
  ], { x: M, y: 2.0, w: 11.5, h: 2.1, fontFace: F, fontSize: 40, bold: true, color: "FFFFFF", margin: 0, lineSpacing: 58 });
  s.addText("需要哪些信息 · 如何获取 · 需要确定的事", { x: M, y: 4.2, w: 10, h: 0.5, fontFace: F, fontSize: 17, color: MUT_D, margin: 0 });
  s.addShape(pres.shapes.LINE, { x: M, y: 5.0, w: 2.8, h: 0, line: { color: PRI, width: 2 } });
  s.addText("下学期运行 ·《人工智能中的数学》（13 周 · 约 200 人）· 2026-10-07",
    { x: M, y: 5.2, w: 11, h: 0.4, fontFace: F, fontSize: 13, color: MUT_D, margin: 0 });
  s.addNotes("开场一句定调：今天三段——需要哪些信息（为什么）、如何获取（设计）、需要确定的事（收口）。设计细节都在方案文档，会上只过方向。");
})();

/* ---------- S2 需要哪些信息 · 四个问题 ---------- */
(() => {
  const s = base();
  kicker(s, "01 · 需要哪些信息");
  title(s, "先从四个研究问题出发");
  const cx = [M, 1.3, 5.6], cw = [0.7, 4.2, 7.15];
  s.addText("RQ", { x: cx[0], y: 1.6, w: cw[0], h: 0.4, fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 });
  s.addText("研究问题", { x: cx[1], y: 1.6, w: cw[1], h: 0.4, fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 });
  s.addText("需要的数据链（课程侧已有 + Agent 需补的）", { x: cx[2], y: 1.6, w: cw[2], h: 0.4, fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 });
  hline(s, M, 2.02, W - 2 * M, PRI);
  const rows = [
    ["RQ1", "学生能不能发现 AI 错了？会不会变强？", "检查与验证行为 → 对错误输出的反应 → 13 周变化轨迹（周测“找错校验”题型对接）"],
    ["RQ2", "哪种用 AI 的方式学得扎实？", "使用过程特征（怎么问 / 怎么用 / 怎么处理回答）→ 独立表现（周测 / 面谈）的概念级链接"],
    ["RQ3", "作业分高的人，考试也一样好吗？", "AI 辅助表现（作业）↔ 无 AI 表现（周测 / 考试）的结果对照——落差本身就是依赖度的度量"],
    ["RQ4", "面谈+对话能不能看出真的懂？", "交互中的解释 / 找错 / 提问表现 ↔ 面谈中的独立解释表现"]
  ];
  rows.forEach((r, i) => {
    const y = 2.17 + i * 1.02;
    s.addText(r[0], { x: cx[0], y, w: cw[0], h: 0.5, fontFace: F, fontSize: 15.5, bold: true, color: ACC, margin: 0 });
    s.addText(r[1], { x: cx[1], y, w: cw[1], h: 0.95, fontFace: F, fontSize: 12.5, bold: true, color: TXT, margin: 0, lineSpacing: 17 });
    s.addText(r[2], { x: cx[2], y, w: cw[2], h: 0.95, fontFace: F, fontSize: 12.5, color: MUT, margin: 0, lineSpacing: 17 });
    if (i < 3) hline(s, M, y + 0.92, W - 2 * M);
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.4, w: W, h: 0.68, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "课程侧已有的地基（周测 · 作业 · 对话记录 · 微问卷）全部沿用——", options: { bold: true, color: PRI } },
    { text: "本方案只补“看不见的那一半”。", options: { color: TXT } }
  ], { x: M, y: 6.4, w: 12.2, h: 0.68, fontFace: F, fontSize: 13.5, valign: "middle", margin: 0 });
  pageNo(s, 2);
  s.addNotes("从学姐的四个问题反推数据链，每条链=课程侧已有+Agent需补。落点在底部那句：只补看不见的那一半——这是本方案的边界声明。");
})();

/* ---------- S3 需要哪些信息 · 四类补采 ---------- */
(() => {
  const s = base();
  kicker(s, "01 · 需要哪些信息");
  title(s, "Agent 补采的四类数据");
  s.addText([
    { text: "现在的对话记录只知道：学生问了什么、AI 答了什么。", options: { bold: true, color: TXT } },
    { text: "  所以提议补采——", options: { bold: true, color: ACC } }
  ], { x: M, y: 1.55, w: 12.2, h: 0.45, fontFace: F, fontSize: 14.5, margin: 0 });
  const rows = [
    ["① AI 介入前学生的初始状态", "没有它，“AI 改变了什么”无从谈起；且初始判断一旦被 AI 锚定，事后问也问不回真值——只能在学习发生时顺便留下。", "RQ1 / RQ3"],
    ["② 学生对 AI 回答的处理过程", "接受、修改、拒绝、直接复制、根本没看——日志分不出来；这是 RQ1 / RQ2 的核心变量。", "RQ1 / RQ2"],
    ["③ 验证与理解的可检验证据", "写了三步校验 ≠ 真做了——“真懂”需要可检验的产物，不能靠自述。", "RQ1 / RQ4"],
    ["④ Agent 自身的行为记录", "Agent 会逐渐贴合学生偏好——不记录它做了什么，就分不清“学生的差异”和“Agent 引出的差异”。", "四问的归因前提"]
  ];
  rows.forEach((r, i) => {
    const y = 2.15 + i * 1.12;
    card(s, M, y, 12.13, 0.98, i === 3 ? PRI_T : "FFFFFF");
    s.addText(r[0], { x: M + 0.28, y: y + 0.1, w: 3.75, h: 0.8, fontFace: F, fontSize: 13.5, bold: true, color: TXT, margin: 0, valign: "middle", lineSpacing: 18 });
    s.addText(r[1], { x: 4.8, y: y + 0.1, w: 6.25, h: 0.8, fontFace: F, fontSize: 12, color: MUT, margin: 0, valign: "middle", lineSpacing: 16 });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 11.25, y: y + 0.27, w: 1.35, h: 0.44, rectRadius: 0.22, fill: { color: "FFFFFF" }, line: { color: PRI, width: 1 } });
    s.addText(r[2], { x: 11.25, y: y + 0.27, w: 1.35, h: 0.44, fontFace: F, fontSize: 10.5, bold: true, color: PRI, align: "center", valign: "middle", margin: 0 });
  });
  s.addText("四类都不需要学生额外填写——它们应该在学习发生时被自然留下。怎么做到：下一部分。",
    { x: M, y: 6.75, w: 12.2, h: 0.4, fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0 });
  pageNo(s, 3);
  s.addNotes("全场唯一要人记住的清单，讲完停一拍。第四类（Agent自身记录）最容易被忽略，用“归因前提”点明。");
})();

/* ---------- S4 如何获取 · A 与 B ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 如何获取");
  s.addText([
    { text: "核心原则：", options: { bold: true, color: PRI } },
    { text: "让研究需要的数据，成为好的教学动作的自然产物。", options: { color: TXT } }
  ], { x: M, y: 0.78, w: 12.1, h: 0.55, fontFace: F, fontSize: 20, bold: true, margin: 0 });
  // A
  card(s, M, 1.62, 12.13, 1.05, "FFFFFF");
  s.addText("A · 留在“AI 之前”", { x: M + 0.28, y: 1.74, w: 2.6, h: 0.8, fontFace: F, fontSize: 14.5, bold: true, color: PRI, valign: "middle", margin: 0 });
  s.addText("草稿与答案自动保存版本（学生零感知）；只有空手直接要答案时，才问一句“你现在做到哪一步了？”——每题至多一次，允许答“还没想”。",
    { x: 3.6, y: 1.74, w: 8.8, h: 0.8, fontFace: F, fontSize: 12.5, color: TXT, valign: "middle", margin: 0, lineSpacing: 18 });
  // B
  card(s, M, 2.87, 12.13, 2.6, "FFFFFF");
  s.addText("B · 留在“分歧处”", { x: M + 0.28, y: 3.0, w: 2.6, h: 0.45, fontFace: F, fontSize: 14.5, bold: true, color: PRI, margin: 0 });
  s.addText("学生与 AI 答案不一致时，记录学生怎么解决——信息量最高的时刻：",
    { x: 3.6, y: 3.02, w: 8.8, h: 0.4, fontFace: F, fontSize: 12.5, color: TXT, margin: 0 });
  const ends = ["验证后接受", "立即接受", "验证后拒绝", "未验证就拒绝", "局部采纳", "转向他人", "挂起"];
  ends.forEach((e, i) => {
    const x = 3.6 + (i % 4) * 2.25, y = 3.5 + Math.floor(i / 4) * 0.62;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: 2.1, h: 0.5, rectRadius: 0.07,
      fill: { color: i === 0 || i === 2 ? PRI : (i === 6 ? PRI_T : "FFFFFF") }, line: { color: PRI, width: 0.75 } });
    s.addText(e, { x, y, w: 2.1, h: 0.5, fontFace: F, fontSize: 12, bold: i === 0 || i === 2,
      color: i === 0 || i === 2 ? "FFFFFF" : TXT, align: "center", valign: "middle", margin: 0 });
  });
  s.addText("谁对谁错怎么判：计算题自动判 · 证明/概念题每周人工判一小批 · 开放讨论只记录",
    { x: 3.6, y: 4.85, w: 8.8, h: 0.4, fontFace: F, fontSize: 12.5, color: MUT, margin: 0 });
  s.addText("Agent 两个前提：有立场（提示最终给到底，否则分歧无从发生）· 不谄媚（被挑战就重新推导，不改口）",
    { x: M + 0.28, y: 5.62, w: 11.9, h: 0.4, fontFace: F, fontSize: 12.5, color: MUT, margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.25, w: W, h: 0.8, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "负担上限：", options: { bold: true, color: PRI } },
    { text: "Agent 主动发起的输入每次 ≤30 秒、每会话 ≤2 次；其余全部静默记录。", options: { color: TXT } }
  ], { x: M, y: 6.25, w: 12.2, h: 0.8, fontFace: F, fontSize: 13.5, valign: "middle", margin: 0 });
  pageNo(s, 4);
  s.addNotes("对错判定的解释（被问到再展开）：计算题机器自动判对错；证明题概念题机器判不了，分歧事件每周人工补一小批对错标签（不是批改，每条只答“谁对”，有周上限）；开放讨论没有对错只记录。为什么只判分歧事件：没有分歧就没有“谁对谁错”的问题。A 的关键细节：不强制先答（避免承诺仪式），初始采集必须在 AI 内容出现之前（锚定不可逆）。");
})();

/* ---------- S4.5 学生视角实例 ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 如何获取 · 学生视角");
  title(s, "一个学生的一晚：第 5 周周三，4 题作业（2 题强制校验）");
  const cols = [
    ["第 1 题 · 非强制", PRI_T, PRI, [
      { text: "空手问 AI → 被反问“你现在做到哪一步了？”→ 说了自己算到一半的思路（初始状态①被记下）", o: { fontSize: 12, color: TXT } },
      { text: "要了两次提示后拿到完整解答；与自己草稿一致 → 接受", o: { fontSize: 12, color: TXT } },
      { text: "全程无打断；系统静默记下：用法（先提示后答案）、判断变化、终点类型", o: { fontSize: 12, bold: true, color: PRI } }
    ]],
    ["第 2 题 · 强制校验（难题）", "FFFFFF", TXT, [
      { text: "自己先做了证明 → 请 AI 检查 → AI 说第 3 步错了，学生反驳 → AI 重新推导后说服学生（分歧处理②被记下）", o: { fontSize: 12, color: TXT } },
      { text: "三步校验界面：代特殊值（自动判）→ 换方法重做（自动比对）→ 前提判断（对答案判）", o: { fontSize: 12, color: TXT } },
      { text: "校验过程与产物随作业提交——本来就是作业要求的一部分", o: { fontSize: 12, bold: true, color: PRI } }
    ]],
    ["第 4 题 · 非强制", "FFFFFF", TXT, [
      { text: "赶时间，做完直接交，没碰校验界面（界面在，提醒了一句）", o: { fontSize: 12, color: TXT } },
      { text: "空着就空着——系统不逼你", o: { fontSize: 12, color: TXT } },
      { text: "第 2 题做了校验、第 4 题没用 → 这就是“自愿验证率”的来源③", o: { fontSize: 12, bold: true, color: PRI } }
    ]]
  ];
  cols.forEach((c, i) => {
    const x = M + i * 4.13;
    card(s, x, 1.6, 3.85, 4.35, c[1], c[3] && i === 0 ? PRI : LIN, i === 0 ? 1.5 : 0.75);
    s.addText(c[0], { x: x + 0.25, y: 1.8, w: 3.35, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: c[2], margin: 0 });
    s.addText(vstack(c[3].map(it => ({ t: it.text, o: it.options }))),
      { x: x + 0.25, y: 2.3, w: 3.4, h: 3.5, fontFace: F, margin: 0, lineSpacing: 16.5, paraSpaceAfter: 9 });
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.2, w: W, h: 0.85, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "学生感知到的：一个先问想法、给提示、被反驳会重推的 AI + 难题要做三步校验（课内要求）。\n", options: { color: TXT } },
    { text: "学生感知不到的：草稿版本、接受延迟、分歧裁决、AI 自查——但数据已经产生。", options: { bold: true, color: PRI } }
  ], { x: M, y: 6.2, w: 12.2, h: 0.85, fontFace: F, fontSize: 12.5, valign: "middle", margin: 0, lineSpacing: 18 });
  pageNo(s, 5);
  s.addNotes("这页把A/B/C落到一个具体学生的一晚。三栏对应三题，每栏第三行（绿字）是系统侧视角。关键句在底部：学生感知不到，但数据已经产生——这就是可观测学习环境的含义。");
})();

/* ---------- S4.6 技术实现 ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 如何获取 · 技术实现");
  title(s, "Agent 怎么设计才能做到这些（A / B 部分）", false, 24);
  card(s, M, 1.55, 5.95, 5.15, "FFFFFF");
  s.addText("一次对话在系统里的样子", { x: M + 0.28, y: 1.75, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "Agent = LLM（策略写进系统提示词）+ 一组工具调用 + 外挂日志", o: { fontSize: 12.5, bold: true, color: TXT } },
    { t: "工具1 状态记录：自动快照草稿/答案字段（触发：首输/粘贴/停顿/提交）；AI 内容呈现前写入“初始状态”", o: { fontSize: 12.5, color: MUT } },
    { t: "工具2 验错器：符号/数值检查器先跑，结果作为“AI 的验证状态”随回答附记（G1 题自动判对错）", o: { fontSize: 12.5, color: MUT } },
    { t: "工具3 校验界面：接收三步产物（代值/第二路径/前提判断），对参考答案判对错后落库", o: { fontSize: 12.5, color: MUT } },
    { t: "工具4 事件写入：分歧开窗/终点判定/建议淡出计数，全部连时间戳进日志", o: { fontSize: 12.5, color: MUT } },
    { t: "策略在提示词里：先诊断后表态 · 提示阶梯(4级)到顶给完整解 · 被挑战必须重推 · 每会话验证建议≤2次", o: { fontSize: 12.5, color: MUT } }
  ]), { x: M + 0.28, y: 2.2, w: 5.45, h: 4.4, fontFace: F, margin: 0, lineSpacing: 17, paraSpaceAfter: 8 });
  card(s, 6.78, 1.55, 5.95, 5.15, "FFFFFF");
  s.addText("分歧窗口 B 怎么自动开", { x: 7.06, y: 1.75, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "分歧判定 = 规则，不靠大模型猜：", o: { fontSize: 12.5, bold: true, color: TXT } },
    { t: "① 学生答案字段 vs AI 答案 → 验错器数值比对（G1 全自动）", o: { fontSize: 12.5, color: MUT } },
    { t: "② 学生消息出现反驳标记（“不对/我觉得错/你确定?”）→ 开窗并进入挑战流程", o: { fontSize: 12.5, color: MUT } },
    { t: "③ 学生接受动作（提交=接受 / 继续编辑=修改）→ 事件流自然给出终点", o: { fontSize: 12.5, color: MUT } },
    { t: "“未验证就拒绝” = 有反驳标记但无任何验证产物 → 自动分类", o: { fontSize: 12.5, color: MUT } },
    { t: "防谄媚的技术做法：挑战触发“重推模式”——要求模型从零重新推导并与原结论比对，一致才坚持；不一致则改口并记录改口原因（对学生可见且合理）", o: { fontSize: 12.5, color: TXT } },
    { t: "证明/概念题：验错器判不了 → 事件记“待裁决”进入周批次（若课程以计算题为主，此项量很小）", o: { fontSize: 12.5, color: MUT } }
  ]), { x: 7.06, y: 2.2, w: 5.45, h: 4.4, fontFace: F, margin: 0, lineSpacing: 17, paraSpaceAfter: 8 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.9, w: W, h: 0.45, fill: { color: ACC_T }, line: { type: "none" } });
  s.addText("要点：数据不需要“发明采集器”——四个工具挂在 Agent 工具层，日志随调用自然产生。",
    { x: M, y: 6.9, w: 12.2, h: 0.45, fontFace: F, fontSize: 12.5, bold: true, color: ACC, valign: "middle", margin: 0 });
  pageNo(s, 6);
  s.addNotes("技术要点：Agent=LLM+工具层+日志，四个工具（状态记录/验错器/校验界面/事件写入）都挂在工具调用层，数据是调用的副产品。分歧判定是规则不是模型判断，保证可复现。防谄媚的实做：挑战时触发重推模式，从零重推并与原结论比对。模型快照与温度固定，逐调用记录版本串；每周一组固定标准交互重放比对（金丝雀）确认行为未漂移。");
})();

/* ---------- S5 如何获取 · C 作业三步校验 ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 如何获取 · C");
  title(s, "C｜三步校验，长在作业流程里");
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 1.5, w: W, h: 0.72, fill: { color: ACC_T }, line: { type: "none" } });
  s.addText([
    { text: "课程要求：作业强制三步校验 →", options: { bold: true, color: ACC } },
    { text: " 验证天然发生在每一次作业中——这是整个方案最大的锚点。", options: { color: TXT } }
  ], { x: M, y: 1.5, w: 12.2, h: 0.72, fontFace: F, fontSize: 14.5, valign: "middle", margin: 0 });
  s.addText("以一次作业 4 题为例：", { x: M, y: 2.42, w: 4, h: 0.4, fontFace: F, fontSize: 13.5, bold: true, color: TXT, margin: 0 });
  card(s, M, 2.9, 5.95, 1.95, PRI_T, PRI, 1.5);
  s.addText("较难的 2 题 · 强制显式校验", { x: M + 0.28, y: 3.08, w: 5.4, h: 0.4, fontFace: F, fontSize: 14.5, bold: true, color: PRI, margin: 0 });
  s.addText("通过 Agent 的校验界面完成三步，过程与产物随作业一起提交——负担为零：它本来就是课程要求的作业内容。",
    { x: M + 0.28, y: 3.55, w: 5.4, h: 1.1, fontFace: F, fontSize: 12.5, color: TXT, margin: 0, lineSpacing: 18 });
  card(s, 6.78, 2.9, 5.95, 1.95, "FFFFFF");
  s.addText("其余 2 题 · 引导但不强制", { x: 7.06, y: 3.08, w: 5.4, h: 0.4, fontFace: F, fontSize: 14.5, bold: true, color: TXT, margin: 0 });
  s.addText("同一个界面、同样的引导，但不要求提交——用不用、交不交都行，空着也可以。",
    { x: 7.06, y: 3.55, w: 5.4, h: 1.1, fontFace: F, fontSize: 12.5, color: MUT, margin: 0, lineSpacing: 18 });
  const steps = [
    ["特殊值代入", "输入输出自动判对错"],
    ["换方法重做", "双路径结果自动比对"],
    ["前提判断", "成立/不成立，对答案判"]
  ];
  steps.forEach((st, i) => {
    const x = M + i * 4.13;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 5.05, w: 3.85, h: 0.78, rectRadius: 0.07, fill: { color: "FFFFFF" }, line: { color: PRI, width: 1 } });
    s.addText([
      { text: st[0] + "  ", options: { bold: true, fontSize: 13, color: PRI } },
      { text: st[1], options: { fontSize: 11.5, color: MUT } }
    ], { x: x + 0.15, y: 5.05, w: 3.6, h: 0.78, fontFace: F, valign: "middle", margin: 0 });
  });
  s.addText([
    { text: "得到三样东西：", options: { bold: true, color: TXT } },
    { text: "① 每周全员、连续 13 周的高质量验证数据（强制题）；② 非强制题上的", options: { color: MUT } },
    { text: "自愿验证率", options: { bold: true, color: ACC } },
    { text: "——同样的界面摆着，谁主动做、谁不做（空着不是缺失，是数据）；③ 作业校验 × 周测找错题 × 交互中自发验证，三处互证。", options: { color: MUT } }
  ], { x: M, y: 6.1, w: 12.2, h: 0.95, fontFace: F, fontSize: 12.5, margin: 0, lineSpacing: 18 });
  pageNo(s, 7);
  s.addNotes("强制/非强制是同一个界面，唯一差异是“要不要提交”——所以非强制题的行为干净可比。强制题数量与难度选择由出题人（学姐/老师）定，Agent 不越权；校验产物（代数值、前提判断）可对答案自动判对错。");
})();

/* ---------- S6 冻结与对接 ---------- */
(() => {
  const s = base();
  kicker(s, "02 · 如何获取 · 运行方式");
  title(s, "开课前建成冻结，学期中零改动");
  const phases = [
    ["开学前 · 本学期", "建成全部功能\n开课前试运行 + 验收\n版本冻结（模型 · 策略 · 界面）", PRI_T, PRI],
    ["学期中 · 13 周", "只运行与记录\n发现的问题记台账\n涉及行为的一律不动", "FFFFFF", TXT],
    ["学期后", "数据分析\n与课程侧对接\n迭代下一版", "FFFFFF", TXT]
  ];
  phases.forEach((p, i) => {
    const x = M + i * 4.13;
    card(s, x, 1.65, 3.85, 2.15, p[2], p[3] === PRI ? PRI : LIN, p[3] === PRI ? 1.5 : 0.75);
    s.addText(p[0], { x: x + 0.25, y: 1.85, w: 3.35, h: 0.4, fontFace: F, fontSize: 14.5, bold: true, color: p[3] === PRI ? PRI : TXT, margin: 0 });
    s.addText(p[1], { x: x + 0.25, y: 2.35, w: 3.35, h: 1.3, fontFace: F, fontSize: 12, color: p[3] === PRI ? TXT : MUT, margin: 0, lineSpacing: 18 });
    if (i < 2) arrow(s, x + 3.9, 2.7, 0.18, PRI);
  });
  s.addText("冻结同时是研究效度要求：13 周里所有学生面对同一个测量仪器，行为数据才可比。",
    { x: M, y: 4.05, w: 12.2, h: 0.42, fontFace: F, fontSize: 13, bold: true, color: PRI, margin: 0 });
  card(s, M, 4.65, 12.13, 2.0, "FFFFFF");
  s.addText("数据怎么对接", { x: M + 0.28, y: 4.85, w: 4, h: 0.4, fontFace: F, fontSize: 14.5, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "链接键：学生 × 概念 × 时间——课程成绩与 Agent 行为数据按概念对上", o: { fontSize: 12.5, color: TXT } },
    { t: "周测保持纸质（无 AI 最硬的保证），只按题目录入分数；标签在出题时顺手打", o: { fontSize: 12.5, color: TXT } },
    { t: "课程侧四类数据（周测 · 作业 · 对话记录 · 微问卷）照常收集，互不干扰", o: { fontSize: 12.5, color: TXT } }
  ]), { x: M + 0.28, y: 5.3, w: 11.6, h: 1.25, fontFace: F, margin: 0, lineSpacing: 18, paraSpaceAfter: 7 });
  pageNo(s, 8);
  s.addNotes("细节（备注）：模型快照与参数固定、逐调用记录版本；每周用一组固定标准交互重放比对（金丝雀）确认模型行为没漂；开课前试运行的验收项：自愿使用意愿、分歧率、引出接受率、校验界面完成率与耗时、快照覆盖率、概念题判定队列长度、摩擦预算。");
})();

/* ---------- S7 需要人做的事 ---------- */
(() => {
  const s = base();
  kicker(s, "03 · 分工");
  title(s, "需要人做的四类事");
  const rows = [
    ["Agent 建设与验错器", "开课前完成：Agent 本体、答案自动验错、校验界面、日志系统"],
    ["课程侧对接", "贯穿全程：题库打标签（出题时顺手）· 周测按题录分数 · 机器判不了的分歧事件记“待裁决”（若课程以计算题为主，此项极少）"],
    ["学期中运行观察", "使用情况 · 模型一致性检查 · 问题台账（只记录，不改系统）"],
    ["学期后分析", "数据整理 · 对接研究侧（学姐方）的分析"]
  ];
  rows.forEach((r, i) => {
    const y = 1.65 + i * 1.13;
    card(s, M, y, 12.13, 0.98, i === 0 ? PRI_T : "FFFFFF");
    s.addText(r[0], { x: M + 0.28, y: y + 0.1, w: 3.1, h: 0.8, fontFace: F, fontSize: 14.5, bold: true, color: TXT, valign: "middle", margin: 0 });
    s.addText(r[1], { x: 4.3, y: y + 0.1, w: 8.0, h: 0.8, fontFace: F, fontSize: 12.5, color: MUT, valign: "middle", margin: 0, lineSpacing: 17 });
  });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 6.35, w: W, h: 0.7, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText("本方案只界定“需要人做什么”，不预设几个人做——投入与人员由项目组统筹。",
    { x: M, y: 6.35, w: 12.2, h: 0.7, fontFace: F, fontSize: 13.5, bold: true, color: PRI, valign: "middle", margin: 0 });
  pageNo(s, 9);
  s.addNotes("若被问“要几个人”：回答“四类事的量级都在描述里写清了（如概念题判定每周封顶一小批），怎么排人由项目组定，我们不预设也不拍板”。");
})();

/* ---------- S8 需要确定的事 ---------- */
(() => {
  const s = base(true);
  kicker(s, "04 · 需要确定的事", true);
  title(s, "今天请组会定的四件事", true);
  const qs = [
    ["1", "四类数据需求认不认？有无遗漏、哪个最优先？（最想听研究侧意见）"],
    ["2", "获取方式：A 留在 AI 之前 · B 留在分歧处 · C 长在作业里——方向行不行？（学生视角与技术实现见 P5-6）"],
    ["3", "与学姐对齐：校验产物并入作业提交的形式、强制题的数量与难度选择（课程设计决定）"],
    ["4", "时间线：本学期建成并冻结（含开课前试运行）→ 下学期全程零改动运行"]
  ];
  qs.forEach((q, i) => {
    const y = 1.75 + i * 1.08;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: M, y, w: 12.13, h: 0.9, rectRadius: 0.08,
      fill: { color: "16404A" }, line: { color: "2E6570", width: 1 } });
    s.addText(q[0], { x: M + 0.32, y, w: 0.7, h: 0.9, fontFace: F, fontSize: 20, bold: true, color: ACC_D, valign: "middle", margin: 0 });
    s.addText(q[1], { x: M + 1.15, y, w: 10.7, h: 0.9, fontFace: F, fontSize: 14, color: "FFFFFF", valign: "middle", margin: 0, lineSpacing: 20 });
  });
  s.addText("设计细节（对错判定 · Agent 行为规则 · 数据治理 · 试运行验收）都在《方案 V2》文档——方向确认后逐条过。",
    { x: M, y: 6.35, w: 12, h: 0.4, fontFace: F, fontSize: 13, color: MUT_D, margin: 0 });
  pageNo(s, 10);
  s.addNotes("伦理与知情同意属课程/研究设计侧（学姐方），本方案不讨论、只在工程上配合数据治理。收尾话术：这四件定了，下一步就是按时间线排开课前的工作。");
})();


/* ---------- S11 扩展·讲解模式 候选时刻 ---------- */
(() => {
  const s = base();
  kicker(s, "05 · 扩展 · 讲解模式");
  title(s, "知识点讲解的交互，也能成为可观测的环境");
  s.addText([
    { text: "难题：被动阅读几乎不留信号（作业有产物，讲解没有）。破解：", options: { bold: true, color: TXT } },
    { text: "评估织入活动本身（stealth assessment）+ 把参与度变成可编码行为（ICAP）+ 生成性学习策略既是教学也是测量。", options: { color: MUT } }
  ], { x: M, y: 1.5, w: 12.2, h: 0.62, fontFace: F, fontSize: 12.5, margin: 0, lineSpacing: 17 });
  const rows = [
    ["N0 追问类型学", "追问自动分类：澄清 / 深化 / 要例子 / 质疑——自发的理解状态信号", "零", "✅"],
    ["N1 呈现层行为 + 满意度热力图", "讲解分段呈现；回滚 / 重读记录；评分原因对齐到段（零新增负担）", "近零", "✅"],
    ["N2 误解触发与复燃", "讲解警示易错点后，提问再踩同一坑 = 复燃信号 → 进误解档案", "零", "✅"],
    ["N3 间隔重现微检", "后续讲解顺带“上次的 X 还记得吗？”——可跳过，跳过也是信号", "低", "✅"],
    ["N4 预测-揭示", "讲解设问给可点选的猜测选项，先猜后揭示——点选可选，猜错也有益", "中", "✅"],
    ["N5 讲后生成收尾", "“用一句话说说你的理解 / 给个自己的例子”——引导窗口，不强制提交", "中", "✅"],
    ["N6 OLM 对照纠错转正", "展示系统对你的判断，一键纠错——最高置信信号，校准画像", "低", "✅"]
  ];
  rows.forEach((r, i) => {
    const y = 2.22 + i * 0.64;
    s.addText(r[0], { x: M, y, w: 3.55, h: 0.55, fontFace: F, fontSize: 12.5, bold: true, color: PRI, margin: 0, valign: "middle" });
    s.addText(r[1], { x: 4.3, y, w: 6.7, h: 0.55, fontFace: F, fontSize: 11.5, color: TXT, margin: 0, valign: "middle", lineSpacing: 14 });
    s.addText(r[2], { x: 11.15, y, w: 0.75, h: 0.55, fontFace: F, fontSize: 11.5, color: MUT, margin: 0, valign: "middle", align: "center" });
    s.addText(r[3], { x: 11.95, y, w: 0.75, h: 0.55, fontFace: F, fontSize: 12, bold: true, color: PRI, margin: 0, valign: "middle", align: "center" });
    if (i < rows.length - 1) hline(s, M, y + 0.58, W - 2 * M);
  });
  pageNo(s, 11);
  s.addNotes("讲解模式七件：N0/N1/N2零干扰先上；N3/N4/N5是微任务，逐个A/B验收（满意度不掉+自愿使用）；N6是打开已有OLM面板。文献依据全部在《讲解模式可观测框架》文档（26条），包括pretesting效应（猜错也有益）、hypercorrection（高信心错误修正更牢）、ICAP行为谱、生成性学习八策略。N5已定：引导窗口、不强制提交，空着也是信号。");
})();

/* ---------- S12 扩展·判定与投放 ---------- */
(() => {
  const s = base();
  kicker(s, "05 · 扩展 · 讲解模式");
  title(s, "微任务怎么跑：投放 → 判定 → 入档", false, 24);
  card(s, M, 1.55, 5.95, 3.55, "FFFFFF");
  s.addText("判定规则（产物 → 证据）", { x: M + 0.28, y: 1.75, w: 5.4, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "易错点命中：产物与追问对图谱 268 条易错点查表；命中即写入误解档案（复用 pending → quote 验证 → apply 管线）", o: { fontSize: 12, color: TXT } },
    { t: "ICAP 档位归类：每次互动按行为记档——只读 / 操作 / 生成 / 对话共创；追问与微任务动作都记", o: { fontSize: 12, color: TXT } },
    { t: "原文对照：复述类产物与讲解原文逐字比对——落在原文内的算复述，原文外的算用户自己的生成（信息量最大）", o: { fontSize: 12, color: TXT } },
    { t: "判定结果只写入画像（S1-S4）；界面不出现任何“你懂没懂”的反馈", o: { fontSize: 12, bold: true, color: PRI } }
  ]), { x: M + 0.28, y: 2.2, w: 5.45, h: 2.8, fontFace: F, margin: 0, lineSpacing: 16.5, paraSpaceAfter: 8 });
  card(s, 6.78, 1.55, 5.95, 3.55, "FFFFFF");
  s.addText("投放规则（微任务怎么跑）", { x: 7.06, y: 1.75, w: 5.5, h: 0.4, fontFace: F, fontSize: 14, bold: true, color: PRI, margin: 0 });
  s.addText(vstack([
    { t: "频率：每会话至多 1 个（起步值）", o: { fontSize: 12, color: TXT } },
    { t: "位置：讲解结束后（N5 生成收尾）· 讲解设问处（N4 预测-揭示）· 后续讲解用到旧概念时（N3 间隔重现）", o: { fontSize: 12, color: TXT } },
    { t: "形态：N4 = 点选猜测选项；N5 = 单行输入框，留空直接继续讲解；N3 = “记得 / 不记得 / 提示我”三键", o: { fontSize: 12, color: TXT } },
    { t: "记录：每次投放记 offer / used / skip，连时间戳进日志", o: { fontSize: 12, color: TXT } },
    { t: "验收：A/B 对照（有 vs 无）——满意度不低于对照组且自愿使用率达标才保留；不达标撤下或改话术", o: { fontSize: 12, color: TXT } }
  ]), { x: 7.06, y: 2.2, w: 5.45, h: 2.8, fontFace: F, margin: 0, lineSpacing: 16.5, paraSpaceAfter: 8 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 5.45, w: W, h: 1.0, fill: { color: PRI_T }, line: { type: "none" } });
  s.addText([
    { text: "完整链路：", options: { bold: true, color: PRI } },
    { text: "微任务投放 → 用户动作（点选 / 填写 / 跳过）→ 三类判定 → 写入画像（误解档案 · 偏好 · 元认知）→ 影响下一轮讲解的策略选择。", options: { color: TXT } }
  ], { x: M, y: 5.45, w: 12.2, h: 1.0, fontFace: F, fontSize: 13.5, valign: "middle", margin: 0, lineSpacing: 21 });
  s.addText("判定规则、投放参数与 26 条文献依据的完整版，见《讲解模式可观测框架》文档。",
    { x: M, y: 6.65, w: 12, h: 0.35, fontFace: F, fontSize: 11.5, color: MUT, margin: 0 });
  pageNo(s, 12);
  s.addNotes("被问“为什么不直接测理解”时：IOED 与流利感错觉表明自评与自报不可靠，所以判定全部是对照式的（查表/分类/quote 比对），没有理解评分这种构念。文献：pretesting（Kornell 2009，猜错也有益）、hypercorrection（高信心错误修正更牢）、ICAP（Chi & Wylie 2014）、生成性学习八策略（Fiorella & Mayer 2015）。");
})();

pres.writeFile({ fileName: "C:/Users/27059/Desktop/数据采集思路/组会汇报_自学Agent数据采集_20261007.pptx" })
  .then(() => console.log("PPTX_DONE"));
