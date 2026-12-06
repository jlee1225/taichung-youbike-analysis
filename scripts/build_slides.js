// 產生上台簡報（PowerPoint）：reports/slides/taichung_youbike_slides.pptx
//
// 執行：NODE_PATH=/opt/homebrew/lib/node_modules node scripts/build_slides.js
// 前置：scripts/make_slide_figures.py（圖在 reports/slides/figures/）。
// 正文 18 張與問答備用 B1–B9；每張的講稿與數字來源寫在講者備註。數字直接引用 reports/*.md，不在這裡重算。
//
// 報告人與問答用連結不寫在程式裡：放在專案根目錄的 slides.local.json（格式見 slides.example.json，不上傳）。
// 有這個檔時會另外產生 reports/slides/taichung_youbike_slides.local.pptx（封面有報告人，不上傳）；
// 沒有的話只產生封面是「〔班級　學號　姓名〕」的版本。
//
// 版面：16:9（13.33 × 7.5 吋）；字型 微軟正黑體（Microsoft JhengHei，寫在佈景主題，含東亞字型）。
// 版面配置（layout）：COVER、LEAD（眉標＋結論句標題＋一句重點）、TITLE_ONLY、CLOSING。
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const JSZip = require(require.resolve("jszip", { paths: [require.resolve("pptxgenjs")] }));

const ROOT = path.resolve(__dirname, "..");
const FIG = path.join(ROOT, "reports/slides/figures");
const LOCAL_CFG = path.join(ROOT, "slides.local.json");
const IS_LOCAL = process.argv.includes("--local");
const CFG = IS_LOCAL ? JSON.parse(fs.readFileSync(LOCAL_CFG, "utf8")) : {};
const OUT = path.join(ROOT, IS_LOCAL ? "reports/slides/taichung_youbike_slides.local.pptx" : "reports/slides/taichung_youbike_slides.pptx");

const FONT = "Microsoft JhengHei";
const FONT_HANT = "微軟正黑體";
const THEME = {
  name: "Taichung YouBike",
  colors: {
    dk1: "1F2328", lt1: "FFFFFF", dk2: "12305A", lt2: "EEF2F7",
    accent1: "184F95", accent2: "C4461B", accent3: "F28C5A", accent4: "1BAF7A",
    accent5: "6DA7EC", accent6: "5F6670", hlink: "184F95", folHlink: "5F6670",
  },
};
// 資料類別色：和 src/youbike/plotstyle.py 的 SEV 相同（圖是點陣圖，不跟著佈景主題變）
const SEV = { severe: "C4461B", mild: "F28C5A", normal: "DCDBD5", idle: "1BAF7A" };
const GAP = "5B3FD6"; // s12 服務缺口圖的紫色

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.title = "台中市 YouBike 2.0 站點供需合理性與站點特性分析";
pres.subject = "原市區 8 區，2026 年 9–11 月，TDX 每分鐘車位資料";
pres.theme = { headFontFace: FONT, bodyFontFace: FONT };
const C = pres.SchemeColor;

const W = 13.333, MX = 0.6, CW = W - 2 * MX;
const FIGBOX = { x: MX, y: 2.2, w: CW, h: 4.7 }; // 圖的可用範圍（標題、重點句之下）

// ---------- 版面配置 ----------
const kicker = (color) => ({ placeholder: { options: { name: "kicker", type: "body", x: MX, y: 0.36, w: 9, h: 0.36, fontSize: 15, bold: true, color, margin: 0, valign: "top", bullet: false }, text: "" } });
const title = (color) => ({ placeholder: { options: { name: "title", type: "title", x: MX, y: 0.72, w: CW, h: 0.74, fontSize: 30, bold: true, color, margin: 0, valign: "top", align: "left" }, text: "" } });
const slideNumber = { x: 12.23, y: 7.0, w: 0.5, h: 0.3, fontSize: 11, color: "5F6670", align: "right" };

pres.defineSlideMaster({
  title: "COVER",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.7, y: 1.5, w: 6.2, h: 2.5, fontSize: 38, bold: true, color: C.background1, margin: 0, valign: "top", align: "left" }, text: "" } },
    { placeholder: { options: { name: "sub", type: "body", x: 0.7, y: 4.2, w: 6.2, h: 1.0, fontSize: 20, color: C.background2, margin: 0, valign: "top", bullet: false }, text: "" } },
    { placeholder: { options: { name: "meta", type: "body", x: 0.7, y: 5.35, w: 6.2, h: 1.3, fontSize: 16, color: C.background2, margin: 0, valign: "top", bullet: false }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "LEAD",
  background: { color: C.background1 },
  objects: [
    kicker(C.accent1), title(C.text1),
    { placeholder: { options: { name: "lead", type: "body", x: MX, y: 1.5, w: CW, h: 0.5, fontSize: 18, color: C.text1, margin: 0, valign: "top", bullet: false }, text: "" } },
  ],
  slideNumber,
});
pres.defineSlideMaster({
  title: "TITLE_ONLY",
  background: { color: C.background1 },
  objects: [kicker(C.accent1), title(C.text1)],
  slideNumber,
});
pres.defineSlideMaster({
  title: "CLOSING",
  background: { color: C.text2 },
  objects: [kicker(C.accent5), title(C.background1)],
  slideNumber: { ...slideNumber, color: "C9D3E2" },
});

// ---------- 小工具 ----------
function pngSize(file) {
  const b = fs.readFileSync(file);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
}
function fig(s, name, box, alt, align = "center") {
  const file = path.join(FIG, name);
  const { w: pw, h: ph } = pngSize(file);
  const ar = pw / ph;
  let w = box.w, h = w / ar;
  if (h > box.h) { h = box.h; w = h * ar; }
  const x = box.x + (align === "center" ? (box.w - w) / 2 : align === "right" ? box.w - w : 0);
  s.addImage({ path: file, x, y: box.y, w, h, altText: alt, objectName: name.replace(".png", "") });
  return { x, y: box.y, w, h };
}
function txt(s, text, o) {
  s.addText(text, Object.assign({ isTextBox: true, margin: 0, valign: "top", color: C.text1, fontSize: 18 }, o));
}
function card(s, x, y, w, h, o = {}) {
  const opt = { x, y, w, h, rectRadius: 0.1, fill: { color: o.fill || C.background2 } };
  if (o.transparency != null) opt.fill.transparency = o.transparency;
  if (o.name) opt.objectName = o.name;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, opt);
}
// 卡片：粗體小標＋內文（內文可以是字串或段落陣列）
function cardText(s, x, y, w, h, head, body, o = {}) {
  card(s, x, y, w, h, o);
  const pad = o.pad || 0.25;
  const paras = Array.isArray(body) ? body : [body];
  const runs = [{ text: head, options: { bold: true, fontSize: o.headSize || 20, color: o.headColor || C.accent1, breakLine: true, paraSpaceAfter: 6 } }];
  paras.forEach((p, i) => {
    const po = { fontSize: o.bodySize || 18, color: o.bodyColor || C.text1, paraSpaceAfter: o.paraSpace ?? 6 };
    if (o.bullets) po.bullet = { indent: 18 };
    if (i < paras.length - 1) po.breakLine = true;
    if (typeof p === "string") runs.push({ text: p, options: po });
    else p.forEach((r, j) => runs.push({ text: r.text, options: Object.assign({}, po, r.options || {}, { breakLine: j === p.length - 1 && i < paras.length - 1 }) }));
  });
  txt(s, runs, { x: x + pad, y: y + pad * 0.85, w: w - 2 * pad, h: h - 1.7 * pad });
}
function stat(s, x, y, w, num, label, o = {}) {
  const nh = o.numH || 0.95;
  txt(s, num, { x, y, w, h: nh, fontSize: o.numSize || 54, bold: true, color: o.color || C.accent1, valign: "bottom", align: o.align || "left" });
  txt(s, label, { x, y: y + nh + 0.06, w, h: o.labelH || 0.75, fontSize: o.labelSize || 18, align: o.align || "left" });
}
function source(s, text, o = {}) {
  txt(s, text, { x: MX, y: o.y || 6.98, w: 10.6, h: 0.3, fontSize: 11, color: o.color || C.accent6 });
}
const B = (text, color) => ({ text, options: { bold: true, color: color || C.accent1 } });
const T = (text) => ({ text });
function head(s, k, t, lead) {
  s.addText(k, { placeholder: "kicker" });
  s.addText(t, { placeholder: "title" });
  if (lead) s.addText(lead, { placeholder: "lead" });
}
let section = "";
function newSlide(master, sec) {
  if (sec !== section) { pres.addSection({ title: sec }); section = sec; }
  return pres.addSlide({ masterName: master, sectionTitle: sec });
}
const tableHead = (cells, o = {}) => cells.map((c) => ({ text: c, options: Object.assign({ bold: true, color: C.background1, fill: { color: C.accent1 } }, o) }));
const TBL = { fontSize: 17, color: C.text1, border: { type: "solid", pt: 0.75, color: "D5D9E0" }, valign: "middle" };

