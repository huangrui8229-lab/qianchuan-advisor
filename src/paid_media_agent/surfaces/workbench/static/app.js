"use strict";

const $ = (selector) => document.querySelector(selector);
const paths = {
  plus: '<path d="M12 5v14M5 12h14"/>',
  chat: '<path d="M20 11.5a8 8 0 0 1-8 8H5l-3 3v-11a9 9 0 0 1 18 0Z"/><path d="M7 9h10M7 13h7"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5"/>',
  check: '<rect x="4" y="3" width="16" height="18" rx="3"/><path d="m8 12 3 3 5-6"/>',
  chart: '<path d="M3 3v18h18M7 15l4-5 4 3 6-8"/>',
  funnel: '<path d="M3 4h18l-7 8v7l-4 2v-9Z"/>',
  spark: '<path d="m12 3 2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4Z"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
  send: '<path d="M12 20V4m-6 6 6-6 6 6"/>',
  paperclip: '<path d="m8 12 6-6a3 3 0 0 1 4 4l-8 8a5 5 0 0 1-7-7l9-9M6 14l7-7"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  download: '<path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Zm0 0v6h6M8 13h8M8 17h6"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4M12 14v3"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
};

function icon(name) {
  const span = document.createElement("span");
  span.className = "icon";
  span.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.file}</svg>`;
  return span;
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

for (const element of document.querySelectorAll("[data-icon]")) {
  element.replaceChildren(icon(element.dataset.icon).firstChild);
}

const state = {
  datasets: [], conversations: [], actions: [], messages: [],
  datasetId: localStorage.getItem("paid-media-dataset") || "sample-qianchuan",
  conversationId: null, busy: false, view: "diagnose", filter: "all", savingMessage: null,
};

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "请求未完成，请检查输入后重试。";
    throw new Error(detail);
  }
  return data;
}

function post(path, body, method = "POST") {
  return api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

let toastTimer;
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("#toast").classList.add("hidden"), 3500);
}

function switchView(view) {
  state.view = view;
  for (const name of ["diagnose", "upload", "actions"]) {
    $(`#${name}-view`).classList.toggle("hidden", name !== view);
  }
  document.querySelectorAll("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  $("#page-title").textContent = { diagnose: "投放诊断", upload: "数据上传", actions: "行动记录" }[view];
  $("#sidebar").classList.remove("open");
  if (view === "actions") renderActions();
}

function selectDataset(id) {
  state.datasetId = id;
  localStorage.setItem("paid-media-dataset", id);
  $("#dataset-select").value = id;
}

function showComparisonControls(reset = false) {
  const dataset = state.datasets.find((item) => item.id === state.datasetId);
  const panel = $("#qc-scope"), select = $("#qc-product");
  panel.classList.toggle("hidden", !dataset?.products);
  $("#general-prompts").classList.toggle("hidden", Boolean(dataset?.products));
  $("#qc-prompts").classList.toggle("hidden", !dataset?.products);
  if (!dataset?.products || (!reset && panel.dataset.report === dataset.id)) return;
  panel.dataset.report = dataset.id;
  panel.open = false;
  const entries = Object.entries(dataset.products);
  select.replaceChildren(new Option("随问题识别", ""), new Option("整份报表（全部计划）", "__all_plans__"));
  const seen = new Set(), duplicates = new Set();
  for (const [, name] of entries) {
    if (seen.has(name)) duplicates.add(name);
    seen.add(name);
  }
  for (const [id, name] of entries) {
    select.add(new Option(duplicates.has(name) ? name + " · " + id : name, id));
  }
  for (const input of [$("#qc-after"), $("#qc-before")]) {
    input.min = dataset.start;
    input.max = dataset.end;
    input.value = "";
  }
  $("#qc-date-help").textContent = `这份日报覆盖 ${dataset.start} 至 ${dataset.end}，一次比较两天。`;
  updateScopeSummary();
}

