const $ = (selector, root = document) => root.querySelector(selector);

const STATUS_TEXT = {
  queued: "排队中",
  running: "生成中",
  completed: "已完成",
  failed: "制作失败",
  cancelled: "已取消",
};

const ASPECT_LABELS = {
  "16:9": "横版 16:9",
  "9:16": "竖版 9:16",
};

const RESOLUTION_LABELS = {
  "480p": "480P",
  "720p": "720P",
  "1080p": "1080P",
};

const STAGES = [
  { key: "creating_session", label: "创建会话" },
  { key: "preparing_material", label: "准备材料" },
  { key: "awaiting_confirm", label: "确认 Prompt" },
  { key: "submitting", label: "提交制作" },
  { key: "generating", label: "视频生成" },
  { key: "downloading", label: "下载成片" },
];

const EVENT_META = {
  message: { icon: "AI", label: "Agent" },
  tool: { icon: "TL", label: "工具调用" },
  tool_result: { icon: "RT", label: "工具返回" },
  system: { icon: "SYS", label: "系统" },
  user: { icon: "YOU", label: "你的补充" },
  result: { icon: "OK", label: "结果" },
  error: { icon: "!", label: "错误" },
};

const FALLBACK_META = {
  domains: [
    {
      value: "sap",
      label: "SAP 软件",
      default_topic: "GENERAL",
      title_hint: "例如：采购订单创建（ME21N）标准流程",
      prompt_hint: "例如：以采购订单创建为例，重点讲清 ME21N 的字段填写顺序、校验规则和常见报错。",
      presets: [
        { label: "采购订单 ME21N", text: "以采购订单创建为例，重点讲清 ME21N 的字段填写顺序、供应商与物料主数据校验、保存后的单据状态，以及常见报错的处理方式。" },
        { label: "成本中心月结", text: "讲清成本中心月结的完整步骤：费用归集、分摊分配、差异分析，以及月结前需要检查的关键数据。" },
        { label: "销售到收款", text: "从销售订单 VA01 到交货 VL01N 再到开票 VF01，完整演示销售到收款流程，说明每一步的单据流转和状态变化。" },
      ],
      topics: [
        { value: "GENERAL", label: "SAP 跨模块端到端业务流程" },
        { value: "FI", label: "FI 财务会计" },
        { value: "CO", label: "CO 管理会计" },
        { value: "MM", label: "MM 物料管理" },
        { value: "SD", label: "SD 销售与分销" },
        { value: "PP", label: "PP 生产计划" },
        { value: "HCM", label: "HCM 人力资源" },
        { value: "ABAP", label: "ABAP 开发" },
        { value: "BASIS", label: "BASIS 运维" },
      ],
    },
    {
      value: "vehicle",
      label: "汽车操作",
      default_topic: "GENERAL",
      title_hint: "例如：新能源车充电操作与异常处理",
      prompt_hint: "例如：以家用新能源车为例，讲清充电前准备、充电枪连接、充电中状态查看与异常处理。",
      presets: [
        { label: "充电操作", text: "以家用新能源车为例，讲清充电前准备、充电枪连接、充电中状态查看，以及充电异常的排查与处理。" },
        { label: "仪表警示灯", text: "讲清仪表盘常见警示灯的含义与处理方式：从指示灯颜色分级讲到典型故障灯亮起后的应对步骤。" },
        { label: "自适应巡航", text: "演示自适应巡航的开启条件、设定车速与跟车距离、临时接管和退出方式，并说明使用中的安全注意事项。" },
      ],
      topics: [
        { value: "GENERAL", label: "汽车全场景操作" },
        { value: "DRIVE", label: "启动与基础驾驶" },
        { value: "CHARGE", label: "充电与续航管理" },
        { value: "COCKPIT", label: "车机与智能座舱" },
        { value: "ADAS", label: "智能驾驶辅助" },
        { value: "SERVICE", label: "保养与故障处理" },
      ],
    },
    {
      value: "medical",
      label: "医疗器械",
      default_topic: "GENERAL",
      title_hint: "例如：监护仪开机自检与日常维护",
      prompt_hint: "例如：从开机自检讲起，说明自检项目、指示灯判读和异常处理。",
      presets: [
        { label: "开机自检", text: "从设备开机讲起，说明自检项目、指示灯状态判读、耗材/附件检查，以及自检不通过时的处理方式。" },
        { label: "标准操作", text: "按真实临床使用顺序演示设备标准操作流程：患者/样本准备、参数选择、执行操作、结果确认与关机。" },
        { label: "日常维护", text: "讲清设备的日常清洁、消毒、易耗件更换与周期保养要点，并强调操作中的感染控制与安全规范。" },
      ],
      topics: [
        { value: "GENERAL", label: "设备全流程操作" },
        { value: "STARTUP", label: "开机自检与准备" },
        { value: "OPERATION", label: "标准操作流程" },
        { value: "PARAM", label: "参数设置与调整" },
        { value: "MAINT", label: "清洁与日常维护" },
        { value: "TROUBLE", label: "故障处理与安全" },
      ],
    },
    {
      value: "fire",
      label: "消防设备",
      default_topic: "GENERAL",
      title_hint: "例如：手提式灭火器检查与使用",
      prompt_hint: "例如：演示干粉灭火器的检查与使用要领，说明适用火灾类型和安全距离。",
      presets: [
        { label: "灭火器使用", text: "演示手提式干粉灭火器的检查与使用：提、拔、握、压的操作要领，适用火灾类型与安全距离。" },
        { label: "消火栓操作", text: "讲清室内消火栓的组成、开箱取带、连接水枪、开阀供水的完整步骤与两人配合要点。" },
        { label: "火灾报警", text: "说明火灾报警系统的日常状态判读、火警与故障的区别、报警后的确认与处置流程。" },
      ],
      topics: [
        { value: "GENERAL", label: "消防设备综合操作" },
        { value: "EXTINGUISHER", label: "灭火器使用与检查" },
        { value: "HYDRANT", label: "消防栓与供水" },
        { value: "ALARM", label: "火灾报警系统" },
        { value: "ESCAPE", label: "应急疏散与逃生" },
        { value: "INSPECT", label: "日常巡检与维护" },
      ],
    },
    {
      value: "mobile",
      label: "手机功能说明",
      default_topic: "GENERAL",
      default_aspect: "9:16",
      title_hint: "例如：AI 消除路人怎么用（拍照新功能）",
      prompt_hint: "例如：讲清入口在哪、每一步点哪里、效果前后对比和适用机型。",
      presets: [
        { label: "AI 消除路人", text: "以手机相册的 AI 消除功能为例，从打开相册选图、进入编辑、选择 AI 消除、圈选路人到生成效果对比，完整演示每一步点击位置与界面反馈。" },
        { label: "新拍照功能首发", text: "介绍系统更新后新增的拍照功能，讲清入口位置、开启方式、关键选项、拍摄效果对比以及适用机型和系统版本。" },
        { label: "换机数据迁移", text: "讲清两台手机之间数据迁移的准备、连接方式、选择数据类型和迁移后检查，并提醒迁移中的常见注意事项。" },
      ],
      topics: [
        { value: "GENERAL", label: "手机全场景功能操作" },
        { value: "CAMERA", label: "拍照与影像新功能" },
        { value: "AI", label: "AI 智能与助手功能" },
        { value: "SYSTEM", label: "系统设置与个性化" },
        { value: "EFFICIENCY", label: "快捷手势与效率操作" },
        { value: "CONNECT", label: "连接与多设备协同" },
        { value: "PRIVACY", label: "隐私与安全设置" },
      ],
    },
    {
      value: "other",
      label: "其他通用产品",
      default_topic: "GENERAL",
      title_hint: "例如：产品基础操作入门",
      prompt_hint: "例如：讲清产品的准备、基础操作步骤和常见问题处理。",
      presets: [
        { label: "产品使用入门", text: "从零开始讲清产品的安装/准备、基础操作、关键状态确认和常见问题处理。" },
        { label: "故障排查", text: "按现象 → 原因 → 处理 → 验证的顺序讲清常见故障的排查思路与处理步骤。" },
      ],
      topics: [{ value: "GENERAL", label: "通用产品操作" }],
    },
  ],
  audiences: [
    { value: "newbie", label: "新员工 / 零基础业务用户" },
    { value: "keyuser", label: "业务关键用户" },
    { value: "consultant", label: "实施顾问" },
    { value: "manager", label: "管理层" },
    { value: "consumer", label: "普通手机用户 / 新机用户" },
    { value: "clerk", label: "门店导购与客服人员" },
  ],
  languages: [
    { value: "zh", label: "中文" },
    { value: "en", label: "英文" },
  ],
  styles: [
    { value: "standard", label: "标准讲解" },
    { value: "professional", label: "专业严谨" },
    { value: "lively", label: "轻松活泼" },
    { value: "concise", label: "简洁高效" },
    { value: "practical", label: "实操演示" },
    { value: "story", label: "案例故事" },
    { value: "interactive", label: "互动问答" },
  ],
};