// =====================================================================
// 開場
// =====================================================================
const S1 = "開場", S2 = "方法", S3 = "結果一：車流量合理性", S4 = "結果二：站點特性", S5 = "收尾", S6 = "問答備用";

// 1 封面
{
  const s = newSlide("COVER", S1);
  s.addText([
    { text: "台中市 YouBike 2.0", options: { breakLine: true } },
    { text: "站點供需合理性", options: { breakLine: true } },
    { text: "與站點特性分析" },
  ], { placeholder: "title" });
  s.addText("以 TDX 每分鐘車位資料推估｜原市區 8 區，2026 年 9–11 月", { placeholder: "sub" });
  const presenters = CFG.presenters && CFG.presenters.length ? CFG.presenters : ["〔班級　學號　姓名〕"];
  s.addText([{ text: "資料分析課程報告｜2026 年 12 月", options: { breakLine: true, paraSpaceAfter: 6 } }]
    .concat(presenters.map((t, i) => ({ text: t, options: { breakLine: i < presenters.length - 1 } }))), { placeholder: "meta" });
  const mp = 0.14, mw = 5.45 - 2 * mp, mh = mw * pngSize(path.join(FIG, "s10_map.png")).h / pngSize(path.join(FIG, "s10_map.png")).w;
  card(s, 7.3, 1.75, 5.45, mh + 2 * mp, { fill: C.background1, name: "cover-map-card" });
  fig(s, "s10_map.png", { x: 7.3 + mp, y: 1.75 + mp, w: mw, h: mh }, "原市區 8 區 YouBike 站點平日缺車分級地圖");
  txt(s, "平日站點分類：嚴重缺車、輕度缺車、正常、閒置柱", { x: 7.3, y: 1.75 + mh + 2 * mp + 0.15, w: 5.45, h: 0.35, fontSize: 14, color: C.background2 });
  s.addNotes(
    "大家好，我們報告的是台中市 YouBike 2.0 的站點分析。資料是 TDX 每分鐘的可借、可還車位數，範圍是原市區 8 區、2026 年 9 到 11 月。右邊這張地圖是後面的主要結果之一：平日每一站的缺車分級。\n" +
    "（約 15 秒）"
  );
}

// 2 核心問題
{
  const s = newSlide("TITLE_ONLY", S1);
  head(s, "開場", "站上有沒有車，是公共自行車的核心問題");
  stat(s, MX, 1.95, 5.0, "209 萬", "2026 年 9 月全市租借車次（2,091,631）", { numSize: 60, numH: 1.0 });
  stat(s, MX, 4.1, 5.0, "1.3 萬", "全市車輛（13,227 輛），1,834 個租借站", { numSize: 60, numH: 1.0 });
  cardText(s, 6.1, 2.05, CW - 5.5, 2.15, "RQ1　車流量合理性",
    "柱數與配車，能不能承接一天內的借還波動？哪些站缺車、缺位，哪些站柱太多？", { headSize: 22 });
  cardText(s, 6.1, 4.5, CW - 5.5, 2.15, "RQ2　站點特性",
    "站點的空間分布與一日節奏如何？和捷運、公車、人口有什麼關聯？", { headSize: 22 });
  source(s, "資料：政府資料開放平臺 88614 臺中市公共自行車租借統計（2026-09，全市）");
  s.addNotes(
    "台中 2026 年 9 月全市租借約 209 萬車次、車輛約 1.3 萬輛。使用者最在意的是到站有沒有車、要還的時候有沒有位。\n" +
    "所以第一個問題看柱數和配車能不能承接一天內的借還波動；第二個問題看站點的空間結構、時間型態，和捷運、公車、人口的關聯。\n" +
    "數字來源：data/processed/monthly_rental_stats.csv（data.gov.tw 88614）。（約 50 秒）"
  );
}

// 3 資料與限制
{
  const s = newSlide("TITLE_ONLY", S1);
  head(s, "開場", "台中只有車位資料，所以流量是「下限」");
  const tw = (CW - 3 * 0.3) / 4;
  [["每 1 分鐘", "TDX 車位資料"], ["886 站", "原市區 8 區"], ["57 天", "平日，9–11 月"], ["29 天", "假日，9–11 月"]].forEach(([n, l], i) => {
    const x = MX + i * (tw + 0.3);
    card(s, x, 1.85, tw, 1.35);
    txt(s, n, { x: x + 0.25, y: 1.97, w: tw - 0.5, h: 0.62, fontSize: 32, bold: true, color: C.accent1, valign: "bottom" });
    txt(s, l, { x: x + 0.25, y: 2.65, w: tw - 0.5, h: 0.4, fontSize: 16 });
  });
  txt(s, "排除全市停駛 2 天（10-23、10-24）與 TDX 資料缺漏 3 天（11-18、11-19、11-25）；另排除資料有問題的 29 站",
    { x: MX, y: 3.33, w: CW, h: 0.4, fontSize: 15, color: C.accent6 });
  const cw2 = (CW - 0.3) / 2;
  const box = (x, mark, markColor, hd, items) => {
    card(s, x, 3.95, cw2, 2.8);
    s.addShape(pres.shapes.OVAL, { x: x + 0.3, y: 4.17, w: 0.5, h: 0.5, fill: { color: markColor }, objectName: hd + "-mark" });
    txt(s, mark, { x: x + 0.3, y: 4.17, w: 0.5, h: 0.5, fontSize: 20, bold: true, color: C.background1, align: "center", valign: "middle" });
    txt(s, hd, { x: x + 0.95, y: 4.17, w: cw2 - 1.2, h: 0.5, fontSize: 22, bold: true, color: markColor, valign: "middle" });
    txt(s, items.map((t, i) => ({ text: t, options: { bullet: { indent: 18 }, breakLine: i < items.length - 1, paraSpaceAfter: 8 } })),
      { x: x + 0.3, y: 4.9, w: cw2 - 0.6, h: 1.7 });
  };
  box(MX, "✓", C.accent1, "能說什麼", ["站上有沒有車、有沒有位", "一天內車數怎麼擺盪（活動量下限）", "站與站、區與區的比較"]);
  box(MX + cw2 + 0.3, "✕", C.accent2, "不能說什麼", ["借車次數（同分鐘一借一還會抵銷）", "哪些變化是調度、哪些是使用者", "空站時沒被滿足的需求"]);
  source(s, "資料：TDX 公共自行車每分鐘車位資料（2026-09-01～11-30，原市區 8 區）");
  s.addNotes(
    "台中沒有公開逐筆交易和調度紀錄，只有每分鐘的可借、可還車數。兩次更新之間一借一還會抵銷，也分不出調度車，所以用差分推估的流量都是下限，報告一律叫「活動量下限」或「淨流量」，不叫借車次數。\n" +
    "期間 91 天，排除全市停駛的 10-23、10-24（颱風，公告待核對）和 TDX 整段缺漏的 3 天，剩平日 57 天、假日 29 天；915 站排除 29 站後可分析 886 站。\n" +
    "數字來源：reports/data_quality.md §2–3。（約 70 秒）"
  );
}

