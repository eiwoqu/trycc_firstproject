/* ── State ───────────────────────────────────────────────────────────────── */
const state = {
  messages: [],        // [{role, content}]
  config: {},          // loaded from /api/config
  models: { presets: [], custom: [] },
  tools: [],           // [{name, description, enabled}]
  enabledTools: new Set(),
  isStreaming: false,
  ws: null,
};

/* ── DOM refs ────────────────────────────────────────────────────────────── */
const $ = id => document.getElementById(id);
const chatEl      = $('chatContainer');
const inputEl     = $('userInput');
const sendBtn     = $('sendBtn');
const sidebar     = $('sidebar');
const modelBadge  = $('modelBadge');
const activeCount = $('activeToolsCount');

/* ── Init ────────────────────────────────────────────────────────────────── */
async function init() {
  await Promise.all([loadConfig(), loadModels(), loadTools()]);
  setupWebSocket();
  bindEvents();
}

/* ── API calls ───────────────────────────────────────────────────────────── */
async function loadConfig() {
  const res = await fetch('/api/config');
  state.config = await res.json();
  $('providerSelect').value  = state.config.default_provider || 'anthropic';
  $('modelSelect').value     = state.config.default_model_id  || '';
  $('systemPrompt').value    = state.config.system_prompt      || '';
  updateModelBadge();
  onProviderChange();
}

async function loadModels() {
  const res = await fetch('/api/models');
  state.models = await res.json();
  populateModelSelect();
}

async function loadTools() {
  const res = await fetch('/api/tools');
  const data = await res.json();
  state.tools = data.tools;
  state.enabledTools = new Set(state.config.enabled_tools || state.tools.map(t => t.name));
  renderToolsList();
  updateActiveToolsCount();
}

function populateModelSelect() {
  const sel   = $('modelSelect');
  const prov  = $('providerSelect').value;
  const all   = [...state.models.presets, ...state.models.custom];
  const match = all.filter(m => m.provider === prov);

  sel.innerHTML = '';
  match.forEach(m => {
    const opt = document.createElement('option');
    opt.value       = m.model_id;
    opt.textContent = m.display_name || m.model_id;
    sel.appendChild(opt);
  });

  // restore saved
  const savedId = state.config.default_model_id;
  if (savedId && match.some(m => m.model_id === savedId)) sel.value = savedId;
  updateModelBadge();
}

function renderToolsList() {
  const container = $('toolsList');
  container.innerHTML = '';
  state.tools.forEach(tool => {
    const div = document.createElement('div');
    div.className = 'tool-item';
    div.innerHTML = `
      <label>
        <input type="checkbox" data-tool="${tool.name}" ${state.enabledTools.has(tool.name) ? 'checked' : ''}>
        ${tool.name}
      </label>
      <span class="tool-desc">${tool.description.slice(0, 60)}…</span>
    `;
    div.querySelector('input').addEventListener('change', e => {
      if (e.target.checked) state.enabledTools.add(tool.name);
      else state.enabledTools.delete(tool.name);
      updateActiveToolsCount();
    });
    container.appendChild(div);
  });
}

function updateActiveToolsCount() {
  activeCount.textContent = `${state.enabledTools.size} 个启用`;
}

function updateModelBadge() {
  const id = $('modelSelect').value || state.config.default_model_id || '';
  modelBadge.textContent = id || '未选择';
}

/* ── WebSocket ───────────────────────────────────────────────────────────── */
function setupWebSocket() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  state.ws = new WebSocket(`${proto}://${location.host}/ws/chat`);

  state.ws.onclose = () => {
    setTimeout(setupWebSocket, 2000); // auto-reconnect
  };
  state.ws.onerror = () => state.ws.close();
  state.ws.onmessage = handleWsMessage;
}

let currentAssistantBubble = null;
let currentThinkingEl      = null;

function handleWsMessage(ev) {
  const event = JSON.parse(ev.data);

  if (event.type === 'text') {
    appendTextToken(event.content);

  } else if (event.type === 'tool_start') {
    appendToolEvent(event.name, event.input, null);

  } else if (event.type === 'tool_result') {
    updateLastToolEvent(event.name, event.output, event.success);
    // Prepare for next assistant message
    currentAssistantBubble = null;

  } else if (event.type === 'error') {
    appendError(event.message);
    finishStreaming();

  } else if (event.type === 'done') {
    finishStreaming();
  }
}