function updateScopeSummary() {
  const product = $("#qc-product"), after = $("#qc-after").value, before = $("#qc-before").value;
  const selected = Boolean(product.value || after || before);
  const item = product.value ? product.selectedOptions[0].textContent : "商品随问题识别";
  let dates = "日期随问题识别";
  if (after || before) dates = `${after || "待选日期"} 比 ${before || "待选对比日"}`;
  $("#qc-summary").textContent = selected ? item + " · " + dates : "商品和日期随问题识别";
  $("#qc-reset").hidden = !selected;
  $("#qc-error").classList.add("hidden");
  const example = $("#qc-example");
  if (selected) {
    const scope = product.value === "__all_plans__" || !product.value ? "整份报表" : product.selectedOptions[0].textContent;
    example.dataset.prompt = `${scope}${after && before ? after + " 比 " + before : "最新记录日比前一天"}，每单广告费变化了多少？`;
  } else {
    example.dataset.prompt = state.datasetId === "sample-qianchuan"
      ? "组合装周六比周五每单多花了多少钱？"
      : "比较整份报表最新记录日和前一天的每单广告费。";
  }
}

function validComparisonDates() {
  const panel = $("#qc-scope");
  if (panel.classList.contains("hidden")) return true;
  const after = $("#qc-after"), before = $("#qc-before");
  let message, field;
  for (const input of [after, before]) {
    if (!input.validity.valid) {
      field = input;
      message = "请选择日报覆盖范围内的完整日期。";
      break;
    }
  }
  if (!field && Boolean(after.value) !== Boolean(before.value)) {
    field = after.value ? before : after;
    message = after.value ? "再选一个较早的日期，跟这一天比。" : "再选一个较晚的日期，作为想看的那一天。";
  }
  if (!field && after.value && before.value >= after.value) {
    field = before;
    message = "用来比较的日期要早于你想看的那一天。";
  }
  if (!field) return true;
  panel.open = true;
  $("#qc-error").textContent = message;
  $("#qc-error").classList.remove("hidden");
  field.focus();
  return false;
}

function newDiagnosis(datasetId = state.datasetId) {
  if (state.busy) return toast("当前诊断完成后即可开启新对话。");
  state.conversationId = null;
  state.messages = [];
  selectDataset(datasetId);
  showComparisonControls(true);
  renderMessages();
  renderHistory();
  switchView("diagnose");
  $("#question").focus();
}

async function refresh() {
  const data = await api("/api/state?platform=qianchuan");
  state.datasets = data.datasets;
  state.conversations = data.conversations;
  state.actions = data.actions;
  $("#mode-text").textContent = data.model_configured ? "Agent 已配置" : "规则诊断";
  $("#mode").classList.toggle("connected", data.model_configured);
  $("#mode").title = data.model_configured ? "对话使用后台配置的模型与分析工具" : "后台模型未配置，当前使用确定性指标诊断";
  $("#composer-note").textContent = data.model_configured ? "基于所选报表分析，建议可保存后持续跟进。" : "当前为规则诊断，指标由本地代码计算。";
  const select = $("#dataset-select");
  select.replaceChildren();
  for (const dataset of state.datasets) {
    const option = node("option", "", `${dataset.name}${dataset.sample ? " · 模拟数据" : ""} · ${dataset.start} 至 ${dataset.end}`);
    option.value = dataset.id;
    select.append(option);
  }
  selectDataset(state.datasets.some((dataset) => dataset.id === state.datasetId)
    ? state.datasetId : state.datasets[0]?.id || "");
  showComparisonControls();
  $("#dataset-count").textContent = state.datasets.length;
  $("#action-count").textContent = state.actions.length || "";
  renderHistory();
  renderDatasets();
  renderReferences(data.references || []);
  if (state.view === "actions") renderActions();
}

function renderHistory() {
  const list = $("#history-list");
  list.replaceChildren();
  if (!state.conversations.length) list.append(node("span", "muted history-empty", "你的诊断会保存在这里"));
  for (const conversation of state.conversations) {
    const button = node("button", conversation.id === state.conversationId ? "active" : "", conversation.title);
    button.title = conversation.title;
    button.addEventListener("click", () => loadConversation(conversation.id));
    list.append(button);
  }
}