// =====================================================================
// 方法
// =====================================================================
// 4 pipeline
{
  const s = newSlide("LEAD", S2);
  head(s, "方法", "一條 Python pipeline 從原始資料跑到報告",
    [B("run_pipeline.py"), T(" 依序執行 12 個步驟；每個數字和圖都能從原始資料重現")]);
  fig(s, "s04_pipeline.png", FIGBOX, "分析流程：資料、品質檢查、指標、檢驗、研究問題與季節背景");
  s.addNotes(
    "整個分析是一條 Python pipeline：共用函式放在 src/youbike 套件，scripts/run_pipeline.py 依序跑資料品質、指標、分類、空間、分群、區位和季節背景，最後也產生這份簡報的圖。改一個參數，所有表和圖一起更新。\n" +
    "數字來源：scripts/run_pipeline.py。（約 45 秒）"
  );
}

// 5 指標與分類
{
  const s = newSlide("TITLE_ONLY", S2);
  head(s, "方法", "沿用台北的指標，依台中資料修改分類");
  const cw2 = (CW - 0.3) / 2;
  [["見車率", "06–24 時「可借 ≥ 1」的分鐘比例"], ["見位率", "06–24 時「可還 ≥ 1」的分鐘比例"]].forEach(([h, d], i) => {
    const x = MX + i * (cw2 + 0.3);
    card(s, x, 1.75, cw2, 1.2);
    txt(s, h, { x: x + 0.3, y: 1.92, w: 2.5, h: 0.45, fontSize: 22, bold: true, color: C.accent1 });
    txt(s, "沿用台北", { x: x + cw2 - 1.6, y: 1.95, w: 1.3, h: 0.35, fontSize: 14, color: C.accent6, align: "right" });
    txt(s, d, { x: x + 0.3, y: 2.42, w: cw2 - 0.6, h: 0.42 });
  });
  // 見車率刻度條：0.75 → 1.00
  const x0 = 1.0, x1 = 12.33, v0 = 0.75, v1 = 1.0;
  const X = (v) => x0 + (x1 - x0) * (v - v0) / (v1 - v0);
  const by = 3.95, bh = 0.6;
  txt(s, "見車率分類（見位率同理：缺位、兩頭缺）", { x: MX, y: 3.25, w: 8, h: 0.4, fontSize: 18, bold: true });
  const segs = [
    [0.75, 0.85, SEV.severe, "嚴重缺車", C.background1],
    [0.85, 0.90, SEV.mild, "輕度缺車", C.text1],
    [0.90, 0.98, SEV.normal, "正常", C.text1],
    [0.98, 1.00, SEV.idle, "閒置", C.background1],
  ];
  segs.forEach(([a, b, col, lab, tc]) => {
    s.addShape(pres.shapes.RECTANGLE, { x: X(a), y: by, w: X(b) - X(a), h: bh, fill: { color: col }, line: { color: "FFFFFF", width: 1.5 }, objectName: "scale-" + lab });
    txt(s, lab, { x: X(a), y: by, w: X(b) - X(a), h: bh, fontSize: 17, bold: true, color: tc, align: "center", valign: "middle" });
  });
  s.addShape(pres.shapes.LINE, { x: X(0.9), y: by - 0.25, w: 0, h: bh + 0.25, line: { color: C.text1, width: 1.75, dashType: "dash" }, objectName: "theta-line" });
  txt(s, "θ = 0.9（沿用台北）", { x: X(0.9) + 0.08, y: by - 0.42, w: 2.6, h: 0.32, fontSize: 15, bold: true });
  [0.75, 0.85, 0.9, 0.98, 1.0].forEach((v) => {
    txt(s, v.toFixed(2), { x: X(v) - 0.5, y: by + bh + 0.06, w: 1.0, h: 0.32, fontSize: 15, color: C.accent6, align: "center" });
  });
  txt(s, "閒置柱：見車率、見位率都 ≥ 0.98，且 P90 振幅比 < 0.5", { x: X(0.85), y: by + bh + 0.42, w: x1 - X(0.85), h: 0.35, fontSize: 15, color: C.accent6, align: "right" });
  cardText(s, MX, 5.55, cw2, 1.25, "尖峰旗標（補充欄位）", "平日 07–09、17–19 時見車率 < 0.8", { pad: 0.22, headSize: 18 });
  cardText(s, MX + cw2 + 0.3, 5.55, cw2, 1.25, "為什麼加 0.85 分級", "中位數 90.2% 就在 θ 旁；0.85 ≈ 最差 20%", { pad: 0.22, headSize: 18 });
  s.addNotes(
    "指標沿用台北專案：見車率是 06 到 24 時可借至少 1 輛的分鐘比例，見位率同理；門檻 θ = 0.9，見車率 0.9 大約等於每天有 1.8 小時沒車。\n" +
    "台中的見車率中位數 90.2% 剛好在門檻旁，門檻移一點站數就差很多，所以再用 0.85 分兩級；0.85 也接近最差 20% 的切點（P20 = 85.6%）。尖峰旗標只是補充欄位，不另設類別。\n" +
    "閒置柱要見車率、見位率都 ≥ 0.98，而且 90% 的日子車數擺盪不到柱數一半。\n" +
    "數字來源：docs/parameters.md §5–6、§12；reports/station_classification.md §3。（約 60 秒）"
  );
}