const state = {
  meta: FALLBACK_META,
  health: null,
  jobs: [],
  currentJob: null,
  events: new Map(),
  lastRev: 0,
  es: null,
  snapshotTimer: null,
  timelineFrame: 0,
  selectedFile: null,
  screenshots: [],
  replyFiles: [],
  duration: 90,
  aspect: "16:9",
  submitting: false,
  cancelling: false,
  liking: null,
  retrying: false,
  deleting: null,
  restoreToken: 0,
  editingPrompt: false,
  promptDraft: "",
  confirmingPrompt: false,
  savingPrompt: false,
};

document.addEventListener("DOMContentLoaded", init);

async function init() {
  bindForm();
  bindDomain();
  bindDropzone();
  bindScreenshots();
  bindReply();
  bindJobList();
  bindCopySession();
  bindCopyPrompt();
  bindPromptActions();
  bindCancel();
  bindLogout();
  await Promise.allSettled([loadHealth(), loadMeta()]);
  await loadJobs();
  const jobId = jobIdFromHash();
  if (jobId) openJob(jobId);
  setInterval(tickElapsed, 1000);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const shell = document.querySelector(".video-shell.is-fullscreen");
    if (shell) exitVideoFullscreen(shell);
  });
  window.addEventListener("hashchange", () => {
    const id = jobIdFromHash();
    if (id && (!state.currentJob || state.currentJob.id !== id)) openJob(id);
  });
}

/* ------------------------------------------------------------------ 基础工具 */

function jobIdFromHash() {
  const match = window.location.hash.match(/job=([A-Za-z0-9-]+)/);
  return match ? match[1] : null;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

function escAttr(value) {
  return esc(value).replace(/`/g, "&#96;");
}

function isImageUrl(url) {
  const path = String(url ?? "").split(/[?#]/)[0].toLowerCase();
  return /\.(png|jpe?g|webp|gif|bmp|svg|heic|heif)$/.test(path);
}

/* ------------------------------------------------------------------ Markdown 渲染 */

const MD_TOKEN = "\u0001";

function mdRestore(text, tokens) {
  let out = text;
  for (let pass = 0; pass < 4; pass++) {
    const next = out.replace(/\u0001(\d+)\u0001/g, (_, idx) => tokens[Number(idx)] ?? "");
    if (next === out) break;
    out = next;
  }
  return out;
}

function mdEmphasis(text) {
  return text
    .replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>")
    .replace(/__([^_\n]+?)__/g, "<strong>$1</strong>")
    .replace(/~~([^~\n]+?)~~/g, "<del>$1</del>")
    .replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, "$1<em>$2</em>")
    .replace(/(^|[^\w])_([^_\n]+?)_(?!\w)/g, "$1<em>$2</em>");
}

function mdInline(raw) {
  const tokens = [];
  const stash = (html) => {
    tokens.push(html);
    return `${MD_TOKEN}${tokens.length - 1}${MD_TOKEN}`;
  };

  let text = esc(raw);

  // 行内代码优先保护，避免内部符号被当作强调或链接
  text = text.replace(/`([^`\n]+)`/g, (_, code) => stash(`<code>${code}</code>`));

  // 图片与 Markdown 链接（仅允许 http/https/mailto 协议）
  text = text.replace(/!\[([^\]]*)\]\((https?:\/\/[^)\s]+)\)/g, (_, alt, url) =>
    stash(`<img alt="${alt}" src="${url}" />`));
  text = text.replace(/\[([^\]]+)\]\(((?:https?:\/\/|mailto:)[^)\s]+)\)/g, (_, label, url) =>
    stash(`<a href="${url}" target="_blank" rel="noopener noreferrer">${mdEmphasis(label)}</a>`));

  // 自动链接
  text = text.replace(/https?:\/\/[^\s\u0001]+/g, (match) => {
    const trimmed = match.replace(/[.,;:!?)\]]+$/, "");
    const trailing = match.slice(trimmed.length);
    if (isImageUrl(trimmed)) {
      return `${stash(`<img class="md-image" src="${trimmed}" alt="图片" loading="lazy" />`)}${trailing}`;
    }
    return `${stash(`<a href="${trimmed}" target="_blank" rel="noopener noreferrer">${trimmed}</a>`)}${trailing}`;
  });

  text = mdEmphasis(text);
  text = text.replace(/\n/g, "<br>");
  return mdRestore(text, tokens);
}

function isMdTableSep(line) {
  if (!line || !line.includes("-") || !line.includes("|")) return false;
  return /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*$/.test(line);
}

function splitMdRow(line) {
  let row = line.trim();
  if (row.startsWith("|")) row = row.slice(1);
  if (row.endsWith("|")) row = row.slice(0, -1);
  return row.split("|").map((cell) => cell.trim());
}

function mdAlign(cell) {
  const left = cell.startsWith(":");
  const right = cell.endsWith(":");
  if (left && right) return "center";
  if (right) return "right";
  if (left) return "left";
  return "";
}

function mdAlignAttr(align) {
  return align ? ` style="text-align:${align}"` : "";
}

function renderMarkdown(source) {
  const raw = String(source ?? "").replace(/\r\n?/g, "\n");
  if (!raw.trim()) return "";
  const lines = raw.split("\n");
  const out = [];
  let i = 0;

  const isBlockStart = (idx) => {
    const line = lines[idx] ?? "";
    if (/^\s*(```|~~~)/.test(line)) return true;
    if (/^\s{0,3}#{1,6}\s+/.test(line)) return true;
    if (/^\s{0,3}>/.test(line)) return true;
    if (/^\s{0,3}(?:[-*+]\s|\d+[.)]\s)/.test(line)) return true;
    if (/^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/.test(line)) return true;
    if (line.includes("|") && isMdTableSep(lines[idx + 1] ?? "")) return true;
    return false;
  };

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      i++;
      continue;
    }

    const fence = line.match(/^\s*(```|~~~)\s*([\w-]*)/);
    if (fence) {
      const marker = fence[1];
      const lang = fence[2];
      const code = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(marker)) code.push(lines[i++]);
      if (i < lines.length) i++;
      out.push(`<pre>${lang ? `<span class="md-lang">${esc(lang)}</span>` : ""}<code>${esc(code.join("\n"))}</code></pre>`);
      continue;
    }

    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      const level = heading[1].length;
      out.push(`<h${level}>${mdInline(heading[2])}</h${level}>`);
      i++;
      continue;
    }

    if (/^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/.test(line)) {
      out.push("<hr />");
      i++;
      continue;
    }

    if (/^\s{0,3}>/.test(line)) {
      const quote = [];
      while (i < lines.length && /^\s{0,3}>/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s{0,3}>\s?/, ""));
        i++;
      }
      out.push(`<blockquote>${renderMarkdown(quote.join("\n"))}</blockquote>`);
      continue;
    }

    if (line.includes("|") && isMdTableSep(lines[i + 1] ?? "")) {
      const headers = splitMdRow(line);
      const aligns = splitMdRow(lines[i + 1]).map(mdAlign);
      i += 2;
      const rows = [];
      while (
        i < lines.length
        && lines[i].trim()
        && lines[i].includes("|")
        && !/^\s{0,3}(?:[-*+]\s|>|#{1,6}\s)/.test(lines[i])
      ) {
        rows.push(splitMdRow(lines[i++]));
      }
      const headHtml = headers
        .map((cell, idx) => `<th${mdAlignAttr(aligns[idx])}>${mdInline(cell)}</th>`)
        .join("");
      const bodyHtml = rows
        .map((row) => `<tr>${headers.map((_, idx) => `<td${mdAlignAttr(aligns[idx])}>${mdInline(row[idx] ?? "")}</td>`).join("")}</tr>`)
        .join("");
      out.push(`<div class="md-table"><table><thead><tr>${headHtml}</tr></thead>${bodyHtml ? `<tbody>${bodyHtml}</tbody>` : ""}</table></div>`);
      continue;
    }

    const ulMatch = line.match(/^\s{0,3}[-*+]\s+/);
    const olMatch = line.match(/^\s{0,3}(\d+)[.)]\s+/);
    if (ulMatch || olMatch) {
      const ordered = Boolean(olMatch) && !ulMatch;
      const itemPattern = ordered ? /^\s{0,3}\d+[.)]\s+(.*)$/ : /^\s{0,3}[-*+]\s+(.*)$/;
      const start = ordered ? Number(olMatch[1]) : 1;
      const items = [];
      while (i < lines.length) {
        const match = lines[i].match(itemPattern);
        if (match) {
          items.push(match[1]);
          i++;
          continue;
        }
        if (items.length && lines[i].trim() && /^\s{2,}\S/.test(lines[i])) {
          items[items.length - 1] += `\n${lines[i].trim()}`;
          i++;
          continue;
        }
        if (!lines[i].trim() && i + 1 < lines.length && itemPattern.test(lines[i + 1])) {
          i++;
          continue;
        }
        break;
      }
      const startAttr = ordered && start !== 1 ? ` start="${start}"` : "";
      const itemsHtml = items.map((item) => `<li>${mdInline(item)}</li>`).join("");
      out.push(ordered ? `<ol${startAttr}>${itemsHtml}</ol>` : `<ul>${itemsHtml}</ul>`);
      continue;
    }

    const para = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !isBlockStart(i)) para.push(lines[i++]);
    out.push(`<p>${mdInline(para.join("\n"))}</p>`);
  }

  return out.join("");
}