async function loadConversation(id) {
  if (state.busy) return toast("请等待当前诊断完成。");
  try {
    const conversation = await api(`/api/conversations/${encodeURIComponent(id)}`);
    state.conversationId = conversation.id;
    state.messages = conversation.messages;
    selectDataset(conversation.dataset_id);
    showComparisonControls(true);
    renderMessages();
    renderHistory();
    switchView("diagnose");
  } catch (error) { toast(error.message); }
}

function money(value, currency = "USD") {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2, minimumFractionDigits: 2 }).format(Number(value)) + " " + currency;
}

function number(value) {
  return value == null ? "—" : new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(Number(value));
}

function formatMetric(key, value, currency) {
  if (value == null) return "—";
  if (["ctr", "cvr"].includes(key)) return (Number(value) * 100).toFixed(2) + "%";
  if (["spend", "cpa", "cpc"].includes(key)) return money(value, currency);
  if (key === "roas") return Number(value).toFixed(2);
  return number(value);
}

function evidencePanel(facts, sample) {
  const details = node("details", "evidence");
  const summary = node("summary");
  summary.append(node("span", "", "查看数据依据"), node("span", "", facts.platform + (sample ? " · 模拟数据" : " · 上传报表")));
  const body = node("div", "evidence-body");
  if (facts.product_name) body.append(node("strong", "", facts.product_name + " · 归因支付订单"));
  body.append(node("div", "evidence-window", `${facts.window.start} — ${facts.window.end}  /  对比 ${facts.window.previous_start} — ${facts.window.previous_end}`));
  const grid = node("div", "metrics-grid");
  const metrics = facts.product_name
    ? [["spend", "实际消耗"], ["conversions", "归因支付单数"], ["cpa", "每单广告费"], ["cpc", "每次点击成本"]]
    : [["spend", "消耗"], ["cpa", "CPA"], ["ctr", "CTR"], ["cvr", "CVR"]];
  for (const [key, label] of metrics) {
    const metric = node("div");
    metric.append(node("div", "metric-label", label), node("div", "metric-value", formatMetric(key, facts.current[key], facts.currency)));
    const current = facts.current[key], previous = facts.previous[key];
    let change = "上期数据不足";
    let direction = "";
    if (current != null && previous != null && Number(previous) !== 0) {
      const delta = (Number(current) / Number(previous) - 1) * 100;
      direction = delta > 0 ? "up" : "down";
      change = `较上期 ${delta > 0 ? "+" : ""}${delta.toFixed(1)}%`;
    }
    if (facts.product_name) metric.append(node("div", "metric-label", "对比日 " + formatMetric(key, previous, facts.currency)));
    metric.append(node("div", `metric-change ${direction}`, change));
    grid.append(metric);
  }
  body.append(grid);
  const days = facts.expected_days || 7;
  const note = `日覆盖 ${facts.coverage}/${days}，上期 ${facts.previous_coverage}/${days}。缺失指标显示为「—」。`;
  if (facts.product_name && !facts.cutoff_declared) body.append(node("p", "evidence-note", "支付数据的回补截止日尚未确认。"));
  body.append(node("p", "evidence-note", note));
  details.append(summary, body);
  return details;
}

function merchantComparison(message) {
  const reply = message.merchant, facts = message.evidence;
  const content = node("div", "merchant-reply");
  content.append(node("p", "merchant-headline", reply.headline));
  content.append(node("h3", "merchant-step", "下一步"), node("p", "", reply.next_step));
  const table = node("table", "daily-comparison");
  const caption = node("caption", "", "每日数据对比");
  caption.append(node("span", "comparison-scope", facts.product_name + (message.sample ? " · 模拟数据" : "")));
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const title of ["", facts.window.previous_start, facts.window.start, "变化"]) {
    const cell = node("th", "", title);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  for (const [label, ...values] of reply.rows) {
    const row = body.insertRow();
    const heading = node("th", "", label);
    heading.scope = "row";
    row.append(heading);
    for (const value of values) row.insertCell().textContent = value;
  }
  const wrap = node("div", "comparison-scroll");
  wrap.append(table);
  const notes = node("details", "merchant-notes");
  notes.append(node("summary", "", "查看每日数据对比与说明"), wrap);
  if (reply.goal_label) notes.append(node("p", "", "你定的条件 · " + reply.goal_label));
  for (const note of reply.details) notes.append(node("p", "", note));
  if (message.historic) {
    const original = node("details", "merchant-notes");
    original.append(node("summary", "", "查看当时的原回答"), renderAnswer(message.text));
    notes.append(original);
  }
  content.append(notes);
  return content;
}