// 6 差分可信
{
  const s = newSlide("TITLE_ONLY", S2);
  head(s, "方法", "差分推估的規模可信");
  const cw3 = (CW - 2 * 0.3) / 3;
  [
    ["94.6%", "捕捉率", "推估活動量 ÷（2 × 官方月租借量），2026-09 全市"],
    ["< 0.1", "個百分點", "3 站逐分鐘重算，見車率的差異"],
    ["1.8%", "大跳動占總變動", "單分鐘 ≥ 5 輛；57% 在 7、16、17 時，多是集中借車"],
  ].forEach(([n, u, d], i) => {
    const x = MX + i * (cw3 + 0.3);
    card(s, x, 1.85, cw3, 2.95);
    txt(s, n, { x: x + 0.3, y: 2.05, w: cw3 - 0.6, h: 1.05, fontSize: 56, bold: true, color: C.accent1, valign: "bottom" });
    txt(s, u, { x: x + 0.3, y: 3.15, w: cw3 - 0.6, h: 0.45, fontSize: 20, bold: true });
    txt(s, d, { x: x + 0.3, y: 3.68, w: cw3 - 0.6, h: 1.2 });
  });
  card(s, MX, 5.15, CW, 1.2, { fill: C.text2 });
  txt(s, [
    { text: "→ 基準版用全部變化（含調度）；", options: { color: C.background1 } },
    { text: "數字一律叫「活動量下限」，不叫借車次數", options: { bold: true, color: C.background1 } },
  ], { x: MX + 0.35, y: 5.15, w: CW - 0.7, h: 1.2, fontSize: 20, valign: "middle" });
  source(s, "資料：TDX 每分鐘車位（2026-09 全市；逐分鐘重算 2026-09-02 三站）、政府資料開放平臺 88614");
  s.addNotes(
    "差分推估的規模可信：全市推估活動量是官方租借量兩倍的 94.6%（每次租借有一借一還兩次變動）。挑大站、一般站、低活動站各 1 站，用原始紀錄逐分鐘獨立重算，見車率差不到 0.1 個百分點。\n" +
    "單分鐘變動 5 輛以上的大跳動只占總變動 1.8%，而且 57% 在 7、16、17 時，比較像上學、放學、下班的集中借車，不像離峰調度，所以基準版用全部變化，扣除版只當敏感度（備用頁 B1）。\n" +
    "數字來源：reports/capture_ratio.md、reports/metrics_validation.md、reports/station_classification.md §4。（約 50 秒）"
  );
}

// =====================================================================
// 結果一：車流量合理性
// =====================================================================
// 7 缺車不缺位
{
  const s = newSlide("LEAD", S3);
  head(s, "結果一｜車流量合理性", "台中市區缺車、不缺位",
    [T("平日見車率中位 "), B("90.2%"), T("、見位率中位 "), B("99.9%"), T("；缺位 0 站、兩頭缺 1 站")]);
  fig(s, "s07_avail_hist.png", FIGBOX, "平日各站見車率分布（依缺車分級堆疊）與見位率分布");
  s.addNotes(
    "第一個結果：台中市區的問題是缺車，不是缺位。左邊是各站平日見車率，顏色是分級；右邊是見位率，幾乎都貼在 100%。\n" +
    "平日見車率中位數 90.2%，見位率中位數 99.9%；缺位 0 站、兩頭缺 1 站，見位率低於 90% 的只有 1 站。\n" +
    "數字來源：reports/station_classification.md §1。（約 45 秒）"
  );
}

// 8 門檻
{
  const s = newSlide("LEAD", S3);
  head(s, "結果一｜車流量合理性", "150 站嚴重缺車，換門檻、換月份都還在",
    [B("嚴重 150 站（17%）", SEV.severe), T("逐月、逐日、重抽都穩定；輕度 278 站約一半在門檻附近")]);
  fig(s, "s08_threshold.png", FIGBOX, "門檻 85%、90%、95% 與台北定義下的缺車站數");
  s.addNotes(
    "門檻 0.9 時缺車 427 站，但其中只有 150 站低於 0.85，報告把這 150 站當主要結論：它們每個月各自算都低於門檻、至少一半的日子低於門檻、以日為單位重抽 1,000 次的 95% 區間也整段低於門檻。\n" +
    "輕度 278 站（含兩頭缺 1 站）約一半在門檻附近擺盪，只當觀察。換成台北「可借 ≤ 1 就算沒車」的定義會到 775 站（備用頁 B5）。\n" +
    "數字來源：reports/station_classification.md §3.2、§3.4；data/processed/threshold_sensitivity.csv。（約 50 秒）"
  );
}

// 9 時段
{
  const s = newSlide("LEAD", S3);
  head(s, "結果一｜車流量合理性", "缺車集中在上學上班時段",
    [T("平日 8 時最缺（"), B("84.7%"), T("）、17 時次之（"), B("86.2%"), T("）；另有 79 站只在尖峰缺車")]);
  fig(s, "s09_hourly.png", FIGBOX, "全市平日與假日每小時見車率，標出尖峰時段");
  s.addNotes(
    "全市平日見車率在 8 時最低（84.7%），17 時次之（86.2%），正好是上學、上班和下班時段；假日的曲線平很多。\n" +
    "缺車 427 站中有 277 站到假日恢復正常，是通勤型的缺車。另外有 79 站全日平均正常，但尖峰見車率低於 0.8，全日平均會把它們蓋掉。\n" +
    "數字來源：reports/report_data.js（hourly）、reports/station_classification.md §3.3、§5。（約 50 秒）"
  );
}

// 10 三區七成
{
  const s = newSlide("LEAD", S3);
  head(s, "結果一｜車流量合理性", "北屯、西屯、南區占缺車站的七成",
    [T("三區合計 "), B("298 站"), T("，占缺車站 428 站的 "), B("70%"), T("；嚴重 150 站中 "), B("110 站", SEV.severe), T("在這三區")]);
  const m = pngSize(path.join(FIG, "s10_map.png")), d = pngSize(path.join(FIG, "s10_district.png"));
  const arM = m.w / m.h, arD = d.w / d.h, gap = 0.3;
  const h = Math.min(FIGBOX.h, (CW - gap) / (arM + arD));
  const x = MX + (CW - (h * (arM + arD) + gap)) / 2;
  fig(s, "s10_map.png", { x, y: FIGBOX.y, w: h * arM, h }, "原市區 8 區站點平日分類地圖與捷運綠線", "left");
  fig(s, "s10_district.png", { x: x + h * arM + gap, y: FIGBOX.y, w: h * arD, h }, "各行政區缺車站數與全部站數", "left");
  s.addNotes(
    "缺車站集中在北屯 117、西屯 114、南區 67 站（南區含兩頭缺 1 站），合計 298 站，占缺車站 428 站（含兩頭缺）的 70%；嚴重 150 站中有 110 站在這三區（北屯 38、西屯 49、南區 23）。南屯的缺車比例最低。\n" +
    "數字來源：reports/station_classification.md §2、§6。（約 55 秒）"
  );
}

// 11 閒置減柱
{
  const s = newSlide("LEAD", S3);
  head(s, "結果一｜車流量合理性", "少數閒置站可以移撥柱數",
    [T("平日、假日都閒置的 9 站中，"), B("4 站", SEV.idle), T("最滿時也用不到 5 柱以上")]);
  const rows = [
    tableHead(["站名", "行政區", "柱數", "最多在站車", "建議柱數", "可減"], { align: "center", fontSize: 16 }),
    ["進業公園(東英十五街)", "東區", "50", "29", "31", "−19"],
    ["東英停車場(一心街)", "東區", "47", "27", "29", "−18"],
    ["樂利公園", "東區", "32", "21", "23", "−9"],
    ["寶山里活動中心(西側)", "南屯區", "26", "16", "18", "−8"],
  ].map((r, i) => i === 0 ? r : r.map((c, j) => ({ text: c, options: { align: j === 0 ? "left" : "center" } })));
  rows.push(["合計", "", "155", "", "101", "−54"].map((c, j) => ({ text: c, options: { bold: true, align: j === 0 ? "left" : "center", fill: { color: C.background2 } } })));
  s.addTable(rows, Object.assign({}, TBL, { x: MX, y: 2.3, w: 8.0, colW: [2.75, 1.0, 0.8, 1.45, 1.25, 0.75], rowH: 0.56 }));
  txt(s, "建議柱數 = 期間內最多同時在站車數 + 2（只用觀測值）", { x: MX, y: 5.85, w: 8.0, h: 0.4, fontSize: 16, color: C.accent6 });
  const rx = MX + 8.0 + 0.5, rw = CW - 8.5;
  stat(s, rx, 2.2, rw, "54 柱", "4 站可移撥到附近缺車站", { color: SEV.idle, numSize: 54 });
  stat(s, rx, 4.2, rw, "2.5%", "回測：改成建議柱數後的滿站日（不改柱數 0.4%）", { numSize: 54, labelH: 0.9 });
  source(s, "資料：TDX 每分鐘車位，2026-09～11；回測以 11 月以前計算、11 月起驗證（243 站日）");
  s.addNotes(
    "反過來，有少數站柱太多。平日和假日都是閒置柱的有 9 站，其中 4 站照現在的配車，最滿的時候也用不到 5 柱以上，合計 54 柱，可以移到附近的嚴重缺車站。另外 5 站最滿時幾乎用滿，不建議減。\n" +
    "建議柱數 = 觀測到的最多在站車數 + 2，不需要流量推估。回測：用 11 月以前的資料算、11 月起驗證，改柱後會滿站的日子 2.5%（不改柱數本來就有 0.4%）。台北的擺盪式算法可減 109 柱，只當上限（備用頁 B8）。\n" +
    "數字來源：reports/station_classification.md §3.5、§3.6。（約 45 秒）"
  );
}