function fmtBytes(bytes) {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function fmtClock(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("zh-CN", { hour12: false });
}

function fmtDateTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function fmtElapsed(startIso, endIso) {
  const start = new Date(startIso).getTime();
  if (Number.isNaN(start)) return "--:--";
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  const seconds = Math.max(0, Math.floor((end - start) / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

function fmtDuration(startIso, endIso) {
  const start = new Date(startIso).getTime();
  if (Number.isNaN(start)) return "";
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  if (Number.isNaN(end)) return "";
  const total = Math.max(0, Math.floor((end - start) / 1000));
  if (total < 60) return `${total}秒`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes}分${String(total % 60).padStart(2, "0")}秒`;
  const hours = Math.floor(minutes / 60);
  return `${hours}小时${String(minutes % 60).padStart(2, "0")}分`;
}

function statusText(job) {
  if (job.status === "running" && job.waiting) return "等待中";
  return STATUS_TEXT[job.status] || job.status;
}

function labelOf(list, value) {
  const found = (list || []).find((item) => item.value === value);
  return found ? found.label : value || "";
}

function toast(message, type = "") {
  const node = $("#toast");
  node.textContent = message;
  node.className = `toast show ${type}`.trim();
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => {
    node.className = "toast";
  }, 3600);
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("登录已过期，请重新登录");
  }
  if (!response.ok) {
    let message = `请求失败（HTTP ${response.status}）`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data.detail)) {
        message = data.detail.map((item) => item.msg).join("；");
      }
    } catch (error) {
      /* 忽略非 JSON 错误体 */
    }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

async function copyText(text, successMessage) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    document.body.removeChild(area);
  }
  toast(successMessage);
}

function bindLogout() {
  const button = $("#logoutBtn");
  if (!button) return;
  button.addEventListener("click", async () => {
    try {
      await fetch("/api/logout", { method: "POST" });
    } finally {
      window.location.href = "/login";
    }
  });
}

/* ------------------------------------------------------------------ 初始化数据 */

async function loadHealth() {
  const pill = $("#apiPill");
  const text = $("#apiPillText");
  try {
    const health = await api("/api/health");
    state.health = health;
    if (health.api_configured) {
      pill.classList.add("ok");
      text.textContent = "API 已就绪";
      pill.title = `接入地址：${health.base_url}`;
    } else if (health.self_agent_available) {
      pill.classList.add("ok");
      text.textContent = "自研引擎可用";
      pill.title = "方舟 API 未配置；可在新建任务中选择自研 C2V Agent";
    } else {
      pill.classList.add("warn");
      text.textContent = "API 未配置";
      pill.title = "请在后端 .env 中配置 ARK_API_KEY 后重启服务";
    }
  } catch (error) {
    pill.classList.add("warn");
    text.textContent = "服务不可用";
  }
}

async function loadMeta() {
  try {
    const meta = await api("/api/meta");
    state.meta = meta;
  } catch (error) {
    state.meta = FALLBACK_META;
  }
  fillSelect($("#domainSelect"), state.meta.domains, "sap");
  fillSelect(
    $("#engineSelect"),
    state.meta.engines || [
      { value: "ark", label: "方舟 Managed Agents" },
      { value: "self", label: "自研 C2V Agent" },
    ],
    state.meta.default_engine || "ark"
  );
  fillSelect($("#audienceSelect"), state.meta.audiences);
  fillSelect($("#languageSelect"), state.meta.languages, "zh");
  fillSelect($("#styleSelect"), state.meta.styles || FALLBACK_META.styles, "standard");
  applyDomain();
}

function currentDomain() {
  const domains = state.meta.domains || [];
  return domains.find((item) => item.value === $("#domainSelect").value) || domains[0] || null;
}

function applyDomain() {
  const domain = currentDomain();
  if (!domain) return;
  fillSelect($("#topicSelect"), domain.topics, domain.default_topic);
  const audiences = state.meta.audiences || [];
  const preferredAudience = domain.default_audience;
  const hasPreferredAudience = preferredAudience
    && audiences.some((item) => item.value === preferredAudience);
  $("#audienceSelect").value = hasPreferredAudience
    ? preferredAudience
    : (audiences[0] ? audiences[0].value : "");
  $("#titleInput").placeholder = domain.title_hint || "例如：产品标准操作流程讲解";
  $("#promptInput").placeholder = domain.prompt_hint || "例如：讲清产品的操作步骤、关键参数和注意事项。";
  renderPresets(domain.presets);
  setAspect(domain.default_aspect === "9:16" ? "9:16" : "16:9");
  const isMobile = domain.value === "mobile";
  $("#screenshotField").classList.toggle("hidden", !isMobile);
  if (!isMobile && state.screenshots.length) clearScreenshots();
}

function setAspect(value) {
  const aspect = value === "9:16" ? "9:16" : "16:9";
  state.aspect = aspect;
  const group = $("#aspectGroup");
  if (!group) return;
  group.querySelectorAll("button").forEach((item) => {
    item.classList.toggle("active", item.dataset.value === aspect);
  });
}

function renderPresets(presets) {
  $("#presetRow").innerHTML = (presets || [])
    .map(
      (preset) =>
        `<button type="button" class="chip" data-preset="${escAttr(preset.text)}">${esc(preset.label)}</button>`
    )
    .join("");
}

function bindDomain() {
  $("#domainSelect").addEventListener("change", applyDomain);
}

function domainLabel(job) {
  return labelOf(state.meta.domains, job.domain);
}

function topicLabel(job) {
  const domain = (state.meta.domains || []).find((item) => item.value === job.domain);
  return labelOf(domain ? domain.topics : [], job.topic);
}

function fillSelect(select, options, preferred) {
  select.innerHTML = (options || [])
    .map((item) => `<option value="${escAttr(item.value)}">${esc(item.label)}</option>`)
    .join("");
  if (preferred && (options || []).some((item) => item.value === preferred)) {
    select.value = preferred;
  }
}

async function loadJobs() {
  try {
    state.jobs = await api("/api/jobs?limit=40");
    renderJobs();
  } catch (error) {
    $("#jobList").innerHTML = `<div class="job-list-empty">任务列表加载失败</div>`;
  }
}

/* ------------------------------------------------------------------ 表单 */

function bindForm() {
  $("#durationGroup").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-value]");
    if (!button) return;
    state.duration = button.dataset.value === "auto" ? "auto" : Number(button.dataset.value);
    $("#durationGroup")
      .querySelectorAll("button")
      .forEach((item) => item.classList.toggle("active", item === button));
  });

  $("#aspectGroup").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-value]");
    if (!button) return;
    setAspect(button.dataset.value);
  });

  $("#presetRow").addEventListener("click", (event) => {
    const chip = event.target.closest(".chip[data-preset]");
    if (!chip) return;
    $("#promptInput").value = chip.dataset.preset || "";
    $("#promptInput").focus();
  });

  $("#jobForm").addEventListener("submit", handleSubmit);
}

async function handleSubmit(event) {
  event.preventDefault();
  if (state.submitting) return;
  const title = $("#titleInput").value.trim();
  if (!title) {
    toast("请填写视频标题", "error");
    $("#titleInput").focus();
    return;
  }

  const formData = new FormData();
  formData.append("engine", $("#engineSelect").value);
  formData.append("title", title);
  formData.append("prompt", $("#promptInput").value.trim());
  formData.append("domain", $("#domainSelect").value);
  formData.append("topic", $("#topicSelect").value);
  formData.append("audience", $("#audienceSelect").value);
  formData.append("duration", String(state.duration));
  formData.append("language", $("#languageSelect").value);
  formData.append("aspect", state.aspect);
  formData.append("resolution", $("#resolutionSelect").value);
  formData.append("fps", $("#fpsSelect").value);
  formData.append("style", $("#styleSelect").value);
  formData.append("intro", $("#introInput").value.trim());
  formData.append("usage_guide", $("#usageInput").value.trim());
  formData.append("tips", $("#tipsInput").value.trim());
  if (state.selectedFile) formData.append("material", state.selectedFile);
  if ($("#domainSelect").value === "mobile") {
    state.screenshots.forEach((item) => {
      formData.append("screenshots", item.file);
      formData.append("screenshot_notes", (item.note || "").trim());
    });
  }

  state.submitting = true;
  setSubmitting(true);
  try {
    const job = await api("/api/jobs", { method: "POST", body: formData });
    toast("任务已创建，正在生成讲解视频");
    $("#titleInput").value = "";
    $("#promptInput").value = "";
    $("#introInput").value = "";
    $("#usageInput").value = "";
    $("#tipsInput").value = "";
    clearFile();
    clearScreenshots();
    await loadJobs();
    await openJob(job.id, true);
  } catch (error) {
    toast(error.message, "error");
  } finally {
    state.submitting = false;
    setSubmitting(false);
  }
}

function setSubmitting(busy) {
  const button = $("#submitBtn");
  button.disabled = busy;
  $(".btn-label", button).textContent = busy ? "正在提交…" : "开始制作视频";
  $(".spinner", button).classList.toggle("hidden", !busy);
}

/* ------------------------------------------------------------------ 上传 */

function bindDropzone() {
  const dropzone = $("#dropzone");
  const input = $("#fileInput");

  dropzone.addEventListener("click", (event) => {
    if (event.target.closest("#clearFile")) return;
    input.click();
  });

  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      input.click();
    }
  });

  input.addEventListener("change", () => {
    if (input.files && input.files[0]) selectFile(input.files[0]);
  });

  ["dragenter", "dragover"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.add("dragover");
    });
  });

  ["dragleave", "drop"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });

  dropzone.addEventListener("drop", (event) => {
    const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (file) selectFile(file);
  });

  $("#clearFile").addEventListener("click", (event) => {
    event.stopPropagation();
    clearFile();
  });
}

function selectFile(file) {
  const suffix = (file.name.split(".").pop() || "").toLowerCase();
  if (!["pdf", "doc", "docx", "txt"].includes(suffix)) {
    toast("材料仅支持 PDF、Word（.doc/.docx）或 TXT", "error");
    return;
  }
  if (file.size > 100 * 1024 * 1024) {
    toast("材料文件不能超过 100 MB", "error");
    return;
  }
  state.selectedFile = file;
  $("#dzEmpty").classList.add("hidden");
  $("#dzFile").classList.remove("hidden");
  $("#fileName").textContent = file.name;
  $("#fileSize").textContent = fmtBytes(file.size);
  const badge = $("#fileBadge");
  badge.textContent = suffix.toUpperCase();
  badge.className = `file-badge ${suffix}`;
}

function clearFile() {
  state.selectedFile = null;
  $("#fileInput").value = "";
  $("#dzEmpty").classList.remove("hidden");
  $("#dzFile").classList.add("hidden");
}

/* ------------------------------------------------------------------ 手机功能截图 */

const SCREENSHOT_SUFFIXES = ["png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif", "ico", "jp2", "sgi", "icns"];
const VIDEO_SUFFIXES = ["mp4", "avi", "mov"];
const SCREENSHOT_MAX = 10;
const SCREENSHOT_MAX_BYTES = 20 * 1024 * 1024;
const VIDEO_MAX_BYTES = 200 * 1024 * 1024;

function bindScreenshots() {
  const dropzone = $("#screenshotDropzone");
  const input = $("#screenshotInput");
  if (!dropzone || !input) return;

  dropzone.addEventListener("click", () => input.click());
  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      input.click();
    }
  });
  input.addEventListener("change", () => {
    addScreenshots(input.files);
    input.value = "";
  });
  ["dragenter", "dragover"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (event) => {
    addScreenshots(event.dataTransfer && event.dataTransfer.files);
  });
  $("#screenshotList").addEventListener("click", (event) => {
    const button = event.target.closest(".screenshot-remove");
    if (!button) return;
    removeScreenshot(Number(button.dataset.index));
  });
  $("#screenshotList").addEventListener("input", (event) => {
    const input = event.target.closest(".screenshot-note");
    if (!input) return;
    const item = state.screenshots[Number(input.dataset.index)];
    if (item) item.note = input.value;
  });
}

function addScreenshots(files) {
  for (const file of Array.from(files || [])) {
    if (state.screenshots.length >= SCREENSHOT_MAX) {
      toast(`功能截图/视频最多上传 ${SCREENSHOT_MAX} 个`, "error");
      break;
    }
    const suffix = (file.name.split(".").pop() || "").toLowerCase();
    const isVideo = VIDEO_SUFFIXES.includes(suffix);
    if (!SCREENSHOT_SUFFIXES.includes(suffix) && !isVideo) {
      toast("功能附件仅支持图片（PNG、JPG、WEBP 等）或视频（MP4、AVI、MOV）", "error");
      continue;
    }
    if (isVideo && file.size > VIDEO_MAX_BYTES) {
      toast("单个功能视频不能超过 200 MB", "error");
      continue;
    }
    if (!isVideo && file.size > SCREENSHOT_MAX_BYTES) {
      toast("单张功能截图不能超过 20 MB", "error");
      continue;
    }
    const duplicated = state.screenshots.some(
      (item) => item.file.name === file.name && item.file.size === file.size
    );
    if (duplicated) continue;
    state.screenshots.push({
      file,
      url: URL.createObjectURL(file),
      note: "",
      kind: isVideo ? "video" : "image",
    });
  }
  renderScreenshots();
}

function renderScreenshots() {
  const list = $("#screenshotList");
  if (!list) return;
  if (!state.screenshots.length) {
    list.classList.add("hidden");
    list.innerHTML = "";
    return;
  }
  list.classList.remove("hidden");
  list.innerHTML = state.screenshots
    .map(
      (item, index) => `<div class="screenshot-item">
        <div class="screenshot-row">
          <span class="screenshot-index">${index + 1}</span>
          ${item.kind === "video"
            ? `<video class="screenshot-thumb" src="${escAttr(item.url)}" muted preload="metadata"></video>`
            : `<img class="screenshot-thumb" src="${escAttr(item.url)}" alt="截图 ${index + 1}" />`}
          <span class="screenshot-name" title="${escAttr(item.file.name)}">${esc(item.file.name)}</span>
          <button type="button" class="screenshot-remove" data-index="${index}" aria-label="移除附件">×</button>
        </div>
        <input type="text" class="screenshot-note" data-index="${index}" maxlength="200"
               placeholder="图片/视频说明（可选）：例如 第2步 点击右上角「更多」打开编辑菜单"
               value="${escAttr(item.note || "")}" />
      </div>`
    )
    .join("");
}

function removeScreenshot(index) {
  const item = state.screenshots[index];
  if (!item) return;
  URL.revokeObjectURL(item.url);
  state.screenshots.splice(index, 1);
  renderScreenshots();
}

function clearScreenshots() {
  state.screenshots.forEach((item) => URL.revokeObjectURL(item.url));
  state.screenshots = [];
  const input = $("#screenshotInput");
  if (input) input.value = "";
  renderScreenshots();
}

/* ------------------------------------------------------------------ 任务列表 */

function bindJobList() {
  $("#jobList").addEventListener("click", (event) => {
    const generateButton = event.target.closest(".job-generate-btn");
    if (generateButton) {
      restoreJobToForm(generateButton.dataset.generate);
      return;
    }
    const deleteButton = event.target.closest(".job-delete-btn");
    if (deleteButton) {
      deleteJobById(deleteButton.dataset.delete);
      return;
    }
    const likeButton = event.target.closest(".job-like-btn");
    if (likeButton) {
      toggleJobLike(likeButton.dataset.like);
      return;
    }
    const item = event.target.closest(".job-item");
    if (item) openJob(item.dataset.id, true);
  });
  $("#refreshJobs").addEventListener("click", loadJobs);
}

async function toggleJobLike(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (!job || state.liking) return;
  const next = !job.liked;
  state.liking = jobId;
  try {
    const form = new FormData();
    form.append("liked", next ? "1" : "0");
    const updated = await api(`/api/jobs/${encodeURIComponent(jobId)}/like`, {
      method: "POST",
      body: form,
    });
    job.liked = updated && updated.liked ? 1 : 0;
    if (state.currentJob && state.currentJob.id === jobId) {
      state.currentJob.liked = job.liked;
    }
    renderJobs();
    toast(job.liked ? "已标记为喜欢" : "已取消喜欢");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    state.liking = null;
  }
}

async function retryJobById(jobId, prompt = "") {
  if (!jobId || state.retrying) return;
  state.retrying = true;
  try {
    const options = { method: "POST" };
    if (prompt) {
      const form = new FormData();
      form.append("prompt", prompt);
      options.body = form;
    }
    await api(`/api/jobs/${encodeURIComponent(jobId)}/retry`, options);
    toast("任务已重新开始");
    await loadJobs();
    await openJob(jobId, true);
  } catch (error) {
    toast(error.message, "error");
  } finally {
    state.retrying = false;
  }
}

async function deleteJobById(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (!job || state.deleting) return;
  if (!window.confirm(`确定删除任务“${job.title}”吗？删除后无法恢复。`)) return;
  state.deleting = jobId;
  renderJobs();
  try {
    await api(`/api/jobs/${encodeURIComponent(jobId)}`, { method: "DELETE" });
    if (state.currentJob && state.currentJob.id === jobId) {
      closeStream();
      if (state.timelineFrame) {
        cancelAnimationFrame(state.timelineFrame);
        state.timelineFrame = 0;
      }
      state.currentJob = null;
      state.events.clear();
      state.lastRev = 0;
      $("#resultBody").innerHTML = "";
      $("#jobView").classList.add("hidden");
      $("#emptyState").classList.remove("hidden");
      history.replaceState(null, "", `${location.pathname}${location.search}`);
    }
    await loadJobs();
    toast("任务已删除");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    state.deleting = null;
    renderJobs();
  }
}

function renderJobs() {
  const list = $("#jobList");
  if (!state.jobs.length) {
    list.innerHTML = `<div class="job-list-empty">暂无任务，先创建一条讲解视频吧</div>`;
    return;
  }
  list.innerHTML = state.jobs
    .map((job) => {
      const active = state.currentJob && state.currentJob.id === job.id ? " active" : "";
      const ended = ["completed", "failed", "cancelled"].includes(job.status);
      const finishedAt = job.finished_at || job.updated_at || job.created_at;
      const timeText = ended
        ? `完成 ${fmtDateTime(finishedAt)} · 总耗时 ${fmtDuration(job.created_at, finishedAt)}`
        : `开始 ${fmtDateTime(job.created_at)} · 已耗时 ${fmtDuration(job.created_at)}`;
      const liked = Boolean(job.liked);
      return `<div class="job-entry${active ? " active" : ""}">
        <div class="job-entry-row">
          <button class="job-item${active}" data-id="${escAttr(job.id)}" type="button">
            <span class="job-engine-badge ${job.engine === "self" ? "self" : "ark"}"
                  title="${job.engine === "self" ? "自研 C2V Agent" : "方舟 Managed Agents"}">${job.engine === "self" ? "自研" : "方舟"}</span>
            <span class="job-dot ${escAttr(job.status)}"></span>
            <span class="job-item-main">
              <span class="job-item-title" title="${escAttr(job.title)}">${esc(job.title)}</span>
              <span class="job-item-time" title="${escAttr(timeText)}">${esc(timeText)}</span>
            </span>
            <span class="job-item-stage">${esc(statusText(job))}</span>
          </button>
          <button class="job-like-btn${liked ? " liked" : ""}" data-like="${escAttr(job.id)}" type="button"
                  aria-pressed="${liked ? "true" : "false"}" aria-label="${liked ? "取消喜欢" : "喜欢"}"
                  title="${liked ? "取消喜欢" : "喜欢"}">${liked ? "♥" : "♡"}</button>
          <button class="job-generate-btn" data-generate="${escAttr(job.id)}" type="button">重新生成</button>
          <button class="job-delete-btn" data-delete="${escAttr(job.id)}" type="button"
                  ${state.deleting === job.id ? "disabled" : ""}>${state.deleting === job.id ? "删除中…" : "删除"}</button>
        </div>
      </div>`;
    })
    .join("");
}

async function restoreJobToForm(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (!job) {
    toast("任务数据不存在，请刷新任务记录后重试", "error");
    return;
  }
  const token = ++state.restoreToken;
  clearFile();
  clearScreenshots();

  const domainSelect = $("#domainSelect");
  const domainValues = Array.from(domainSelect.options).map((item) => item.value);
  if (domainValues.includes(job.domain)) domainSelect.value = job.domain;
  applyDomain();

  const topicSelect = $("#topicSelect");
  const topic = job.topic || "";
  if (topic && !Array.from(topicSelect.options).some((item) => item.value === topic)) {
    const option = document.createElement("option");
    option.value = topic;
    option.textContent = topic;
    topicSelect.appendChild(option);
  }
  if (topic) topicSelect.value = topic;

  const audienceSelect = $("#audienceSelect");
  if (job.audience && Array.from(audienceSelect.options).some((item) => item.value === job.audience)) {
    audienceSelect.value = job.audience;
  }

  const languageSelect = $("#languageSelect");
  if (job.language && Array.from(languageSelect.options).some((item) => item.value === job.language)) {
    languageSelect.value = job.language;
  }

  const durationText =
    job.duration === 0 || job.duration === "auto" || job.duration == null
      ? "auto"
      : String(job.duration);
  const durationButton = Array.from($("#durationGroup").querySelectorAll("button")).find(
    (item) => item.dataset.value === durationText
  );
  if (durationButton) {
    durationButton.click();
  } else {
    state.duration = durationText === "auto" ? "auto" : Number(durationText);
  }

  const domain = currentDomain();
  const aspectValue =
    job.aspect === "9:16" || job.aspect === "16:9"
      ? job.aspect
      : domain && domain.default_aspect === "9:16"
        ? "9:16"
        : "16:9";
  setAspect(aspectValue);

  const resolutionSelect = $("#resolutionSelect");
  const resolution = String(job.resolution || "720p").toLowerCase();
  if (Array.from(resolutionSelect.options).some((item) => item.value === resolution)) {
    resolutionSelect.value = resolution;
  }

  const fpsSelect = $("#fpsSelect");
  const fps = String(job.fps || 30);
  if (Array.from(fpsSelect.options).some((item) => item.value === fps)) {
    fpsSelect.value = fps;
  }

  const styleSelect = $("#styleSelect");
  if (
    job.style &&
    Array.from(styleSelect.options).some((item) => item.value === job.style)
  ) {
    styleSelect.value = job.style;
  } else {
    styleSelect.value = "standard";
  }
  $("#introInput").value = job.intro || "";
  $("#usageInput").value = job.usage_guide || "";
  $("#tipsInput").value = job.tips || "";

  $("#titleInput").value = job.title || "";
  $("#promptInput").value = job.prompt || "";
  $("#jobForm").scrollIntoView({ behavior: "smooth", block: "start" });

  let missing = 0;

  if (job.material_name) {
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(job.id)}/material`);
      if (response.ok) {
        const blob = await response.blob();
        if (token === state.restoreToken) {
          selectFile(new File([blob], job.material_name, { type: blob.type || "application/octet-stream" }));
        }
      } else {
        missing += 1;
      }
    } catch (error) {
      missing += 1;
    }
  }

  const screenshots = Array.isArray(job.screenshots) ? job.screenshots : [];
  for (let index = 0; index < screenshots.length; index += 1) {
    const meta = screenshots[index];
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(job.id)}/screenshot/${index}`);
      if (!response.ok) {
        missing += 1;
        continue;
      }
      const blob = await response.blob();
      if (token !== state.restoreToken) return;
      const file = new File([blob], meta.name || `附件 ${index + 1}`, {
        type: blob.type || "application/octet-stream",
      });
      const suffix = (file.name.split(".").pop() || "").toLowerCase();
      state.screenshots.push({
        file,
        url: URL.createObjectURL(file),
        note: meta.note || "",
        kind: VIDEO_SUFFIXES.includes(suffix) ? "video" : "image",
      });
    } catch (error) {
      missing += 1;
    }
  }
  if (token !== state.restoreToken) return;
  if (screenshots.length) renderScreenshots();

  toast(
    missing ? `数据已恢复，${missing} 个附件文件已丢失` : "已恢复任务数据到表单",
    missing ? "error" : ""
  );
}

/* ------------------------------------------------------------------ 任务详情 */

async function openJob(id, push = false) {
  closeStream();
  state.cancelling = false;
  if (state.timelineFrame) {
    cancelAnimationFrame(state.timelineFrame);
    state.timelineFrame = 0;
  }
  state.events.clear();
  state.lastRev = 0;
  state.replyFiles = [];
  renderReplyFiles();
  try {
    const job = await api(`/api/jobs/${encodeURIComponent(id)}`);
    state.currentJob = job;
    (job.events || []).forEach((event) => {
      state.events.set(event.event_id, event);
      state.lastRev = Math.max(state.lastRev, Number(event.rev) || 0);
    });
    renderAll();
    highlightActiveJob();
    if (push) history.replaceState(null, "", `#job=${id}`);
    connectStream(id);
  } catch (error) {
    toast(error.message, "error");
  }
}