function appendTextToken(text) {
  if (!currentAssistantBubble) {
    // Remove typing indicator if present
    document.querySelectorAll('.typing-indicator').forEach(el => el.parentElement?.remove());

    const wrapper = document.createElement('div');
    wrapper.className = 'message assistant';
    wrapper.innerHTML = '<div class="message-role">Assistant</div>';

    const bubble = document.createElement('div');
    bubble.className = 'message-bubble';
    wrapper.appendChild(bubble);
    chatEl.appendChild(wrapper);

    currentAssistantBubble = bubble;
    // Store content in state
    state.messages.push({ role: 'assistant', content: '' });
  }

  // Accumulate in last assistant message
  const lastMsg = state.messages[state.messages.length - 1];
  if (lastMsg?.role === 'assistant') lastMsg.content += text;

  currentAssistantBubble.textContent = lastMsg?.content || '';
  scrollBottom();
}

function appendToolEvent(name, input, result) {
  const wrapper = document.createElement('div');
  wrapper.className = 'message assistant';

  const card = document.createElement('div');
  card.className = 'tool-event';
  card.dataset.toolName = name;

  const header = document.createElement('div');
  header.className = 'tool-event-header';
  header.innerHTML = `
    <span class="tool-event-icon">🔧</span>
    <span class="tool-event-name">${escHtml(name)}</span>
    <span class="tool-event-status status-running">运行中…</span>
    <span class="tool-chevron">▶</span>
  `;

  const body = document.createElement('div');
  body.className = 'tool-event-body';
  body.textContent = JSON.stringify(input, null, 2);

  header.addEventListener('click', () => {
    body.classList.toggle('open');
    card.classList.toggle('expanded');
  });

  card.appendChild(header);
  card.appendChild(body);
  wrapper.appendChild(card);
  chatEl.appendChild(wrapper);
  scrollBottom();
}

function updateLastToolEvent(name, output, success) {
  // Find last tool card with this name
  const cards = chatEl.querySelectorAll(`.tool-event[data-tool-name="${name}"]`);
  const card = cards[cards.length - 1];
  if (!card) return;

  const statusEl = card.querySelector('.tool-event-status');
  const bodyEl   = card.querySelector('.tool-event-body');
  if (statusEl) {
    statusEl.className = `tool-event-status ${success ? 'status-success' : 'status-error'}`;
    statusEl.textContent = success ? '✓ 完成' : '✗ 失败';
  }
  if (bodyEl) bodyEl.textContent = output || '';
}

function appendError(msg) {
  const div = document.createElement('div');
  div.className = 'message assistant';
  div.innerHTML = `<div class="message-bubble" style="border-color:var(--error);color:var(--error)">⚠️ ${escHtml(msg)}</div>`;
  chatEl.appendChild(div);
  scrollBottom();
}

function finishStreaming() {
  state.isStreaming = false;
  currentAssistantBubble = null;
  sendBtn.disabled = false;
  inputEl.disabled = false;
  scrollBottom();
}

/* ── Send message ────────────────────────────────────────────────────────── */
function sendMessage() {
  const text = inputEl.value.trim();
  if (!text || state.isStreaming) return;

  // Add user message to state & UI
  state.messages.push({ role: 'user', content: text });
  appendUserMessage(text);

  inputEl.value = '';
  autoResize(inputEl);

  // Show typing indicator
  appendTypingIndicator();

  state.isStreaming = true;
  sendBtn.disabled = true;
  inputEl.disabled = true;
  currentAssistantBubble = null;

  // Send via WebSocket
  const prov    = $('providerSelect').value;
  const modelId = $('modelSelect').value;
  const apiKey  = $('apiKey').value;
  const baseUrl = $('baseUrl').value;

  const payload = {
    messages: state.messages,
    provider: prov,
    model_id: modelId,
    api_key: apiKey || undefined,
    base_url: baseUrl || undefined,
    enabled_tools: [...state.enabledTools],
    system_prompt: $('systemPrompt').value,
  };

  if (state.ws?.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify(payload));
  } else {
    appendError('WebSocket 未连接，请刷新页面');
    finishStreaming();
  }
}