function renderAnswer(text) {
  const content = node("div", "answer-text");
  // Render only text and emphasis. Uploaded or model-provided HTML is always treated as text.
  for (const block of text.split(/\n\s*\n/)) {
    const paragraph = node("p");
    for (const [index, part] of block.split("**").entries()) {
      paragraph.append(index % 2 ? node("strong", "", part) : document.createTextNode(part));
    }
    content.append(paragraph);
  }
  return content;
}

function renderMessages() {
  const list = $("#messages");
  list.replaceChildren();
  $("#diagnose-view").classList.toggle("has-messages", Boolean(state.messages.length));
  for (const message of state.messages) {
    const article = node("article", `message ${message.role === "user" ? "user-message" : "assistant-message"}`);
    if (message.role === "user") {
      article.append(node("div", "user-bubble", message.text));
    } else {
      const heading = node("div", "assistant-heading");
      heading.append(node("span", "brand-mark", "↗"), node("span", "", "投放助手"), node("span", "message-mode", message.mode === "agent" ? "Agent 分析" : "规则诊断"));
      article.append(heading);
      if (message.merchant) article.append(merchantComparison(message));
      else article.append(renderAnswer(message.text), evidencePanel(message.evidence, message.sample));
      const actions = node("div", "message-actions");
      const saved = state.actions.some((action) => action.message_id === message.id);
      const save = node("button", "save-action");
      save.append(icon("check"), document.createTextNode(saved ? "查看已保存行动" : "保存行动"));
      save.addEventListener("click", () => saved ? switchView("actions") : openAction(message));
      actions.append(save, node("span", "message-data-tag", message.sample ? "模拟数据" : "上传数据"));
      article.append(actions);
    }
    list.append(article);
  }
  if (state.busy) {
    const thinking = node("div", "thinking");
    thinking.append(node("span", "thinking-dot"), node("span", "", "正在比较报表里的数字…"));
    list.append(thinking);
  }
  list.scrollTop = list.scrollHeight;
}

async function sendQuestion(event) {
  event?.preventDefault();
  const input = $("#question");
  const text = input.value.trim();
  if (!text || state.busy) return;
  if (!validComparisonDates()) return;
  if (!state.datasetId) return toast("请先选择或上传一份报表。");
  state.busy = true;
  const previousMessages = [...state.messages];
  state.messages.push({ role: "user", text });
  input.value = "";
  for (const selector of ["#send", "#dataset-select", "#new-chat", "#qc-fields"]) $(selector).disabled = true;
  renderMessages();
  try {
    const scope = $("#qc-scope").classList.contains("hidden") ? {} : {
      product_id: $("#qc-product").value || null,
      observation_day: $("#qc-after").value || null,
      baseline_day: $("#qc-before").value || null,
    };
    const result = await post("/api/chat", {
      ...scope,
      text, dataset_id: state.datasetId, conversation_id: state.conversationId, request_id: crypto.randomUUID(),
    });
    state.conversationId = result.conversation.id;
    state.messages = result.conversation.messages;
    await refresh();
  } catch (error) {
    state.messages = previousMessages;
    input.value = text;
    if (!$("#qc-scope").classList.contains("hidden")) $("#qc-scope").open = true;
    toast(error.message);
  } finally {
    state.busy = false;
    for (const selector of ["#send", "#dataset-select", "#new-chat", "#qc-fields"]) $(selector).disabled = false;
    renderMessages();
    input.focus();
  }
}