function renderAll() {
  const job = state.currentJob;
  if (!job) return;
  $("#emptyState").classList.add("hidden");
  $("#jobView").classList.remove("hidden");
  renderHeader(job);
  renderStepper(job);
  renderTimeline();
  renderResult(job);
  renderResultPrompt(job);
  renderReply(job);
  renderLive(job);
  highlightActiveJob();
}

function renderHeader(job) {
  const badge = $("#statusBadge");
  const waiting = job.status === "running" && job.waiting;
  badge.className = `status-badge ${job.status}${waiting ? " waiting" : ""}`;
  badge.textContent = statusText(job);
  $("#jobTitle").textContent = job.title;
  $("#jobTime").textContent = `创建于 ${fmtDateTime(job.created_at)}`;

  const cancellable = job.status === "queued" || job.status === "running";
  const cancelButton = $("#cancelJob");
  cancelButton.classList.toggle("hidden", !cancellable);
  cancelButton.disabled = state.cancelling;
  cancelButton.textContent = state.cancelling ? "取消中…" : "取消任务";

  const chips = [
    job.engine === "self" ? "自研 C2V Agent" : "方舟 Managed Agents",
    domainLabel(job),
    topicLabel(job),
    labelOf(state.meta.audiences, job.audience),
    job.duration > 0 ? `${job.duration} 秒` : "时长自适应",
    labelOf(state.meta.languages, job.language),
  ];
  if (job.style) {
    const styleLabel = labelOf(state.meta.styles, job.style);
    if (styleLabel) chips.push(styleLabel);
  }
  if (job.aspect) chips.push(ASPECT_LABELS[job.aspect] || job.aspect);
  if (job.resolution) chips.push(`${RESOLUTION_LABELS[job.resolution] || job.resolution} 分辨率`);
  if (job.fps) chips.push(`${job.fps} FPS`);
  if (job.material_name) chips.push(`材料：${job.material_name}`);
  if (Array.isArray(job.screenshots) && job.screenshots.length) {
    const videoCount = job.screenshots.filter((item) => VIDEO_SUFFIXES.includes((item.kind || "").toLowerCase())).length;
    const imageCount = job.screenshots.length - videoCount;
    if (imageCount) chips.push(`功能截图：${imageCount} 张`);
    if (videoCount) chips.push(`功能视频：${videoCount} 个`);
  }
  $("#jobChips").innerHTML = chips
    .filter(Boolean)
    .map((text) => `<span class="meta-chip">${esc(text)}</span>`)
    .join("");

  $("#sessionId").textContent = job.session_id || "创建中…";
  $("#copySession").disabled = !job.session_id;
}