// =====================================================================
// 結果二：站點特性
// =====================================================================
// 12 服務缺口
{
  const s = newSlide("LEAD", S4);
  head(s, "結果二｜站點特性", "站點很密，但仍有約 5.6 萬人走不到站",
    [T("缺口最大的里："), B("西屯永安里、南屯文山里、北屯軍功里", GAP)]);
  const r = fig(s, "s12_gap_map.png", { x: MX, y: FIGBOX.y, w: 7.8, h: FIGBOX.h }, "100 公尺網格服務缺口地圖，標出缺口人口最多的 3 個里", "left");
  const rx = r.x + r.w + 0.5, rw = MX + CW - rx;
  stat(s, rx, 2.05, rw, "182 m", "最近鄰站距離中位數；90.3% 的站 300 m 內有替代站", { numSize: 46, numH: 0.8, labelH: 0.75 });
  stat(s, rx, 3.72, rw, "90.5%", "人口住在站 300 m 內（500 m 內 95.4%）", { numSize: 46, numH: 0.8, labelH: 0.75 });
  stat(s, rx, 5.39, rw, "5.6 萬人", "距最近站超過 500 m", { numSize: 46, numH: 0.8, labelH: 0.5, color: GAP });
  s.addNotes(
    "第二部分看站點特性。站點很密：最近鄰站距離中位數 182 公尺，90.3% 的站 300 公尺內有替代站，90.5% 的人口住在站 300 公尺內、500 公尺內 95.4%。\n" +
    "但用 100 公尺網格算，距最近站超過 500 公尺的約 5.6 萬人（55,955 人），缺口最大的是西屯永安里、南屯文山里、北屯軍功里。人口是按里平均分配，里內分布不均時會有誤差。\n" +
    "數字來源：reports/spatial_analysis.md。（約 45 秒）"
  );
}

// 13 四種節奏
{
  const s = newSlide("LEAD", S4);
  head(s, "結果二｜站點特性", "站點有四種一日節奏",
    [T("以平日每小時淨流量分群（k = 4）；重抽 ARI "), B("0.83"), T("，學校型用站名驗證")]);
  fig(s, "s13_clusters.png", FIGBOX, "四群站點平日每小時淨流量：群平均與中間 50% 的站");
  s.addNotes(
    "用平日每小時淨流量曲線做 KMeans 分群，k = 4：住宅型（7 時出、17 時進）349 站、住宅型（早出為主）204 站、學校型（7 時進、16 時出）158 站、就業型（8 時進、17 時出）129 站。\n" +
    "有放回重抽 50 次，ARI 中位 0.83，分群穩定。學校型用站名驗證：站名有國中、高中的 42 站裡有 38 站在學校型。\n" +
    "數字來源：reports/temporal_clusters.md §1、§2、§2.1。（約 55 秒）"
  );
}

// 14 群 × 缺車
{
  const s = newSlide("LEAD", S4);
  head(s, "結果二｜站點特性", "嚴重缺車大多是住宅型站",
    [T("嚴重 150 站中 "), B("113 站（75%）", SEV.severe), T("是兩種住宅型；描述性交叉表，不代表因果")]);
  fig(s, "s14_cluster_severity.png", FIGBOX, "各群缺車分級比例與尖峰缺車旗標比例");
  s.addNotes(
    "把分群和缺車分級交叉：嚴重缺車 150 站中 113 站（75%）是兩種住宅型。「住宅型（早出為主）」嚴重比例最高 25.5%，另一種住宅型 17.5%；學校型 12.0%、就業型 14.0%。\n" +
    "學校型的嚴重比例不高，但尖峰缺車旗標比例最高（55%），問題集中在上下學時段。這是描述性的交叉表，不代表住宅型造成缺車。\n" +
    "數字來源：reports/temporal_clusters.md §4、data/processed/cluster_severity.csv。（約 45 秒）"
  );
}

// 15 區位 SEM
{
  const s = newSlide("LEAD", S4);
  head(s, "結果二｜站點特性", "人口越密、鄰站越多，見車率越低",
    [T("空間誤差模型；只列 9、10、11 月"), B("每月都顯著且同號"), T("的變數（實心點）")]);
  const r = fig(s, "s15_sem.png", { x: MX, y: FIGBOX.y, w: 9.6, h: FIGBOX.h }, "空間誤差模型係數：見車率與每柱活動量下限", "left");
  const cx = r.x + r.w + 0.35, cw = MX + CW - cx;
  card(s, cx, FIGBOX.y + 0.3, cw, 3.4, { name: "causal-note" });
  txt(s, "相關，\n不是因果", { x: cx + 0.25, y: FIGBOX.y + 0.55, w: cw - 0.5, h: 1.1, fontSize: 24, bold: true, color: C.accent2 });
  txt(s, "高需求的地方可能本來就多設站、多配車", { x: cx + 0.25, y: FIGBOX.y + 1.75, w: cw - 0.5, h: 1.7 });
  s.addNotes(
    "用空間誤差模型看區位，所有變數標準化，空間權重是 8 個最近鄰站；只列 9、10、11 月每月各自估計都顯著、方向一致的變數。\n" +
    "見車率和人口密度、鄰站數負相關，和柱數正相關；每柱活動量在離捷運越近、公車站越多、人口越密時越高；捷運日運量不顯著。\n" +
    "這是相關不是因果：高需求的地方可能本來就多設站。模型選擇理由在備用頁 B4。\n" +
    "數字來源：reports/location_analysis.md §3、§3.1；data/processed/location_coef.csv。（約 60 秒）"
  );
}

// =====================================================================
// 收尾
// =====================================================================
// 16 季節代表性
{
  const s = newSlide("LEAD", S5);
  head(s, "背景｜季節代表性", "9–11 月可以代表一整年",
    [T("固定 743 站：9–11 月 "), B("89.1%"), T("、全年 "), B("88.4%"), T("；冬季比 9–11 月低 2.4～7.7 個百分點")]);
  fig(s, "s16_seasonal.png", FIGBOX, "固定樣本 12 個月見車率，以及嚴重缺車站在其他月份仍低於 90% 的比例");
  s.addNotes(
    "最後確認 9–11 月能不能代表全年：用 12 個月都有資料的 743 站，9–11 月平均見車率 89.1%，全年 88.4%。\n" +
    "嚴重缺車名單在 11 月到 5 月有 91–99% 仍低於 90%；冬季 12–3 月整體低 2.4 到 7.7 個百分點，夏季反而比較高，但原因分不出來，只當背景。\n" +
    "數字來源：reports/sparse_trend.md §3、data/processed/monthly_representativeness.csv。（約 40 秒）"
  );
}