function renderReferences(references) {
  const list = $("#reference-list");
  list.replaceChildren();
  $("#reference-section").classList.toggle("hidden", !references.length);
  for (const ref of references) {
    const details = node("details", "reference-case");
    details.append(node("summary", "", ref.name + " · " + ref.start + " 至 " + ref.end));
    if (ref.note) details.append(node("p", "reference-note", ref.note));
    const table = node("table");
    const head = table.createTHead().insertRow();
    for (const column of ref.columns) head.append(node("th", "", column));
    const body = table.createTBody();
    for (const row of ref.rows) {
      const tr = body.insertRow();
      for (const value of row) tr.insertCell().textContent = value;
    }
    const scroll = node("div", "reference-scroll");
    scroll.append(table);
    details.append(scroll);
    if (ref.source.startsWith("https://github.com/")) {
      const link = node("a", "", "核对发布者的数据");
      link.href = ref.source;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      details.append(link);
    }
    list.append(details);
  }
}

function renderDatasets() {
  const list = $("#dataset-list");
  list.replaceChildren();
  $("#report-count").textContent = `${state.datasets.length} 份报表`;
  for (const dataset of state.datasets) {
    const row = node("article", "dataset-row");
    const file = node("div", "dataset-file-icon");
    file.append(icon("file"));
    const description = node("div", "dataset-description");
    description.append(node("strong", "", dataset.name));
    if (dataset.sample) description.append(node("span", "sample-tag", "模拟数据"));
    description.append(node("p", "", `${dataset.platform} · ${dataset.currency} · ${dataset.start} — ${dataset.end} · ${dataset.rows} 行 / ${dataset.campaigns} 个计划`));
    const use = node("button", "button secondary", "开始诊断");
    use.addEventListener("click", () => newDiagnosis(dataset.id));
    row.append(file, description, use);
    list.append(row);
  }
}

async function uploadReport(event) {
  event.preventDefault();
  if (state.busy) return toast("请等待当前诊断完成后导入新数据。");
  const file = $("#report-file").files[0];
  if (!file) return;
  const errorBox = $("#upload-error");
  errorBox.classList.add("hidden");
  const submit = $("#upload-submit");
  submit.disabled = true;
  submit.textContent = "正在校验并导入…";
  try {
    if (file.size > 5 * 1024 * 1024) throw new Error("文件最大为 5 MB。");
    const data = new FormData();
    data.append("file", file);
    data.append("platform", "qianchuan");
    data.append("currency", "CNY");
    const dataset = await api("/api/uploads", { method: "POST", body: data });
    await refresh();
    newDiagnosis(dataset.id);
    $("#question").value = dataset.products ? "请比较整份报表最近记录日与前一天的每单广告费。" : "请分析这份报表的 CPA、CTR 和 CVR，说明优先排查的问题及数据缺口。";
    toast(`已导入 ${dataset.rows} 行数据，可以开始诊断`);
    $("#upload-form").reset();
    $("#file-name").textContent = "点击选择，或拖入广告报表";
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.classList.remove("hidden");
  } finally {
    submit.disabled = false;
    submit.textContent = "导入并诊断";
  }
}

function openAction(message) {
  state.savingMessage = message;
  $("#action-title").value = message.action_title;
  $("#action-detail").value = "";
  $("#action-metric").value = message.merchant ? "每单广告费、支付订单" : "CPA、转化量";
  if (["volume", "spend", "impressions"].includes(message.merchant?.topic)) {
    $("#action-metric").value = "广告花费、展示次数、支付订单";
  }
  if (message.merchant?.topic === "planning") {
    $("#action-title").value = message.evidence.product_name + (message.evidence.goal.trial ? " · 跟进素材测试条件" : " · 核对加预算的条件");
    $("#action-detail").value = message.merchant.next_step;
    $("#action-metric").value = message.evidence.goal.trial ? "支付投产、素材测试累计花费" : "支付投产";
  }
  $("#action-date").value = "";
  $("#action-error").classList.add("hidden");
  $("#action-dialog").showModal();
}