function renderStepper(job) {
  const index = STAGES.findIndex((stage) => stage.key === job.stage);
  let activeIndex = index;
  let failedIndex = -1;

  if (job.status === "completed") {
    activeIndex = STAGES.length;
  } else if (job.status === "failed") {
    failedIndex = index >= 0 ? index : 0;
    activeIndex = -1;
  } else if (job.status === "cancelled") {
    activeIndex = -1;
  } else if (job.status === "queued") {
    activeIndex = -1;
  } else if (index < 0) {
    activeIndex = 0;
  }

  $("#stepper").innerHTML = STAGES.map((stage, i) => {
    const classes = ["step"];
    const done = job.status === "completed"
      || (failedIndex >= 0 ? i < failedIndex : i < activeIndex)
      || (job.status === "cancelled" && index >= 0 && i < index);
    if (done) {
      classes.push("done");
    }
    if (failedIndex >= 0 && i === failedIndex) {
      classes.push("error");
    } else if (activeIndex >= 0 && i === activeIndex) {
      classes.push("active");
    } else if (job.status === "cancelled" && i === index) {
      classes.push("cancelled");
    }
    return `<li class="${classes.join(" ")}">${i > 0 ? '<i class="step-arrow"></i>' : ""}${esc(stage.label)}</li>`;
  }).join("");
}