// 17 建議
{
  const s = newSlide("LEAD", S5);
  head(s, "建議", "建議：先補車，再調柱，並公開調度紀錄",
    [T("依證據強度排序：①–③ 來自穩健結果，④–⑤ 需再評估，⑥ 補足資料限制")]);
  const items = [
    ["嚴重缺車站優先加車", "150 站；北屯、西屯、南區，住宅型為主"],
    ["尖峰前補車", "79 站全日正常，只在 7 時、17 時前後缺車"],
    ["閒置柱移撥", "4 站 54 柱，移到附近嚴重缺車站"],
    ["服務缺口評估增站", "西屯永安里、南屯文山里、北屯軍功里"],
    ["冬季加強配車", "12–3 月見車率低 2.4～7.7 個百分點"],
    ["公開調度與借還紀錄", "才能估 06:00 該配多少車與起訖（OD）"],
  ];
  const cw3 = (CW - 2 * 0.3) / 3, ch = 2.15;
  items.forEach(([h, d], i) => {
    const x = MX + (i % 3) * (cw3 + 0.3), y = 2.2 + Math.floor(i / 3) * (ch + 0.3);
    const strong = i < 3;
    card(s, x, y, cw3, ch);
    s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: y + 0.25, w: 0.55, h: 0.55, fill: { color: strong ? C.accent1 : C.accent6 }, objectName: `rec-${i + 1}-badge` });
    txt(s, String(i + 1), { x: x + 0.25, y: y + 0.25, w: 0.55, h: 0.55, fontSize: 20, bold: true, color: C.background1, align: "center", valign: "middle" });
    txt(s, h, { x: x + 0.95, y: y + 0.25, w: cw3 - 1.15, h: 0.55, fontSize: 20, bold: true, color: strong ? C.accent1 : C.text1, valign: "middle" });
    txt(s, d, { x: x + 0.25, y: y + 1.0, w: cw3 - 0.5, h: ch - 1.15 });
  });
  s.addNotes(
    "建議依證據強度排序。前三項直接來自穩健結果：嚴重缺車 150 站優先提高配車；79 站在 7 時、17 時尖峰前補車；4 站 54 柱移撥到附近嚴重缺車站。\n" +
    "第四、五項需要再評估：服務缺口里評估增站；冬季見車率較低，可以加強配車，但原因還不清楚。\n" +
    "最後，公開調度紀錄或站別借還量，才能估 06:00 該配多少車、算起訖（OD）。\n" +
    "數字來源：第 7–16 張。（約 60 秒）"
  );
}

// 18 結論與限制
{
  const s = newSlide("CLOSING", S5);
  head(s, "結論與限制", "台中市區缺車不缺位，問題集中在少數區域與時段");
  const lw = 7.35, rx = MX + lw + 0.3, rw = CW - lw - 0.3;
  card(s, MX, 1.85, lw, 3.5, { fill: C.background1, transparency: 90, name: "conclusion-card" });
  txt(s, [
    { text: "結論", options: { bold: true, fontSize: 22, color: C.accent5, breakLine: true, paraSpaceAfter: 8 } },
    { text: "RQ1　", options: { bold: true, color: C.accent5 } },
    { text: "缺車、不缺位；嚴重缺車 150 站集中在北屯、西屯、南區與上學上班時段；4 站 54 柱可移撥。", options: { color: C.background1, breakLine: true, paraSpaceAfter: 12 } },
    { text: "RQ2　", options: { bold: true, color: C.accent5 } },
    { text: "站點密，但約 5.6 萬人走不到站；四種一日節奏，嚴重缺車多是住宅型；見車率和人口密度、鄰站數負相關。", options: { color: C.background1 } },
  ], { x: MX + 0.35, y: 2.1, w: lw - 0.7, h: 3.1, fontSize: 20 });
  card(s, rx, 1.85, rw, 3.5, { fill: C.background1, transparency: 90, name: "limits-card" });
  const lim = ["流量是下限，且含調度", "空站時的需求看不到", "只有秋季 3 個月（已檢查全年代表性）", "區位是相關，不是因果"];
  txt(s, [{ text: "限制", options: { bold: true, fontSize: 22, color: C.accent5, breakLine: true, paraSpaceAfter: 8 } }]
    .concat(lim.map((t, i) => ({ text: t, options: { color: C.background1, bullet: { indent: 18 }, breakLine: i < lim.length - 1, paraSpaceAfter: 8 } }))),
    { x: rx + 0.35, y: 2.1, w: rw - 0.6, h: 3.1, fontSize: 20 });
  txt(s, "謝謝，歡迎提問", { x: MX, y: 5.85, w: CW, h: 0.6, fontSize: 28, bold: true, color: C.background1 });
  s.addNotes(
    "總結：RQ1，台中市區缺車不缺位，嚴重缺車 150 站集中在北屯、西屯、南區和上學上班時段，少數閒置站可移撥 54 柱。RQ2，站點很密但約 5.6 萬人走不到站；站點有四種一日節奏，嚴重缺車多是住宅型；見車率和人口密度、鄰站數負相關，但這是相關不是因果。\n" +
    "限制：流量只是下限而且含調度、空站時的需求看不到、只有秋季 3 個月（已用全年資料檢查代表性）、區位模型是相關。謝謝，歡迎提問。\n" +
    (CFG.qaLink ? "問答時可開 HTML 互動報告展示地圖：" + CFG.qaLink : "") + "（約 60 秒）"
  );
}

// =====================================================================
// 問答備用 B1–B9
// =====================================================================
function backup(n, t) {
  const s = newSlide("TITLE_ONLY", S6);
  head(s, `問答備用 B${n}`, t);
  return s;
}

// B1
{
  const s = backup(1, "不扣調度：大跳動多半是集中借車");
  cardText(s, MX, 1.85, 5.6, 3.6, "大跳動（單分鐘 ≥ 5 輛）", [
    "只占總變動 1.8%",
    "57% 在 7、16、17 時（上學、放學、下班）",
    "前 10 站占 34%，多是學校與捷運站",
    "扣掉集中借車、留下零星還車，累積淨流量會單向漂移，振幅被灌大",
  ], { bullets: true, paraSpace: 10 });
  const rows = [
    tableHead(["版本", "振幅比中位", "振幅比 > 1 站數"]),
    ["基準：全部變化", "0.634", "2"],
    ["扣除大跳動", "0.629", "33"],
    ["再扣連續同向段", "0.632", "101"],
  ].map((r, i) => i === 0 ? r : r.map((c, j) => ({ text: c, options: { align: j === 0 ? "left" : "center", bold: i === 1 } })));
  s.addTable(rows, Object.assign({}, TBL, { x: 6.55, y: 1.95, w: 6.18, colW: [2.55, 1.5, 2.13], rowH: 0.6, fontSize: 16 }));
  txt(s, "振幅比 = 觀測到的車數擺盪 ÷ 柱數（平日、可判讀站）", { x: 6.55, y: 4.55, w: 6.18, h: 0.4, fontSize: 15, color: C.accent6 });
  source(s, "資料：TDX 每分鐘車位，2026-09～11 平日 57 天");
  s.addNotes("基準版用全部變化：扣掉大跳動反而讓振幅比 > 1 的站從 2 站變成 33 站、101 站，因為只扣掉集中借車、留下零星還車。調度量包含在活動量裡，分不出來，但大跳動只占 1.8%。\n數字來源：reports/station_classification.md §4。");
}