async function saveAction(event) {
  event.preventDefault();
  const button = $("#action-submit");
  button.disabled = true;
  try {
    await post("/api/actions", {
      message_id: state.savingMessage.id, conversation_id: state.conversationId,
      title: $("#action-title").value.trim(), detail: $("#action-detail").value.trim(),
      metric: $("#action-metric").value.trim(), review_date: $("#action-date").value,
    });
    await refresh();
    $("#action-dialog").close();
    renderMessages();
    toast("已保存到行动记录");
  } catch (error) {
    $("#action-error").textContent = error.message;
    $("#action-error").classList.remove("hidden");
  } finally { button.disabled = false; }
}

function openReview(action) {
  const form = $("#review-form");
  form.reset();
  form.dataset.actionId = action.id;
  $("#review-goal").textContent = action.goal_label + " · 原报表基准日 " + action.window.start;
  const reports = state.datasets.filter((d) => d.products && d.sample === action.sample &&
    d.end > action.window.start && (action.product_id === "__all_plans__" || Object.hasOwn(d.products, action.product_id)));
  const select = $("#review-report");
  select.replaceChildren(new Option(reports.length ? "请选择日报" : "先上传覆盖执行后完整一天的同店千川日报", ""));
  for (const d of reports) select.add(new Option(d.name + " · " + d.start + " 至 " + d.end + (d.sample ? " · 模拟数据" : ""), d.id));
  $("#review-spend-label").hidden = !action.goal.trial;
  $("#review-spend").disabled = !action.goal.trial;
  $("#review-error").classList.add("hidden");
  $("#review-submit").disabled = !reports.length;
  $("#review-dialog").showModal();
}

async function submitReview(event) {
  event.preventDefault();
  const button = $("#review-submit"), spend = $("#review-spend");
  button.disabled = true;
  try {
    await post("/api/actions/" + $("#review-form").dataset.actionId + "/review", {
      dataset_id: $("#review-report").value, implemented_on: $("#review-implemented").value,
      observed_on: $("#review-day").value, same_shop: $("#review-confirm").checked,
      trial_spend: !spend.disabled && spend.value ? spend.value : null,
    });
    await refresh();
    $("#review-dialog").close();
    toast("已保存复查结果");
  } catch (error) {
    $("#review-error").textContent = error.message;
    $("#review-error").classList.remove("hidden");
  } finally { button.disabled = false; }
}