function scheduleTimelineRender() {
  if (state.timelineFrame) return;
  state.timelineFrame = requestAnimationFrame(() => {
    state.timelineFrame = 0;
    renderTimeline();
  });
}

function renderTimeline() {
  const container = $("#timeline");
  const events = [...state.events.values()].sort((a, b) => (a.seq || 0) - (b.seq || 0));
  if (!events.length) {
    const job = state.currentJob;
    const hint = job && job.status === "failed"
      ? "任务失败，暂无进度消息"
      : "等待接收制作进度…";
    container.innerHTML = `<div class="timeline-empty">${hint}</div>`;
    return;
  }

  const nearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 90;
  container.innerHTML = events.map(eventHtml).join("");
  if (nearBottom) container.scrollTop = container.scrollHeight;
}

function eventHtml(event) {
  const kind = event.kind || "system";
  const meta = EVENT_META[kind] || { icon: "·", label: kind };
  const time = fmtClock(event.created_at || event.updated_at);
  const body = kind === "tool" || kind === "tool_result"
    ? `<div class="tool-pill">${mdInline(event.text || meta.label)}</div>`
    : `<div class="tl-text">${renderMarkdown(event.text)}</div>`;
  return `<div class="tl-item kind-${esc(kind)}">
    <div class="tl-icon">${esc(meta.icon)}</div>
    <div class="tl-body">
      <div class="tl-meta"><span class="tag">${esc(meta.label)}</span><span>${esc(time)}</span></div>
      ${body}
    </div>
  </div>`;
}