// B2
{
  const s = backup(2, "0.85 分級：嚴重組每種檢查都穩定");
  const rows = [
    tableHead(["分組", "站數", "每月都 < 0.9", "至少一半日子 < 0.9", "重抽區間確定 < 0.9"], { align: "center" }),
    ["嚴重（< 0.85）", "150", "146", "150", "150"],
    ["輕度（0.85–0.9）", "278", "155", "216", "150"],
    ["≥ 0.9", "458", "0", "3", "0"],
  ].map((r, i) => i === 0 ? r : r.map((c, j) => ({ text: c, options: { align: j === 0 ? "left" : "center", bold: i === 1, color: i === 1 ? SEV.severe : C.text1 } })));
  s.addTable(rows, Object.assign({}, TBL, { x: MX, y: 1.95, w: CW, colW: [3.0, 1.6, 2.3, 2.6, 2.633], rowH: 0.62 }));
  cardText(s, MX, 4.75, CW, 1.75, "為什麼是 0.85", [
    "見車率中位數 90.2% 就在 θ 旁，85%–95% 之間有 569 站（64%），單一門檻太敏感",
    "0.85 接近最差 20% 的切點（P20 = 85.6%）：嚴重組同時符合絕對與相對標準",
  ], { bullets: true });
  source(s, "重抽：每站以日為單位重抽 1,000 次（seed 0），取 95% 區間；資料：TDX 每分鐘車位，2026-09～11 平日");
  s.addNotes("嚴重組 150 站在三種檢查下幾乎都低於 0.9；輕度組約一半在門檻附近擺盪（重抽區間跨過門檻 128 站），所以只列為觀察。\n數字來源：reports/station_classification.md §3.1、§3.2。");
}

// B3
{
  const s = backup(3, "k = 4：再多切一群就不穩定");
  const rows = [
    tableHead(["k", "silhouette", "重抽 ARI 中位", "ARI P10"], { align: "center" }),
    ["3", "0.173", "0.87", "0.59"],
    ["4", "0.161", "0.83", "0.65"],
    ["5", "0.123", "0.51", "0.41"],
    ["6", "0.117", "0.48", "0.40"],
  ].map((r, i) => i === 0 ? r : r.map((c) => ({ text: c, options: { align: "center", bold: i === 2, fill: i === 2 ? { color: C.background2 } : undefined } })));
  s.addTable(rows, Object.assign({}, TBL, { x: MX, y: 1.95, w: 6.0, colW: [1.0, 1.6, 1.9, 1.5], rowH: 0.6 }));
  cardText(s, 7.0, 1.85, CW - 6.4, 3.2, "選 k = 4 的理由", [
    "k = 3 會把學校型、就業型併成一群；兩群的國高中站名比例差很多",
    "k = 5 的重抽 ARI 掉到 0.51，多切出來的群不穩",
    "silhouette 都 ≤ 0.17：時間型態是連續光譜，分群只當「典型型態」描述",
  ], { bullets: true, paraSpace: 10 });
  source(s, "重抽：站點有放回重抽 50 次，各自分群後和全樣本結果比 ARI（1 = 完全一致）");
  s.addNotes("silhouette 偏低代表站點時間型態是連續的，邊界站的歸屬不宜過度解讀；但 k = 4 的重抽穩定度高，而且學校型、就業型分開有實際意義。\n數字來源：reports/temporal_clusters.md §1。");
}

// B4
{
  const s = backup(4, "空間誤差模型：檢定與 AIC 都指向 SEM");
  const rows = [
    tableHead(["指標", "穩健 LM-error", "穩健 LM-lag", "AIC：OLS", "AIC：SEM", "AIC：SLM", "殘差 Moran's I"], { align: "center", fontSize: 15 }),
    ["見車率", "90.3***", "0.3", "2427", "2001", "2020", "0.48 → −0.02"],
    ["活動量／柱", "33.2***", "0.1", "2357", "2168", "2214", "0.25 → −0.02"],
    ["振幅比", "64.1***", "6.9**", "2339", "2190", "2231", "0.24 → −0.02"],
  ].map((r, i) => i === 0 ? r : r.map((c, j) => ({ text: c, options: { align: j === 0 ? "left" : "center", bold: j === 4 } })));
  s.addTable(rows, Object.assign({}, TBL, { x: MX, y: 1.95, w: CW, colW: [1.7, 1.85, 1.65, 1.45, 1.45, 1.45, 2.583], rowH: 0.62 }));
  cardText(s, MX, 4.75, CW, 1.75, "解讀", [
    "鄰近站殘差相似，是沒觀測到的區域因素（商圈、地形、營運區），不是鄰站互相影響 → 用 SEM、不用 SLM",
    "OLS 會低估距捷運和每柱活動量的關係（−0.11 → −0.43）",
  ], { bullets: true });
  source(s, "殘差 Moran's I：OLS → SEM；空間權重：8 個最近鄰站、列標準化；*** p < 0.001、** p < 0.01");
  s.addNotes("OLS 殘差有明顯空間自相關（Moran's I 0.24–0.48），標準誤會偏樂觀。穩健 LM-error 都顯著、穩健 LM-lag 不顯著或較弱，AIC 也是 SEM 最低；SEM 的殘差 Moran's I 接近 0。程式用 numpy／scipy 自己實作（src/youbike/spatial_reg.py）。\n數字來源：reports/location_analysis.md §3、§3.2。");
}

// B5
{
  const s = backup(5, "台北定義（可借 ≤ 1 算無車）下缺車 775 站");
  const rows = [
    tableHead(["定義", "θ = 0.85", "θ = 0.9", "θ = 0.95"], { align: "center" }),
    ["可借 ≥ 1 算有車（本報告）", "150", "427", "715"],
    ["可借 ≤ 1 算無車（台北定義）", "649", "775", "802"],
  ].map((r, i) => i === 0 ? r : r.map((c, j) => ({ text: c, options: { align: j === 0 ? "left" : "center", bold: j === 2 } })));
  s.addTable(rows, Object.assign({}, TBL, { x: MX, y: 1.95, w: 9.0, colW: [4.2, 1.6, 1.6, 1.6], rowH: 0.62 }));
  cardText(s, MX, 4.2, CW, 1.35, "為什麼以「可借 ≥ 1」為主", [
    "台北定義較嚴格（只剩 1 輛也算沒車），缺車站數明顯增加；報告以可借 ≥ 1 為主、台北定義為輔",
  ]);
  source(s, "缺車站數（平日，可判讀 886 站）；資料：TDX 每分鐘車位，2026-09～11");
  s.addNotes("不論哪種定義，嚴重缺車的站都在裡面；台北定義只是讓門檻附近的站更多被算進來。\n數字來源：reports/station_classification.md §3.4、data/processed/threshold_sensitivity.csv。");
}