function appendUserMessage(text) {
  // Remove welcome screen
  const welcome = chatEl.querySelector('.welcome');
  if (welcome) welcome.remove();

  const div = document.createElement('div');
  div.className = 'message user';
  div.innerHTML = `<div class="message-role">You</div><div class="message-bubble">${escHtml(text)}</div>`;
  chatEl.appendChild(div);
  scrollBottom();
}

function appendTypingIndicator() {
  const div = document.createElement('div');
  div.className = 'message assistant';
  div.innerHTML = '<div class="typing-indicator"><div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div></div>';
  chatEl.appendChild(div);
  scrollBottom();
}

/* ── Helpers ─────────────────────────────────────────────────────────────── */
function scrollBottom() {
  chatEl.scrollTop = chatEl.scrollHeight;
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function autoResize(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 160) + 'px';
}

function onProviderChange() {
  const prov = $('providerSelect').value;
  const isLocal = prov === 'local';
  $('baseUrlLabel').style.display = isLocal ? 'flex' : 'none';
  populateModelSelect();
}

/* ── Event bindings ──────────────────────────────────────────────────────── */
function bindEvents() {
  // Sidebar toggle
  $('openSidebar').addEventListener('click',  () => sidebar.classList.remove('hidden'));
  $('closeSidebar').addEventListener('click', () => sidebar.classList.add('hidden'));

  // Send
  sendBtn.addEventListener('click', sendMessage);
  inputEl.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });
  inputEl.addEventListener('input', () => autoResize(inputEl));

  // Clear chat
  $('clearChat').addEventListener('click', () => {
    state.messages = [];
    currentAssistantBubble = null;
    chatEl.innerHTML = '';
    chatEl.innerHTML = `
      <div class="welcome">
        <div class="welcome-icon">🤖</div>
        <h2>你好！我是 AI Agent</h2>
        <p>我可以联网搜索、读写本地文件，并使用各种工具来帮助你。</p>
        <div class="welcome-tips">
          <span class="tip">💡 试试：搜索今天的新闻</span>
          <span class="tip">📁 试试：帮我写一个 Python 脚本并保存</span>
          <span class="tip">🔍 试试：查找最新的 AI 论文</span>
        </div>
      </div>`;
    bindTips();
  });

  // Provider change
  $('providerSelect').addEventListener('change', onProviderChange);
  $('modelSelect').addEventListener('change', updateModelBadge);

  // Save model config
  $('saveModelConfig').addEventListener('click', async () => {
    const prov    = $('providerSelect').value;
    const modelId = $('modelSelect').value;
    const apiKey  = $('apiKey').value;

    await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        api_keys: apiKey ? { [prov]: apiKey } : {},
        default_provider: prov,
        default_model_id: modelId,
      }),
    });
    state.config.default_provider = prov;
    state.config.default_model_id = modelId;
    updateModelBadge();
    alert('✅ 模型配置已保存');
  });

  // Save system prompt
  $('saveSystemPrompt').addEventListener('click', async () => {
    await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ system_prompt: $('systemPrompt').value }),
    });
    alert('✅ 系统提示词已保存');
  });

  // Add custom model
  $('addCustomModel').addEventListener('click', async () => {
    const name    = $('customName').value.trim();
    const prov    = $('customProvider').value;
    const modelId = $('customModelId').value.trim();
    const baseUrl = $('customBaseUrl').value.trim();

    if (!modelId) { alert('请填写模型 ID'); return; }

    const newModel = {
      provider: prov,
      model_id: modelId,
      display_name: name || modelId,
      base_url: baseUrl,
    };

    const updated = [...(state.models.custom || []), newModel];
    await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ custom_models: updated }),
    });

    state.models.custom = updated;
    populateModelSelect();
    $('customName').value = $('customModelId').value = $('customBaseUrl').value = '';
    alert('✅ 自定义模型已添加');
  });

  // Quick tips
  bindTips();

  // Hide base URL for non-local by default
  onProviderChange();
}

function bindTips() {
  chatEl.querySelectorAll('.tip').forEach(tip => {
    tip.addEventListener('click', () => {
      inputEl.value = tip.textContent.replace(/^[^\s]+\s/, ''); // strip emoji
      inputEl.focus();
      sendMessage();
    });
  });
}

/* ── Start ───────────────────────────────────────────────────────────────── */
init();