function renderActions() {
  const list = $("#actions-list");
  list.replaceChildren();
  const filtered = state.actions.filter((action) => state.filter === "all" || action.status === state.filter);
  if (!filtered.length) {
    const empty = node("div", "empty-state");
    empty.append(icon("check"), node("h2", "", "让每次调整都有迹可循"), node("p", "", "在诊断结果中保存一条行动，就能在这里跟进行动与复盘基准。"));
    const button = node("button", "button secondary", "去投放诊断");
    button.addEventListener("click", () => switchView("diagnose"));
    empty.append(button);
    list.append(empty);
  }
  for (const action of filtered) {
    const card = node("article", "action-card");
    const heading = node("div", "action-card-header");
    const select = node("select");
    select.setAttribute("aria-label", "行动状态");
    for (const [value, label] of [["planned", "待开始"], ["in_progress", "进行中"], ["completed", "已完成"]]) {
      const option = node("option", "", label);
      option.value = value;
      select.append(option);
    }
    select.value = action.status;
    select.addEventListener("change", async () => {
      select.disabled = true;
      try {
        await post(`/api/actions/${action.id}`, { status: select.value }, "PATCH");
        await refresh();
      } catch (error) {
        select.value = action.status;
        toast(error.message);
      } finally { select.disabled = false; }
    });
    heading.append(node("h2", "", action.title), select);
    card.append(heading);
    if (action.detail) card.append(node("p", "action-detail", action.detail));
    if (action.goal_label) card.append(node("p", "action-detail", "当时定的条件 · " + action.goal_label));
    const meta = node("div", "action-meta");
    meta.append(node("span", "", `观察指标 · ${action.metric || "待补充"}`), node("span", "", `复盘日期 · ${action.review_date || "待安排"}`));
    const currency = action.currency || state.datasets.find((dataset) => dataset.id === action.dataset_id)?.currency || "USD";
    if (action.window) card.append(node("div", "action-baseline", `${action.product_name} · 对比日 ${action.window.previous_start} / 观察日 ${action.window.start}`));
    const baseline = action.product_id && currency === "CNY"
      ? `当时每单广告费 ${action.baseline.cpa == null ? "算不出" : number(action.baseline.cpa) + " 元"} · 支付订单 ${number(action.baseline.conversions)}`
      : `诊断基准 · CPA ${money(action.baseline.cpa, currency)} / 转化 ${number(action.baseline.conversions)}`;
    const savedReturn = action.baseline.roas == null ? "当时的支付投产算不出" :
      `当时每花 1 元广告费，对应约 ${number(action.baseline.roas)} 元支付金额`;
    card.append(meta, node("div", "action-baseline", action.goal ? savedReturn : baseline));
    if (action.review) {
      card.append(node("h3", "", "最近一次复查"), node("p", "action-detail",
        `执行日 ${action.review.implemented_on} · 复查日 ${action.review.observed_on} · ${action.review.dataset_name}`));
      for (const note of action.review.notes) card.append(node("p", "action-baseline", note));
    }
    const footer = node("div", "action-card-footer");
    footer.append(node("span", "", action.dataset_name + (action.sample ? " · 模拟数据" : "")));
    const back = node("button", "button secondary", "回看诊断");
    back.addEventListener("click", () => loadConversation(action.conversation_id));
    footer.append(back);
    if (action.goal) {
      const review = node("button", "button secondary", "用日报复查");
      review.addEventListener("click", () => openReview(action));
      footer.append(review);
    }
    card.append(footer);
    list.append(card);
  }
}

for (const button of document.querySelectorAll("[data-view]")) button.addEventListener("click", () => switchView(button.dataset.view));
for (const button of document.querySelectorAll("[data-prompt]")) button.addEventListener("click", () => {
  $("#question").value = button.dataset.prompt;
  sendQuestion();
});
for (const button of document.querySelectorAll("[data-filter]")) button.addEventListener("click", () => {
  state.filter = button.dataset.filter;
  document.querySelectorAll("[data-filter]").forEach((item) => item.classList.toggle("active", item === button));
  renderActions();
});
$("#new-chat").addEventListener("click", () => newDiagnosis());
$("#menu-toggle").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
$("#chat-form").addEventListener("submit", sendQuestion);
$("#question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); sendQuestion(); }
});
$("#qc-fields").addEventListener("input", updateScopeSummary);
$("#qc-reset").addEventListener("click", () => {
  for (const id of ["#qc-product", "#qc-after", "#qc-before"]) $(id).value = "";
  updateScopeSummary();
  $("#qc-scope").open = false;
  $("#question").focus();
});
$("#dataset-select").addEventListener("change", (event) => newDiagnosis(event.target.value));
$("#attach").addEventListener("click", () => { switchView("upload"); $("#report-file").click(); });
$("#upload-form").addEventListener("submit", uploadReport);
$("#report-file").addEventListener("change", () => {
  $("#file-name").textContent = $("#report-file").files[0]?.name || "点击选择，或拖入广告报表";
});
for (const eventName of ["dragenter", "dragover"]) $("#dropzone").addEventListener(eventName, () => $("#dropzone").classList.add("dragging"));
for (const eventName of ["dragleave", "drop"]) $("#dropzone").addEventListener(eventName, () => $("#dropzone").classList.remove("dragging"));
$("#action-form").addEventListener("submit", saveAction);
$("#review-form").addEventListener("submit", submitReview);
$("#review-close").addEventListener("click", () => $("#review-dialog").close());
$("#close-dialog").addEventListener("click", () => $("#action-dialog").close());
refresh().catch((error) => toast("工作台连接失败：" + error.message));