// B6
{
  const s = backup(6, "資料清理：排除 29 站與 5 天");
  const rows = [
    tableHead(["排除原因", "站數"], { align: "center" }),
    ["停止營運比例高（營運中 < 90%）", "12"],
    ["柱數疑似變動（可借＋可還 日最大值差 ≥ 5）", "9"],
    ["有效天數不足（< 80%）", "8"],
  ].map((r, i) => i === 0 ? r : r.map((c, j) => ({ text: c, options: { align: j === 0 ? "left" : "center" } })));
  rows.push(["合計（快照 915 站 → 可分析 886 站）", "29"].map((c, j) => ({ text: c, options: { bold: true, align: j === 0 ? "left" : "center", fill: { color: C.background2 } } })));
  s.addTable(rows, Object.assign({}, TBL, { x: MX, y: 1.95, w: 6.9, colW: [5.9, 1.0], rowH: 0.6 }));
  cardText(s, 7.8, 1.85, CW - 7.2, 3.6, "排除的日子", [
    "全市停駛：10-23、10-24",
    "TDX 資料缺漏：11-18、11-19、11-25",
    "10-14 重複紀錄去重",
    "有效日：06–24 時 5 分鐘格覆蓋 ≥ 90%，最長空檔 ≤ 60 分",
  ], { bullets: true, paraSpace: 10 });
  source(s, "資料：TDX 每分鐘車位，2026-09-01～11-30（91 天，納入 86 天）");
  s.addNotes("全市停駛日所有站都回報停止營運；資料缺漏日是 TDX 整段沒回傳，留著會漏掉早上尖峰，使見車率偏高。10-23、10-24 停駛原因（颱風）的公告還要核對。\n數字來源：reports/data_quality.md §2–3。");
}

// B7
{
  const s = backup(7, "和台北的做法：沿用、修改、不採用");
  const cw3 = (CW - 2 * 0.3) / 3;
  [
    ["沿用", C.accent1, ["見車率、見位率", "門檻 θ = 0.9", "計算時段 06–24 時"]],
    ["修改", C.accent1, ["嚴重／輕度兩級（0.85）", "尖峰旗標", "兩頭缺", "閒置柱改用 ≥ 0.98 與振幅比"]],
    ["不採用", C.accent2, ["06:00 車數模擬", "16:00 第二次調度", "以振幅當理想柱數", "理由：沒有交易與調度紀錄"]],
  ].forEach(([h, col, items], i) => {
    cardText(s, MX + i * (cw3 + 0.3), 1.85, cw3, 3.2, h, items, { bullets: true, headColor: col, headSize: 22, paraSpace: 10 });
  });
  source(s, "台北：臺北市資訊局 YouBike-Optimization（Apache 2.0）");
  s.addNotes("台中沒有逐筆交易，也沒有調度紀錄，所以台北專案裡需要交易或調度的部分（06:00 車數、16:00 調度、交易振幅當理想柱數、交易分群）都不採用或改寫。\n數字來源：docs/parameters.md §12。");
}

// B8
{
  const s = backup(8, "建議柱數：觀測式為主，擺盪式只當上限");
  const cw2 = (CW - 0.3) / 2;
  cardText(s, MX, 1.85, cw2, 2.9, "觀測式（採用）", [
    "建議柱數 = 期間內最多在站車數 + 2",
    "只看平日、假日都閒置的站",
    "4 站可減 54 柱",
    "回測滿站日 2.5%（不改柱數 0.4%）",
  ], { bullets: true, headSize: 22, paraSpace: 10, headColor: SEV.idle });
  cardText(s, MX + cw2 + 0.3, 1.85, cw2, 2.9, "擺盪式（台北，只當上限）", [
    "建議柱數 = 各日振幅最大值",
    "8 站可減 109 柱",
    "回測滿站日 30.9%",
    "要同時把 06:00 車數調低才成立",
  ], { bullets: true, headSize: 22, paraSpace: 10, headColor: C.accent6 });
  source(s, "回測：以 2026-11-01 以前的日子計算建議柱數，11-01 起驗證（243 站日）");
  s.addNotes("觀測式的意思是「照現在的配車，最滿的時候也用不到的柱」，只用觀測值，不需要流量推估。擺盪式要假設 06:00 的車數能跟著調整，台中沒有調度紀錄可以校正，所以只當上限。\n數字來源：reports/station_classification.md §3.6。");
}

// B9
{
  const s = backup(9, "資料來源與參考文獻");
  const cw2 = (CW - 0.3) / 2;
  cardText(s, MX, 1.85, cw2, 3.9, "資料", [
    "TDX 運輸資料流通服務：公共自行車每分鐘車位",
    "政府資料開放平臺 88614：臺中市公共自行車租借統計",
    "臺中市政府開放資料：站點",
    "內政部：村里界與村里人口",
    "臺中捷運運量；行政院人事行政總處辦公日曆",
  ], { bullets: true, bodySize: 17, paraSpace: 8 });
  cardText(s, MX + cw2 + 0.3, 1.85, cw2, 3.9, "方法參考", [
    "臺北市資訊局 YouBike-Optimization（Apache 2.0）",
    "Froehlich et al. (2009)",
    "Kaltenbrunner et al. (2010)",
    "O'Brien et al. (2014)",
    "Faghih-Imani et al. (2014)",
    "Anselin (1988)",
  ], { bullets: true, bodySize: 17, paraSpace: 8 });
  s.addNotes("學術文獻的完整書目（作者、題目、期刊、頁碼）引用前要逐一核對，目前只列作者與年份。");
}

// ---------- 輸出＋佈景主題 ----------
async function patchTheme(file) {
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const name = "ppt/theme/theme1.xml";
  let xml = await zip.file(name).async("string");
  const c = THEME.colors;
  const slot = (k) => `<a:${k}><a:srgbClr val="${c[k]}"/></a:${k}>`;
  const scheme = `<a:clrScheme name="${THEME.name}">${["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"].map(slot).join("")}</a:clrScheme>`;
  xml = xml.replace(/<a:clrScheme\b[\s\S]*?<\/a:clrScheme>/, scheme);
  xml = xml.replace(/(<a:(?:theme|fontScheme)\b[^>]*?\bname=")[^"]*"/g, (_, h) => `${h}${THEME.name}"`);
  // 東亞字型：pptxgenjs 只寫 latin，中文會落到系統預設（Windows 是新細明體），這裡補上
  xml = xml.replace(/<a:ea typeface="[^"]*"\/>/g, `<a:ea typeface="${FONT}"/>`);
  xml = xml.replace(/<a:font script="Hant" typeface="[^"]*"\/>/g, `<a:font script="Hant" typeface="${FONT_HANT}"/>`);
  zip.file(name, xml);
  // 重新打包時不寫資料夾項目（有資料夾項目的檔案，經雲端（OneDrive 等）開檔或共同編輯會失敗）
  const out = new JSZip();
  for (const k of Object.keys(zip.files)) {
    if (zip.files[k].dir) continue;
    out.file(k, await zip.files[k].async("nodebuffer"), { createFolders: false });
  }
  const buf = await out.generateAsync({ type: "nodebuffer", compression: "DEFLATE" });
  fs.writeFileSync(file, buf);
}

(async () => {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  await pres.writeFile({ fileName: OUT });
  await patchTheme(OUT);
  console.log("wrote", path.relative(ROOT, OUT));
  // 有 slides.local.json 時，另開一個 process 產生含報告人的版本（pptxgenjs 會改動選項物件，不在同一個 process 重建）
  if (!IS_LOCAL && fs.existsSync(LOCAL_CFG)) {
    require("child_process").execFileSync(process.execPath, [__filename, "--local"], { stdio: "inherit", env: process.env });
  }
})();