function renderResult(job) {
  const body = $("#resultBody");
  const meta = $("#resultMeta");
  if (job.status !== "completed") delete body.dataset.videoSrc;

  if (job.status === "cancelled") {
    meta.textContent = "";
    body.innerHTML = `<div class="result-cancelled">
      <strong>任务已取消</strong>
      本次生成已停止，可重新创建讲解视频，或直接重试本任务。
    </div>
    <div class="result-actions">
      <button class="primary-btn small" id="retryJob" type="button">重试任务</button>
    </div>
    <p class="result-hint">重试会沿用原任务的标题、要求与已上传的材料重新生成，无需重新上传。</p>`;
    const retryButton = $("#retryJob");
    if (retryButton) retryButton.addEventListener("click", () => retryCurrentJob());
    return;
  }

  if (job.status === "failed") {
    meta.textContent = "";
    body.innerHTML = `<div class="result-error">
      <strong>制作失败</strong>
      ${esc(job.error || job.stage_detail || "未知错误，请查看制作进度")}
    </div>
    <div class="result-actions">
      <button class="primary-btn small" id="retryJob" type="button">重试任务</button>
    </div>
    <p class="result-hint">重试会沿用原任务的标题、要求与已上传的材料重新生成，无需重新上传。</p>`;
    const retryButton = $("#retryJob");
    if (retryButton) retryButton.addEventListener("click", () => retryCurrentJob());
    return;
  }

  if (job.status === "completed") {
    meta.textContent = "MP4";
    if (job.video_name) {
      const source = `/media/${encodeURIComponent(job.id)}/${encodeURIComponent(job.video_name)}`;
      if (body.dataset.videoSrc === source && body.querySelector("video")) {
        return;
      }
      body.dataset.videoSrc = source;
      const poster = `/media/${encodeURIComponent(job.id)}/poster.jpg`;
      body.innerHTML = `<div class="video-shell">
          <video controls preload="auto" playsinline poster="${poster}" src="${source}"></video>
          <button class="shell-exit" type="button">退出全屏</button>
        </div>
        <div class="result-actions">
          <a class="primary-btn small" href="${source}?download=1">下载成片</a>
          <button class="secondary-btn" id="fsVideo" type="button">全屏播放</button>
          ${job.video_url ? `<button class="secondary-btn" id="copyVideoLink" type="button">复制原始链接</button>` : ""}
        </div>
        <p class="result-hint">成片下载链接的签名有效期为 30 天，建议取得后尽快转存。</p>`;
      const shell = body.querySelector(".video-shell");
      $("#fsVideo").addEventListener("click", () => toggleVideoFullscreen(shell));
      shell.querySelector(".shell-exit").addEventListener("click", () => exitVideoFullscreen(shell));
      const copyButton = $("#copyVideoLink");
      if (copyButton) {
        copyButton.addEventListener("click", () => copyText(job.video_url, "原始链接已复制"));
      }
    } else if (job.video_url) {
      body.innerHTML = `<div class="external-card">
        <strong>成片已生成</strong>
        <p>本地转存未完成，可直接通过原始链接下载并转存。</p>
        <a class="primary-btn small" href="${escAttr(job.video_url)}" target="_blank" rel="noopener">打开成片链接</a>
      </div>`;
    } else {
      body.innerHTML = `<div class="result-error"><strong>未取得成片</strong>请查看制作进度中的消息记录。</div>`;
    }
    return;
  }

  const downloading = job.stage === "downloading";
  const waiting = job.waiting;
  meta.textContent = waiting ? "等待中" : "生成中";
  body.innerHTML = `<div class="result-placeholder">
    <div class="render-orb"><span></span></div>
    <strong>${downloading ? "正在下载成片" : waiting ? "仍在制作中，请耐心等待" : "正在生成成片"}</strong>
    <p>${esc(job.stage_detail || "已提交制作，等待 Agent 返回画面与配音。")}</p>
    <div class="elapsed">已用时 <b id="elapsedText">--:--</b></div>
  </div>`;
  tickElapsed();
}

function renderResultPrompt(job) {
  const card = $("#resultPromptCard");
  const text = $("#resultPrompt");
  if (!card || !text) return;
  const input = $("#resultPromptInput");
  const editBtn = $("#editPrompt");
  const confirmBtn = $("#confirmPrompt");
  const saveBtn = $("#savePrompt");
  const prompt = job.full_prompt || "";
  const awaiting = job.status === "running" && job.stage === "awaiting_confirm";
  const retryable = job.status === "failed" || job.status === "cancelled";
  if (!awaiting && !retryable) {
    state.editingPrompt = false;
    state.promptDraft = "";
  }
  const canEdit = awaiting || (retryable && Boolean(prompt));
  card.classList.toggle("hidden", !prompt && !awaiting);
  editBtn.classList.toggle("hidden", !canEdit);
  saveBtn.classList.toggle("hidden", !(state.editingPrompt && canEdit));
  saveBtn.disabled = state.savingPrompt;
  saveBtn.textContent = state.savingPrompt ? "保存中…" : "仅保存";
  confirmBtn.classList.toggle("hidden", !(awaiting || (retryable && state.editingPrompt)));
  editBtn.textContent = state.editingPrompt ? "取消编辑" : "编辑";
  confirmBtn.disabled = state.confirmingPrompt;
  confirmBtn.textContent = state.confirmingPrompt
    ? "正在提交…"
    : awaiting
      ? "确认并发起请求"
      : "保存并重试";
  if (state.editingPrompt) {
    text.classList.add("hidden");
    input.classList.remove("hidden");
    if (input.value !== state.promptDraft) input.value = state.promptDraft;
  } else {
    input.classList.add("hidden");
    text.classList.remove("hidden");
    text.textContent = prompt;
  }
}

function bindPromptActions() {
  const editBtn = $("#editPrompt");
  const confirmBtn = $("#confirmPrompt");
  const saveBtn = $("#savePrompt");
  const input = $("#resultPromptInput");
  if (editBtn) {
    editBtn.addEventListener("click", () => {
      const job = state.currentJob;
      if (!job) return;
      if (state.editingPrompt) {
        state.editingPrompt = false;
        state.promptDraft = "";
      } else {
        state.editingPrompt = true;
        state.promptDraft = job.full_prompt || "";
      }
      renderResultPrompt(job);
    });
  }
  if (input) {
    input.addEventListener("input", () => {
      state.promptDraft = input.value;
    });
  }
  if (confirmBtn) {
    confirmBtn.addEventListener("click", confirmPromptAndSubmit);
  }
  if (saveBtn) {
    saveBtn.addEventListener("click", savePromptOnly);
  }
}

async function savePromptOnly() {
  const job = state.currentJob;
  if (!job || state.savingPrompt) return;
  const prompt = (state.editingPrompt ? state.promptDraft : job.full_prompt || "").trim();
  if (!prompt) {
    toast("Prompt 内容不能为空", "error");
    return;
  }
  state.savingPrompt = true;
  renderResultPrompt(job);
  try {
    const form = new FormData();
    form.append("prompt", prompt);
    const updated = await api(`/api/jobs/${encodeURIComponent(job.id)}/prompt`, {
      method: "POST",
      body: form,
    });
    state.editingPrompt = false;
    state.promptDraft = "";
    state.savingPrompt = false;
    applyJob({ ...updated, full_prompt: updated.full_prompt || prompt });
    toast("Prompt 已保存");
  } catch (error) {
    state.savingPrompt = false;
    renderResultPrompt(state.currentJob || job);
    toast(error.message, "error");
  }
}

async function confirmPromptAndSubmit() {
  const job = state.currentJob;
  if (!job || state.confirmingPrompt) return;
  const awaiting = job.status === "running" && job.stage === "awaiting_confirm";
  const retryable = job.status === "failed" || job.status === "cancelled";
  if (!awaiting && !retryable) return;
  const prompt = (state.editingPrompt ? state.promptDraft : job.full_prompt || "").trim();
  if (!prompt) {
    toast("Prompt 内容不能为空", "error");
    return;
  }
  if (retryable) {
    state.editingPrompt = false;
    state.promptDraft = "";
    await retryJobById(job.id, prompt);
    return;
  }
  state.confirmingPrompt = true;
  renderResultPrompt(job);
  try {
    const form = new FormData();
    form.append("prompt", prompt);
    const updated = await api(`/api/jobs/${encodeURIComponent(job.id)}/confirm`, {
      method: "POST",
      body: form,
    });
    state.editingPrompt = false;
    state.promptDraft = "";
    state.confirmingPrompt = false;
    applyJob({ ...updated, full_prompt: updated.full_prompt || prompt });
    toast("已提交制作请求");
    loadJobs();
  } catch (error) {
    state.confirmingPrompt = false;
    renderResultPrompt(state.currentJob || job);
    toast(error.message, "error");
  }
}

async function retryCurrentJob() {
  const job = state.currentJob;
  if (!job || (job.status !== "failed" && job.status !== "cancelled") || state.retrying) return;
  const button = $("#retryJob");
  if (button) {
    button.disabled = true;
    button.textContent = "正在重试…";
  }
  await retryJobById(job.id);
}

function bindCopyPrompt() {
  const button = $("#copyPrompt");
  if (!button) return;
  button.addEventListener("click", () => {
    const job = state.currentJob;
    if (!job) return;
    const text = state.editingPrompt ? state.promptDraft : job.full_prompt;
    if (text) {
      copyText(text, "完整 Prompt 已复制");
    }
  });
}

function toggleVideoFullscreen(shell) {
  if (shell.classList.contains("is-fullscreen")) {
    exitVideoFullscreen(shell);
    return;
  }
  shell.classList.add("is-fullscreen");
  document.body.classList.add("video-fs-open");
}

function exitVideoFullscreen(shell) {
  shell.classList.remove("is-fullscreen");
  document.body.classList.remove("video-fs-open");
}

function renderReply(job) {
  const visible = Boolean(job.session_id) && job.status === "running" && job.stage !== "awaiting_confirm";
  $("#replyCard").classList.toggle("hidden", !visible);
}

function renderLive(job) {
  const indicator = $("#liveIndicator");
  const live = job.status === "running";
  indicator.classList.toggle("off", !live);
  indicator.innerHTML = `<span class="pulse"></span>${live ? "实时" : "已结束"}`;
}

function tickElapsed() {
  const node = $("#elapsedText");
  if (!node || !state.currentJob) return;
  if (state.currentJob.status === "completed" || state.currentJob.status === "failed" || state.currentJob.status === "cancelled") return;
  node.textContent = fmtElapsed(state.currentJob.created_at);
}

function highlightActiveJob() {
  document.querySelectorAll(".job-entry").forEach((entry) => {
    const button = $(".job-item", entry);
    const active = Boolean(state.currentJob) && button && button.dataset.id === state.currentJob.id;
    entry.classList.toggle("active", active);
    if (button) button.classList.toggle("active", active);
  });
}

function bindCopySession() {
  $("#copySession").addEventListener("click", () => {
    if (state.currentJob && state.currentJob.session_id) {
      copyText(state.currentJob.session_id, "会话 ID 已复制");
    }
  });
}

function bindCancel() {
  $("#cancelJob").addEventListener("click", async () => {
    const job = state.currentJob;
    if (!job || (job.status !== "queued" && job.status !== "running")) return;
    if (!window.confirm("确定取消该任务吗？取消后将停止生成且无法恢复。")) return;
    state.cancelling = true;
    renderHeader(job);
    try {
      const updated = await api(`/api/jobs/${encodeURIComponent(job.id)}/cancel`, {
        method: "POST",
      });
      applyJob(updated);
      await loadJobs();
      toast("任务已取消");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      state.cancelling = false;
      if (state.currentJob) renderHeader(state.currentJob);
    }
  });
}

/* ------------------------------------------------------------------ SSE */

function connectStream(id) {
  closeStream();
  const source = new EventSource(`/api/jobs/${encodeURIComponent(id)}/stream?after=${state.lastRev}`);
  state.es = source;

  source.addEventListener("job", (event) => {
    applyJob(JSON.parse(event.data));
  });

  source.addEventListener("event", (event) => {
    const payload = JSON.parse(event.data);
    if (!payload || !payload.event_id) return;
    state.events.set(payload.event_id, payload);
    state.lastRev = Math.max(state.lastRev, Number(payload.rev) || 0);
    scheduleTimelineRender();
  });

  source.addEventListener("done", (event) => {
    applyJob(JSON.parse(event.data));
    closeStream();
    loadJobs();
  });

  source.onerror = () => {
    if (state.currentJob && state.currentJob.status === "running") {
      scheduleSnapshot(id);
    }
  };
}

function applyJob(job) {
  if (!job || !state.currentJob || job.id !== state.currentJob.id) return;
  state.currentJob = { ...state.currentJob, ...job };
  renderAll();
}

function scheduleSnapshot(id) {
  if (state.snapshotTimer) return;
  state.snapshotTimer = setTimeout(async () => {
    state.snapshotTimer = null;
    if (!state.currentJob || state.currentJob.id !== id) return;
    try {
      const job = await api(`/api/jobs/${encodeURIComponent(id)}`);
      applyJob(job);
    } catch (error) {
      /* EventSource 会继续自动重连 */
    }
  }, 3000);
}

function closeStream() {
  if (state.es) {
    state.es.close();
    state.es = null;
  }
  if (state.snapshotTimer) {
    clearTimeout(state.snapshotTimer);
    state.snapshotTimer = null;
  }
}

/* ------------------------------------------------------------------ 补充说明 */

const REPLY_MAX_FILES = 5;

function renderReplyFiles() {
  const list = $("#replyFiles");
  if (!state.replyFiles.length) {
    list.classList.add("hidden");
    list.innerHTML = "";
    return;
  }
  list.classList.remove("hidden");
  list.innerHTML = state.replyFiles
    .map(
      (file, index) => `
      <span class="reply-file">
        <span class="reply-file-name" title="${escAttr(file.name)}">${esc(file.name)}</span>
        <span class="reply-file-size">${fmtBytes(file.size)}</span>
        <button type="button" class="reply-file-remove" data-index="${index}" aria-label="移除附件">×</button>
      </span>`
    )
    .join("");
}

function bindReply() {
  $("#replyFileInput").addEventListener("change", (event) => {
    const incoming = Array.from(event.target.files || []);
    for (const file of incoming) {
      if (state.replyFiles.length >= REPLY_MAX_FILES) {
        toast(`最多附加 ${REPLY_MAX_FILES} 份材料`, "error");
        break;
      }
      const duplicated = state.replyFiles.some(
        (item) => item.name === file.name && item.size === file.size
      );
      if (duplicated) continue;
      state.replyFiles.push(file);
    }
    event.target.value = "";
    renderReplyFiles();
  });

  $("#replyFiles").addEventListener("click", (event) => {
    const button = event.target.closest(".reply-file-remove");
    if (!button) return;
    state.replyFiles.splice(Number(button.dataset.index), 1);
    renderReplyFiles();
  });

  $("#replyBtn").addEventListener("click", async () => {
    if (!state.currentJob) return;
    const text = $("#replyInput").value.trim();
    if (!text && !state.replyFiles.length) {
      toast("请输入补充内容或上传材料", "error");
      return;
    }
    const formData = new FormData();
    formData.append("text", text);
    state.replyFiles.forEach((file) => formData.append("materials", file));
    const button = $("#replyBtn");
    button.disabled = true;
    button.textContent = "提交中…";
    try {
      const job = await api(`/api/jobs/${encodeURIComponent(state.currentJob.id)}/reply`, {
        method: "POST",
        body: formData,
      });
      applyJob(job);
      $("#replyInput").value = "";
      state.replyFiles = [];
      renderReplyFiles();
      toast("补充说明已提交，继续制作");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "提交补充说明";
    }
  });
}
