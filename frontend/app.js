/* 哆啦A梦 AI 伴侣 v0.1 前端交互脚本 */
(() => {
  const EMOTION_LABELS = {
    neutral: "😊 日常",
    happy: "😄 开心",
    sigh: "😮‍💨 操心",
    panic: "😱 怕老鼠！",
    pocket: "🔔 掏道具",
    dorayaki: "🤤 铜锣烧",
    thinking: "🤔 思考中",
    shy: "😳 害羞",
    proud: "😎 交给我吧",
  };

  // DOM 引用
  const connStatus = document.getElementById("connStatus");
  const providerPill = document.getElementById("providerPill");
  const devicePill = document.getElementById("devicePill");
  const petModeBtn = document.getElementById("petModeBtn");
  const wakeToggleBtn = document.getElementById("wakeToggleBtn");
  const toggleSidebarBtn = document.getElementById("toggleSidebarBtn");
  const sidebar = document.getElementById("sidebar");
  const avatarStage = document.getElementById("avatarStage");
  const emotionBadge = document.getElementById("emotionBadge");
  const avatarModeSwitch = document.getElementById("avatarModeSwitch");
  const avatarStatusTip = document.getElementById("avatarStatusTip");
  const petBubble = document.getElementById("petBubble");
  const doraemonSvg = document.getElementById("doraemonSvg");
  const doraemonWrap = document.getElementById("doraemonWrap");

  const isPetMode = new URLSearchParams(window.location.search).get("mode") === "pet";
  if (isPetMode) {
    document.body.classList.add("pet-mode");
    if (petBubble) petBubble.classList.remove("hidden");
  }

  const avatarManager = window.DoraemonAvatarManager
    ? new window.DoraemonAvatarManager({
        container: doraemonWrap,
        svgEl: doraemonSvg,
        stageEl: avatarStage,
        onStatus: (txt) => {
          if (avatarStatusTip) avatarStatusTip.textContent = txt;
        },
      })
    : null;

  const chatMessages = document.getElementById("chatMessages");
  const emptyHint = document.getElementById("emptyHint");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const stopBtn = document.getElementById("stopBtn");
  const voiceBtn = document.getElementById("voiceBtn");
  const vadBtn = document.getElementById("vadBtn");
  const screenBtn = document.getElementById("screenBtn");
  const uploadImgBtn = document.getElementById("uploadImgBtn");
  const imageFileInput = document.getElementById("imageFileInput");
  const dorayakiBtn = document.getElementById("dorayakiBtn");
  const imagePreviewBar = document.getElementById("imagePreviewBar");
  const imagePreviewImg = document.getElementById("imagePreviewImg");
  const clearImageBtn = document.getElementById("clearImageBtn");

  // 状态栏与列表
  const miniMoodBar = document.getElementById("miniMoodBar");
  const miniEnergyBar = document.getElementById("miniEnergyBar");
  const miniDorayaki = document.getElementById("miniDorayaki");
  const statMoodText = document.getElementById("statMoodText");
  const statMoodBar = document.getElementById("statMoodBar");
  const statEnergyText = document.getElementById("statEnergyText");
  const statEnergyBar = document.getElementById("statEnergyBar");
  const statIntimacyText = document.getElementById("statIntimacyText");
  const statDorayakiText = document.getElementById("statDorayakiText");
  const reminderList = document.getElementById("reminderList");
  const memoryList = document.getElementById("memoryList");
  const memorySearchInput = document.getElementById("memorySearchInput");
  const memorySearchBtn = document.getElementById("memorySearchBtn");
  const addMemoryForm = document.getElementById("addMemoryForm");
  const newMemoryInput = document.getElementById("newMemoryInput");
  const diaryList = document.getElementById("diaryList");
  const genDiaryBtn = document.getElementById("genDiaryBtn");
  const mcpServerList = document.getElementById("mcpServerList");
  const reloadMcpBtn = document.getElementById("reloadMcpBtn");
  const refreshSideBtn = document.getElementById("refreshSideBtn");
  const clearHistoryBtn = document.getElementById("clearHistoryBtn");
  const gadgetCatalog = document.getElementById("gadgetCatalog");
  const gadgetLog = document.getElementById("gadgetLog");

  // 设置表单
  const settingsForm = document.getElementById("settingsForm");
  const settingsFeedback = document.getElementById("settingsFeedback");
  const checkTtsBtn = document.getElementById("checkTtsBtn");
  const testTtsBtn = document.getElementById("testTtsBtn");
  const ttsHealthMsg = document.getElementById("ttsHealthMsg");

  // 运行状态
  let ws = null;
  let reconnectTimer = null;
  let pendingImageBase64 = null;
  let activeAssistantBubble = null;
  let activeTurnId = null;
  let isGenerating = false;
  let recognition = null;
  let isListening = false;
  let gadgetLogStarted = false;
  let wakeEnabled = false;
  let wakeState = "off"; // off | standby | awake
  let wakePhrases = ["哆啦A梦", "哆啦a梦", "蓝胖子", "doraemon"];
  let wakeAwakeTimer = null;
  let currentAsrProvider = "browser";
  let vadActive = false;
  let vadStream = null;
  let vadAnalyser = null;
  let vadTimer = null;
  let vadRecorder = null;
  let vadSpeaking = false;
  let vadSilenceStart = 0;

  // Web Audio 播放器 + 口型分析 + 音效合成
  let audioCtx = null;
  let analyser = null;
  let freqData = null;
  let currentSource = null;
  let audioQueue = [];
  let isPlayingAudio = false;
  let mouthRafId = null;

  function ensureAudioCtx() {
    if (!audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        audioCtx = new AC();
        analyser = audioCtx.createAnalyser();
        analyser.fftSize = 256;
        freqData = new Uint8Array(analyser.frequencyBinCount);
      }
    }
    if (audioCtx && audioCtx.state === "suspended") {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  // 合成「叮铃铃」铃铛声（无需外部音频文件）
  function playBellChime() {
    const ctx = ensureAudioCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    const freqs = [1318.5, 1760, 2093];
    freqs.forEach((f, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(f, now + idx * 0.06);
      gain.gain.setValueAtTime(0.001, now + idx * 0.06);
      gain.gain.exponentialRampToValueAtTime(0.14, now + idx * 0.06 + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.06 + 0.45);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.06);
      osc.stop(now + idx * 0.06 + 0.48);
    });
  }

  // 合成吃铜锣烧音效
  function playMunchSound() {
    const ctx = ensureAudioCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    [340, 460, 580].forEach((f, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      const t = now + i * 0.1;
      osc.frequency.setValueAtTime(f, t);
      osc.frequency.exponentialRampToValueAtTime(f * 1.35, t + 0.07);
      gain.gain.setValueAtTime(0.001, t);
      gain.gain.exponentialRampToValueAtTime(0.13, t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.09);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.1);
    });
  }

  function startMouthSync() {
    if (mouthRafId) return;
    avatarStage.classList.add("speaking");
    const tick = () => {
      if (!isPlayingAudio || !analyser || !freqData) {
        stopMouthSync();
        return;
      }
      analyser.getByteFrequencyData(freqData);
      let sum = 0;
      for (let i = 0; i < 24; i++) sum += freqData[i];
      const avg = sum / 24;
      const openLevel = Math.min(1, Math.max(0.05, avg / 95));
      if (avatarManager) avatarManager.setMouthOpen(openLevel);
      mouthRafId = requestAnimationFrame(tick);
    };
    mouthRafId = requestAnimationFrame(tick);
  }

  function stopMouthSync() {
    if (mouthRafId) {
      cancelAnimationFrame(mouthRafId);
      mouthRafId = null;
    }
    if (avatarManager) avatarManager.setMouthOpen(0);
    avatarStage.classList.remove("speaking");
  }

  function clearAudioQueue() {
    audioQueue = [];
    if (currentSource) {
      try {
        currentSource.stop();
      } catch (_) {}
      currentSource = null;
    }
    isPlayingAudio = false;
    stopMouthSync();
  }

  function enqueueAudio(base64Str, mime) {
    if (!base64Str) return;
    audioQueue.push({ base64Str, mime: mime || "audio/mpeg" });
    if (!isPlayingAudio) {
      playNextAudio();
    }
  }

  async function playNextAudio() {
    if (audioQueue.length === 0) {
      isPlayingAudio = false;
      stopMouthSync();
      return;
    }
    const ctx = ensureAudioCtx();
    if (!ctx) {
      audioQueue = [];
      return;
    }
    isPlayingAudio = true;
    const item = audioQueue.shift();
    try {
      const binary = atob(item.base64Str);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
      const audioBuffer = await ctx.decodeAudioData(bytes.buffer.slice(0));
      const src = ctx.createBufferSource();
      src.buffer = audioBuffer;
      src.connect(analyser);
      analyser.connect(ctx.destination);
      currentSource = src;
      src.onended = () => {
        if (currentSource === src) currentSource = null;
        playNextAudio();
      };
      startMouthSync();
      src.start(0);
    } catch (err) {
      console.warn("音频解码失败，跳过:", err);
      playNextAudio();
    }
  }

  // 情绪与眼神交互（统一经由 AvatarManager 驱动 SVG / 3D / Live2D）
  function setEmotion(emotion) {
    const key = EMOTION_LABELS[emotion] ? emotion : "neutral";
    avatarStage.dataset.emotion = key;
    emotionBadge.textContent = EMOTION_LABELS[key];
    if (avatarManager) avatarManager.setEmotion(key);
  }

  // 鼠标视线追踪
  document.addEventListener("mousemove", (e) => {
    const rect = doraemonWrap.getBoundingClientRect();
    if (!rect.width) return;
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height * 0.3;
    const nx = Math.max(-1, Math.min(1, (e.clientX - cx) / 260));
    const ny = Math.max(-1, Math.min(1, (e.clientY - cy) / 260));
    if (avatarManager) avatarManager.lookAt(nx, ny);
  });

  // 形象切换器按钮
  function syncModeChips(mode) {
    if (!avatarModeSwitch) return;
    avatarModeSwitch.querySelectorAll(".mode-chip").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
  }
  if (avatarModeSwitch) {
    avatarModeSwitch.querySelectorAll(".mode-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.mode;
        const modelUrl = document.getElementById("cfgAvatarModelUrl")?.value.trim() || "";
        if (avatarManager) avatarManager.setMode(mode, modelUrl);
        syncModeChips(mode);
        const sel = document.getElementById("cfgAvatarMode");
        if (sel) sel.value = mode;
      });
    });
  }

  // 桌宠悬浮模式切换 & Electron 透明穿透桥接
  if (petModeBtn) {
    petModeBtn.addEventListener("click", () => {
      document.body.classList.toggle("pet-mode");
      if (petBubble) {
        petBubble.classList.toggle("hidden", !document.body.classList.contains("pet-mode"));
      }
    });
  }
  if (window.doraemonDesktop) {
    doraemonWrap.addEventListener("mouseenter", () => {
      window.doraemonDesktop.setIgnoreMouse(false);
    });
    doraemonWrap.addEventListener("mouseleave", () => {
      if (document.body.classList.contains("pet-mode")) {
        window.doraemonDesktop.setIgnoreMouse(true);
      }
    });
    window.doraemonDesktop.onTrayAction((action) => {
      if (action === "feed_dorayaki") dorayakiBtn.click();
    });
  }

  doraemonWrap.addEventListener("click", () => {
    playBellChime();
    setEmotion("happy");
    setTimeout(() => {
      if (!isGenerating && avatarStage.dataset.emotion === "happy") {
        setEmotion("neutral");
      }
    }, 1800);
  });

  // 消息渲染工具
  function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendMessage(role, text, extraClass = "", imageUrl = null) {
    if (emptyHint) emptyHint.classList.add("hidden");
    const div = document.createElement("div");
    div.className = `msg ${role} ${extraClass}`.trim();
    if (imageUrl) {
      const img = document.createElement("img");
      img.src = imageUrl;
      img.className = "thumb";
      div.appendChild(img);
    }
    const span = document.createElement("span");
    span.textContent = text;
    div.appendChild(span);
    chatMessages.appendChild(div);
    scrollToBottom();
    return { div, span };
  }

  function appendGadgetCard(evt) {
    if (emptyHint) emptyHint.classList.add("hidden");
    const card = document.createElement("div");
    card.className = "gadget-card";
    const title = document.createElement("div");
    title.className = "gadget-card-title";
    title.textContent = `${evt.icon || "🔔"} 掏出秘密道具：${evt.gadget_name}`;
    card.appendChild(title);

    const body = document.createElement("div");
    body.textContent = evt.result;
    card.appendChild(body);

    if (evt.ui_card && evt.ui_card.kind === "link" && evt.ui_card.url) {
      const a = document.createElement("a");
      a.className = "gadget-link-btn";
      a.href = evt.ui_card.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = `🚪 打开任意门：${evt.ui_card.label || "立即前往"}`;
      card.appendChild(a);
    }

    chatMessages.appendChild(card);
    scrollToBottom();

    // 写入右侧道具使用记录
    if (!gadgetLogStarted) {
      gadgetLog.innerHTML = "";
      gadgetLogStarted = true;
    }
    const li = document.createElement("li");
    li.innerHTML = `<div><strong>${evt.icon || "🔔"} ${escapeHtml(evt.gadget_name)}</strong><br/><span>${escapeHtml(evt.result)}</span></div>`;
    gadgetLog.prepend(li);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function updateStateUI(state) {
    if (!state) return;
    const mood = state.mood ?? 80;
    const energy = state.energy ?? 85;
    const intimacy = state.intimacy ?? 10;
    const dorayaki = state.dorayaki_count ?? 0;

    miniMoodBar.style.width = `${mood}%`;
    miniEnergyBar.style.width = `${energy}%`;
    miniDorayaki.textContent = dorayaki;
    statMoodText.textContent = `${mood}/100`;
    statMoodBar.style.width = `${mood}%`;
    statEnergyText.textContent = `${energy}/100`;
    statEnergyBar.style.width = `${energy}%`;
    statIntimacyText.textContent = intimacy;
    statDorayakiText.textContent = `${dorayaki} 个`;
  }

  function updateConfigUI(cfg) {
    if (!cfg) return;
    const active = cfg.default_provider || "deepseek";
    const info = cfg.providers?.[active];
    providerPill.textContent = `${info?.label || active} · ${cfg.active_model || ""}`;

    document.getElementById("cfgNickname").value = cfg.user_nickname || "大雄";
    document.getElementById("cfgProvider").value = active;

    if (cfg.providers) {
      const ds = cfg.providers.deepseek;
      const gm = cfg.providers.gemini;
      const ol = cfg.providers.ollama;
      const cu = cfg.providers.custom;

      document.getElementById("cfgDeepseekModel").value = ds?.model || "";
      setBadge("badgeDeepseek", ds?.configured);
      document.getElementById("cfgGeminiModel").value = gm?.model || "";
      setBadge("badgeGemini", gm?.configured);
      document.getElementById("cfgOllamaUrl").value = ol?.base_url || "";
      document.getElementById("cfgOllamaModel").value = ol?.model || "";
      setBadge("badgeOllama", ol?.configured);
      document.getElementById("cfgCustomUrl").value = cu?.base_url || "";
      document.getElementById("cfgCustomModel").value = cu?.model || "";
      document.getElementById("cfgCustomVision").checked = !!cu?.supports_vision;
      setBadge("badgeCustom", cu?.configured);
    }
    if (cfg.tts) {
      document.getElementById("cfgTtsProvider").value = cfg.tts.provider || "edge";
      document.getElementById("cfgEdgeVoice").value = cfg.tts.edge_tts_voice || "";
      document.getElementById("cfgEdgeRate").value = cfg.tts.edge_tts_rate || "";
      document.getElementById("cfgEdgePitch").value = cfg.tts.edge_tts_pitch || "";
      document.getElementById("cfgCosyvoiceUrl").value = cfg.tts.cosyvoice_url || "";
      document.getElementById("cfgCosyvoicePromptAudio").value = cfg.tts.cosyvoice_prompt_audio || "";
      document.getElementById("cfgCosyvoicePromptText").value = cfg.tts.cosyvoice_prompt_text || "";
      document.getElementById("cfgCosyvoiceStream").checked = cfg.tts.cosyvoice_stream !== false;
      document.getElementById("cfgGptsovitsUrl").value = cfg.tts.gptsovits_url || "";
      document.getElementById("cfgGptsovitsRefAudio").value = cfg.tts.gptsovits_ref_audio || "";
      document.getElementById("cfgGptsovitsPromptText").value = cfg.tts.gptsovits_prompt_text || "";
    }
    if (cfg.asr) {
      currentAsrProvider = cfg.asr.provider || "browser";
      document.getElementById("cfgAsrProvider").value = currentAsrProvider;
    }
    if (typeof cfg.sensevoice_available === "boolean") {
      const svBadge = document.getElementById("badgeSensevoice");
      if (svBadge) {
        svBadge.textContent = cfg.sensevoice_available ? "已就绪" : "未装依赖";
        svBadge.className = `cfg-badge ${cfg.sensevoice_available ? "ok" : ""}`;
      }
    }
    if (cfg.wake) {
      document.getElementById("cfgWakePhrases").value = cfg.wake.phrases || "";
      wakePhrases = (cfg.wake.phrases || "")
        .split(/[,，\n]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (!wakePhrases.length) wakePhrases = ["哆啦A梦", "蓝胖子", "doraemon"];
    }
    if (cfg.proactive) {
      document.getElementById("cfgProactiveEnabled").checked = cfg.proactive.enabled !== false;
      document.getElementById("cfgDndStart").value = cfg.proactive.dnd_start || "23:30";
      document.getElementById("cfgDndEnd").value = cfg.proactive.dnd_end || "08:00";
      document.getElementById("cfgProactiveCooldown").value = String(cfg.proactive.cooldown_minutes ?? 45);
    }
    if (cfg.avatar) {
      const mode = cfg.avatar.mode || "svg";
      const modelUrl = cfg.avatar.model_url || "";
      document.getElementById("cfgAvatarMode").value = mode;
      document.getElementById("cfgAvatarModelUrl").value = modelUrl;
      syncModeChips(mode);
      if (avatarManager) avatarManager.setMode(mode, modelUrl);
    }
    if (typeof cfg.device_auth_enabled === "boolean") {
      setBadge("badgeDeviceAuth", cfg.device_auth_enabled);
      const b = document.getElementById("badgeDeviceAuth");
      if (b) b.textContent = cfg.device_auth_enabled ? "已启用" : "未启用";
    }
    if (devicePill && typeof cfg.devices_online === "number") {
      devicePill.textContent = `🤖 ${cfg.devices_online}`;
    }
  }

  function setBadge(id, ok) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = ok ? "已配置" : "未配置";
    el.className = `cfg-badge ${ok ? "ok" : ""}`;
  }

  function renderGadgets(gadgets) {
    gadgetCatalog.innerHTML = "";
    (gadgets || []).forEach((g) => {
      const card = document.createElement("div");
      card.className = "gadget-item";
      const srcBadge =
        g.source && g.source !== "builtin"
          ? `<span class="source-badge mcp">MCP</span>`
          : "";
      const riskBadge = g.requires_confirmation
        ? `<span class="source-badge risk">需确认</span>`
        : "";
      card.innerHTML = `
        <div class="gadget-item-head">
          <span>${escapeHtml(g.icon)} ${escapeHtml(g.display_name)}${srcBadge}${riskBadge}</span>
          <button class="mini-btn" type="button">试一试</button>
        </div>
        <p>${escapeHtml(g.description)}</p>
      `;
      card.querySelector("button").addEventListener("click", () => {
        sendChat(g.sample_prompt || `帮我用一下${g.display_name}`);
      });
      gadgetCatalog.appendChild(card);
    });
  }

  function renderMcpServers(servers, configExists = true) {
    if (!mcpServerList) return;
    mcpServerList.innerHTML = "";
    if (!servers || !servers.length) {
      mcpServerList.innerHTML = `<li class="muted-item">${
        configExists
          ? "未启用任何外部 MCP 服务。"
          : "未找到 mcp_servers.json，可复制 mcp_servers.example.json 启用。"
      }</li>`;
      return;
    }
    servers.forEach((s) => {
      const li = document.createElement("li");
      const statusText = !s.enabled
        ? "未启用"
        : s.connected
        ? `已连接（${s.tool_count} 个工具）`
        : `连接失败：${s.error || "未知错误"}`;
      li.innerHTML = `<div><strong>${escapeHtml(s.name)}</strong> <span class="source-badge">${escapeHtml(
        s.transport
      )}</span><br/><span style="color:#64748b">${escapeHtml(statusText)}</span></div>`;
      mcpServerList.appendChild(li);
    });
  }

  function appendConfirmCard(evt) {
    if (emptyHint) emptyHint.classList.add("hidden");
    const card = document.createElement("div");
    card.className = "confirm-card";
    const argsStr = JSON.stringify(evt.arguments || {}, null, 2);
    card.innerHTML = `
      <div><strong>⚠️ 高风险道具确认：${escapeHtml(evt.icon || "🧰")} ${escapeHtml(
      evt.gadget_name || evt.tool
    )}</strong></div>
      <pre>${escapeHtml(argsStr)}</pre>
      <div class="confirm-actions">
        <button class="mini-btn primary" data-approve="true" type="button">✅ 允许执行</button>
        <button class="mini-btn danger" data-approve="false" type="button">❌ 拒绝</button>
      </div>
    `;
    card.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", () => {
        const approved = btn.dataset.approve === "true";
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(
            JSON.stringify({
              type: "tool_confirm_response",
              confirm_id: evt.confirm_id,
              approved,
            })
          );
        }
        card.querySelector(".confirm-actions").innerHTML = approved
          ? `<span style="color:#166534;font-weight:700">已允许执行</span>`
          : `<span style="color:#b91c1c;font-weight:700">已拒绝该操作</span>`;
      });
    });
    chatMessages.appendChild(card);
    scrollToBottom();
  }

  // REST 数据加载
  async function loadStatus() {
    const res = await fetch("/api/status");
    const data = await res.json();
    updateConfigUI(data);
    updateStateUI(data.state);
    renderGadgets(data.gadgets);
    renderMcpServers(data.mcp_servers || [], true);
  }

  async function loadMcpServers() {
    const res = await fetch("/api/mcp/servers");
    const data = await res.json();
    renderMcpServers(data.servers || [], !!data.config_exists);
  }

  async function loadDiaries() {
    if (!diaryList) return;
    const res = await fetch("/api/diaries?limit=20");
    const data = await res.json();
    const items = data.diaries || [];
    diaryList.innerHTML = "";
    if (!items.length) {
      diaryList.innerHTML = `<li class="muted-item">还没有写过观察日记，点上方按钮生成一篇吧！</li>`;
      return;
    }
    items.forEach((d) => {
      const li = document.createElement("li");
      const body = document.createElement("div");
      body.innerHTML = `<div class="diary-meta">📅 ${escapeHtml(d.diary_date)} · ${d.message_count || 0} 条对话</div><div>${escapeHtml(d.summary)}</div>`;
      const delBtn = document.createElement("button");
      delBtn.className = "mini-btn danger";
      delBtn.type = "button";
      delBtn.textContent = "删";
      delBtn.addEventListener("click", async () => {
        await fetch(`/api/diaries/${d.id}`, { method: "DELETE" });
        loadDiaries();
      });
      li.appendChild(body);
      li.appendChild(delBtn);
      diaryList.appendChild(li);
    });
  }

  async function loadHistory() {
    const res = await fetch("/api/history?limit=40");
    const data = await res.json();
    const msgs = data.messages || [];
    if (msgs.length > 0 && emptyHint) {
      emptyHint.classList.add("hidden");
      msgs.forEach((m) => {
        appendMessage(m.role === "user" ? "user" : "assistant", m.content);
      });
    }
  }

  async function loadMemories(query = "") {
    const q = (query ?? "").trim();
    const url = q
      ? `/api/memories?q=${encodeURIComponent(q)}&limit=50`
      : "/api/memories?limit=50";
    const res = await fetch(url);
    const data = await res.json();
    const items = data.memories || [];
    memoryList.innerHTML = "";
    if (!items.length) {
      memoryList.innerHTML = `<li class="muted-item">${
        q ? "没有找到匹配的记忆。" : "记忆面包还是空的，多聊聊吧！"
      }</li>`;
      return;
    }
    items.forEach((m) => {
      const li = document.createElement("li");
      const content = document.createElement("div");
      content.innerHTML = `<span class="tag">${escapeHtml(m.category)}</span>${escapeHtml(m.content)}`;
      const delBtn = document.createElement("button");
      delBtn.className = "mini-btn danger";
      delBtn.type = "button";
      delBtn.textContent = "删";
      delBtn.addEventListener("click", async () => {
        await fetch(`/api/memories/${m.id}`, { method: "DELETE" });
        loadMemories();
      });
      li.appendChild(content);
      li.appendChild(delBtn);
      memoryList.appendChild(li);
    });
  }

  async function loadReminders() {
    const res = await fetch("/api/reminders");
    const data = await res.json();
    const items = data.reminders || [];
    reminderList.innerHTML = "";
    if (!items.length) {
      reminderList.innerHTML = `<li class="muted-item">暂无待响铃的提醒。</li>`;
      return;
    }
    items.forEach((r) => {
      const li = document.createElement("li");
      const timeStr = (r.trigger_at || "").replace("T", " ").slice(0, 19);
      const info = document.createElement("div");
      info.innerHTML = `<strong>${escapeHtml(r.content)}</strong><br/><span style="color:#64748b">${escapeHtml(timeStr)}</span>`;
      const delBtn = document.createElement("button");
      delBtn.className = "mini-btn danger";
      delBtn.type = "button";
      delBtn.textContent = "删";
      delBtn.addEventListener("click", async () => {
        await fetch(`/api/reminders/${r.id}`, { method: "DELETE" });
        loadReminders();
      });
      li.appendChild(info);
      li.appendChild(delBtn);
      reminderList.appendChild(li);
    });
  }

  // WebSocket 连接
  function connectWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}/ws/chat`;
    ws = new WebSocket(url);

    ws.onopen = () => {
      connStatus.textContent = "已连接";
      connStatus.className = "status-pill online";
    };

    ws.onclose = () => {
      connStatus.textContent = "已断开，重连中…";
      connStatus.className = "status-pill offline";
      if (!reconnectTimer) {
        reconnectTimer = setTimeout(() => {
          reconnectTimer = null;
          connectWS();
        }, 2000);
      }
    };

    ws.onmessage = (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      handleServerEvent(msg);
    };
  }

  function handleServerEvent(evt) {
    switch (evt.type) {
      case "welcome":
        updateStateUI(evt.state);
        updateConfigUI(evt.config);
        break;
      case "turn_start":
        isGenerating = true;
        activeTurnId = evt.turn_id;
        stopBtn.classList.remove("hidden");
        activeAssistantBubble = null;
        break;
      case "notice":
        appendMessage("notice", evt.text);
        break;
      case "emotion":
        setEmotion(evt.emotion);
        if (evt.emotion === "pocket") {
          playBellChime();
        }
        break;
      case "text_delta":
        if (!activeAssistantBubble) {
          activeAssistantBubble = appendMessage("assistant", "");
          if (petBubble) petBubble.textContent = "";
        }
        activeAssistantBubble.span.textContent += evt.text;
        if (petBubble) petBubble.textContent = activeAssistantBubble.span.textContent.slice(-90);
        scrollToBottom();
        break;
      case "gadget":
        playBellChime();
        if (avatarManager) avatarManager.playAction("pocket");
        appendGadgetCard(evt);
        if (evt.ui_card?.kind === "reminder") {
          loadReminders();
        }
        if (evt.tool === "save_memory") {
          loadMemories();
        }
        break;
      case "tool_confirm_request":
        playBellChime();
        appendConfirmCard(evt);
        break;
      case "audio_chunk":
        enqueueAudio(evt.audio_base64, evt.mime);
        break;
      case "error":
        appendMessage("error", `哎呀，出了点小状况：${evt.message}`);
        break;
      case "interrupted":
        isGenerating = false;
        stopBtn.classList.add("hidden");
        clearAudioQueue();
        break;
      case "turn_end":
        isGenerating = false;
        stopBtn.classList.add("hidden");
        activeAssistantBubble = null;
        updateStateUI(evt.state);
        if (evt.emotion) setEmotion(evt.emotion);
        // 后台记忆提炼几秒后完成，顺便刷新一次列表
        setTimeout(() => {
          loadMemories();
          loadReminders();
        }, 2500);
        break;
      case "proactive":
        playBellChime();
        setEmotion(evt.emotion || "pocket");
        appendMessage("assistant", evt.text, "proactive");
        if (petBubble) petBubble.textContent = evt.text;
        if (evt.audio_base64) {
          enqueueAudio(evt.audio_base64, evt.mime);
        }
        loadReminders();
        break;
    }
  }

  function sendChat(textOverride = null, userEmotion = null) {
    ensureAudioCtx();
    const text = (textOverride !== null ? textOverride : chatInput.value).trim();
    if (!text && !pendingImageBase64) return;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      appendMessage("error", "WebSocket 尚未连接，请稍等片刻。");
      return;
    }

    clearAudioQueue();
    appendMessage("user", text || "帮我看看这张截图", "", pendingImageBase64);
    const payload = {
      type: "chat",
      text,
      image_base64: pendingImageBase64,
    };
    if (userEmotion) payload.user_emotion = userEmotion;
    ws.send(JSON.stringify(payload));
    chatInput.value = "";
    clearPendingImage();
  }

  function clearPendingImage() {
    pendingImageBase64 = null;
    imagePreviewBar.classList.add("hidden");
    imagePreviewImg.src = "";
  }

  // 事件绑定
  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendChat();
  });

  stopBtn.addEventListener("click", () => {
    clearAudioQueue();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "interrupt" }));
    }
  });

  dorayakiBtn.addEventListener("click", () => {
    ensureAudioCtx();
    playMunchSound();
    clearAudioQueue();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "feed_dorayaki" }));
    }
  });

  // 透视眼镜：一键屏幕截图
  screenBtn.addEventListener("click", async () => {
    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
        uploadImgBtn.click();
        return;
      }
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { cursor: "always" },
        audio: false,
      });
      const video = document.createElement("video");
      video.srcObject = stream;
      await video.play();
      const canvas = document.createElement("canvas");
      const maxW = 1280;
      const scale = Math.min(1, maxW / (video.videoWidth || maxW));
      canvas.width = Math.round((video.videoWidth || 1280) * scale);
      canvas.height = Math.round((video.videoHeight || 720) * scale);
      const ctx = canvas.getContext("2d");
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      stream.getTracks().forEach((t) => t.stop());

      pendingImageBase64 = canvas.toDataURL("image/jpeg", 0.85);
      imagePreviewImg.src = pendingImageBase64;
      imagePreviewBar.classList.remove("hidden");
      chatInput.focus();
    } catch (err) {
      if (err?.name !== "NotAllowedError") {
        appendMessage("notice", "屏幕截图取消或不可用，你也可以点击「图片」上传。");
      }
    }
  });

  uploadImgBtn.addEventListener("click", () => imageFileInput.click());
  imageFileInput.addEventListener("change", () => {
    const file = imageFileInput.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      pendingImageBase64 = reader.result;
      imagePreviewImg.src = pendingImageBase64;
      imagePreviewBar.classList.remove("hidden");
      chatInput.focus();
    };
    reader.readAsDataURL(file);
    imageFileInput.value = "";
  });
  clearImageBtn.addEventListener("click", clearPendingImage);

  function matchWakePhraseLocal(text) {
    const clean = (text || "").trim();
    const lowered = clean.toLowerCase();
    for (const phrase of [...wakePhrases].sort((a, b) => b.length - a.length)) {
      const idx = lowered.indexOf(phrase.toLowerCase());
      if (idx !== -1) {
        const rest = clean.slice(idx + phrase.length).replace(/^[\s,，。！!？?、:：;；~～\-—]+/, "").trim();
        return { matched: true, rest };
      }
    }
    return { matched: false, rest: "" };
  }

  function updateWakeButton() {
    if (!wakeToggleBtn) return;
    wakeToggleBtn.classList.remove("active", "awake");
    if (!wakeEnabled) {
      wakeToggleBtn.textContent = "👂 唤醒词: 关";
    } else if (wakeState === "awake") {
      wakeToggleBtn.classList.add("awake");
      wakeToggleBtn.textContent = "🔔 已唤醒";
    } else {
      wakeToggleBtn.classList.add("active");
      wakeToggleBtn.textContent = "👂 待机监听中";
    }
  }

  // 浏览器原生 Web Speech API (zh-CN)
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRec) {
    recognition = new SpeechRec();
    recognition.lang = "zh-CN";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onstart = () => {
      isListening = true;
      voiceBtn.classList.add("active");
      voiceBtn.textContent = "🎙️ 聆听中…";
    };
    recognition.onend = () => {
      isListening = false;
      voiceBtn.classList.remove("active");
      voiceBtn.textContent = "🎙️ 说话";
      if (wakeEnabled && !isPlayingAudio) {
        setTimeout(() => {
          if (wakeEnabled && !isListening) {
            try {
              recognition.start();
            } catch (_) {}
          }
        }, 450);
      }
    };
    recognition.onresult = (event) => {
      // TTS 播报期间抑制自唤醒
      if (wakeEnabled && isPlayingAudio) return;
      let transcript = "";
      let isFinal = false;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        transcript += event.results[i][0].transcript;
        if (event.results[i].isFinal) isFinal = true;
      }
      if (!wakeEnabled) {
        chatInput.value = transcript;
        if (isFinal && transcript.trim()) {
          sendChat(transcript.trim());
        }
        return;
      }
      if (isFinal && transcript.trim()) {
        const clean = transcript.trim();
        if (wakeState === "awake") {
          clearTimeout(wakeAwakeTimer);
          wakeState = "standby";
          updateWakeButton();
          sendChat(clean);
          return;
        }
        const hit = matchWakePhraseLocal(clean);
        if (hit.matched) {
          playBellChime();
          setEmotion("happy");
          if (hit.rest) {
            sendChat(hit.rest);
          } else {
            wakeState = "awake";
            updateWakeButton();
            appendMessage("notice", "叮铃铃！我在呢，请说出你的指令吧～");
            clearTimeout(wakeAwakeTimer);
            wakeAwakeTimer = setTimeout(() => {
              wakeState = "standby";
              updateWakeButton();
            }, 12000);
          }
        }
      }
    };
    recognition.onerror = (e) => {
      console.warn("语音识别错误:", e.error);
      isListening = false;
      voiceBtn.classList.remove("active");
      voiceBtn.textContent = "🎙️ 说话";
    };
  } else {
    voiceBtn.title = "当前浏览器不支持 Web Speech API，推荐使用 Chrome / Edge";
  }

  if (wakeToggleBtn) {
    wakeToggleBtn.addEventListener("click", () => {
      ensureAudioCtx();
      if (!recognition) {
        appendMessage("notice", "当前浏览器不支持唤醒词监听，请使用 Edge 或 Chrome。");
        return;
      }
      wakeEnabled = !wakeEnabled;
      wakeState = wakeEnabled ? "standby" : "off";
      updateWakeButton();
      if (wakeEnabled) {
        appendMessage("notice", `已开启唤醒词监听（试试说：${wakePhrases.join(" / ")}）`);
        if (!isListening) {
          try {
            recognition.start();
          } catch (_) {}
        }
      } else {
        clearTimeout(wakeAwakeTimer);
        if (isListening) recognition.stop();
      }
    });
  }

  // 自由对话 (VAD) 模式：检测开口自动打断，并在 SenseVoice 模式下上传 /api/asr
  async function stopVadMode() {
    vadActive = false;
    vadSpeaking = false;
    if (vadTimer) {
      clearInterval(vadTimer);
      vadTimer = null;
    }
    if (vadRecorder && vadRecorder.state !== "inactive") {
      try { vadRecorder.stop(); } catch (_) {}
    }
    vadRecorder = null;
    if (vadStream) {
      vadStream.getTracks().forEach((t) => t.stop());
      vadStream = null;
    }
    vadAnalyser = null;
    if (vadBtn) {
      vadBtn.classList.remove("vad-active");
      vadBtn.textContent = "🗣️ 自由对话";
    }
  }

  async function toggleVadMode() {
    ensureAudioCtx();
    if (vadActive) {
      await stopVadMode();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      appendMessage("notice", "当前环境不支持麦克风流，请使用语音输入按钮。");
      return;
    }
    try {
      vadStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = ensureAudioCtx();
      const source = ctx.createMediaStreamSource(vadStream);
      vadAnalyser = ctx.createAnalyser();
      vadAnalyser.fftSize = 512;
      source.connect(vadAnalyser);

      const dataBuf = new Uint8Array(vadAnalyser.fftSize);
      vadActive = true;
      vadBtn.classList.add("vad-active");
      vadBtn.textContent = "🗣️ 聆听自由对话";

      vadTimer = setInterval(() => {
        if (!vadActive || !vadAnalyser) return;
        vadAnalyser.getByteTimeDomainData(dataBuf);
        let sumSq = 0;
        for (let i = 0; i < dataBuf.length; i++) {
          const v = (dataBuf[i] - 128) / 128;
          sumSq += v * v;
        }
        const rms = Math.sqrt(sumSq / dataBuf.length);
        const now = Date.now();
        if (rms > 0.045) {
          if (!vadSpeaking) {
            vadSpeaking = true;
            // 开口自动打断哆啦A梦
            if (isPlayingAudio || isGenerating) {
              clearAudioQueue();
              if (ws && ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ type: "interrupt" }));
              }
            }
            if (currentAsrProvider === "sensevoice" && typeof MediaRecorder !== "undefined") {
              const chunks = [];
              vadRecorder = new MediaRecorder(vadStream);
              vadRecorder.ondataavailable = (ev) => {
                if (ev.data.size > 0) chunks.push(ev.data);
              };
              vadRecorder.onstop = async () => {
                const blob = new Blob(chunks, { type: "audio/webm" });
                if (blob.size < 1200) return;
                const form = new FormData();
                form.append("file", blob, "speech.webm");
                const resp = await fetch("/api/asr", { method: "POST", body: form });
                const result = await resp.json();
                if (resp.ok && result.text) {
                  sendChat(result.text, result.emotion || null);
                } else if (resp.status === 501) {
                  appendMessage("notice", result.detail || "本地 SenseVoice 尚未安装依赖。");
                  await stopVadMode();
                }
              };
              vadRecorder.start();
            } else if (recognition && !isListening) {
              try { recognition.start(); } catch (_) {}
            }
          }
          vadSilenceStart = 0;
        } else if (vadSpeaking) {
          if (!vadSilenceStart) vadSilenceStart = now;
          if (now - vadSilenceStart > 1100) {
            vadSpeaking = false;
            vadSilenceStart = 0;
            if (vadRecorder && vadRecorder.state === "recording") {
              vadRecorder.stop();
            }
          }
        }
      }, 120);
    } catch (err) {
      appendMessage("notice", `无法开启自由对话麦克风：${err.message || err}`);
      await stopVadMode();
    }
  }

  if (vadBtn) {
    vadBtn.addEventListener("click", toggleVadMode);
  }

  voiceBtn.addEventListener("click", () => {
    ensureAudioCtx();
    if (!recognition) {
      appendMessage("notice", "当前浏览器不支持语音识别，请使用 Edge 或 Chrome 打开。");
      return;
    }
    if (isListening) {
      recognition.stop();
    } else {
      clearAudioQueue();
      recognition.start();
    }
  });

  // 侧边栏与 Tab
  toggleSidebarBtn.addEventListener("click", () => {
    sidebar.classList.toggle("collapsed");
  });

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      document.getElementById(`tab-${tab.dataset.tab}`).classList.add("active");
    });
  });

  refreshSideBtn.addEventListener("click", () => {
    loadMemories(memorySearchInput ? memorySearchInput.value : "");
    loadReminders();
    loadDiaries();
    loadMcpServers();
    loadStatus();
  });

  if (memorySearchBtn && memorySearchInput) {
    memorySearchBtn.addEventListener("click", () => loadMemories(memorySearchInput.value));
    memorySearchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadMemories(memorySearchInput.value);
      }
    });
  }

  if (genDiaryBtn) {
    genDiaryBtn.addEventListener("click", async () => {
      genDiaryBtn.disabled = true;
      genDiaryBtn.textContent = "生成中…";
      try {
        await fetch("/api/diaries/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        await loadDiaries();
      } finally {
        genDiaryBtn.disabled = false;
        genDiaryBtn.textContent = "生成今日日记";
      }
    });
  }

  if (reloadMcpBtn) {
    reloadMcpBtn.addEventListener("click", async () => {
      reloadMcpBtn.disabled = true;
      reloadMcpBtn.textContent = "重载中…";
      try {
        const res = await fetch("/api/mcp/reload", { method: "POST" });
        const data = await res.json();
        renderMcpServers(data.servers || [], true);
        renderGadgets(data.gadgets || []);
      } finally {
        reloadMcpBtn.disabled = false;
        reloadMcpBtn.textContent = "重新加载 MCP";
      }
    });
  }

  if (checkTtsBtn) {
    checkTtsBtn.addEventListener("click", async () => {
      ttsHealthMsg.textContent = "检测中…";
      const res = await fetch("/api/tts/health");
      const data = await res.json();
      ttsHealthMsg.style.color = data.ok ? "#166534" : "#b91c1c";
      ttsHealthMsg.textContent = `${data.ok ? "✅" : "⚠️"} ${data.message}`;
    });
  }

  if (testTtsBtn) {
    testTtsBtn.addEventListener("click", async () => {
      ensureAudioCtx();
      ttsHealthMsg.textContent = "正在合成试听…";
      const res = await fetch("/api/tts/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (data.ok && data.audio_base64) {
        ttsHealthMsg.style.color = "#166534";
        ttsHealthMsg.textContent = "✅ 正在播放试听音频！";
        enqueueAudio(data.audio_base64, data.mime);
      } else {
        ttsHealthMsg.style.color = "#b91c1c";
        ttsHealthMsg.textContent = `⚠️ ${data.message || "试听失败"}`;
      }
    });
  }

  clearHistoryBtn.addEventListener("click", async () => {
    if (!confirm("确定要清空当前对话记录吗？（长期记忆会保留）")) return;
    await fetch("/api/history", { method: "DELETE" });
    chatMessages.innerHTML = "";
    if (emptyHint) {
      chatMessages.appendChild(emptyHint);
      emptyHint.classList.remove("hidden");
    }
  });

  addMemoryForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const content = newMemoryInput.value.trim();
    if (!content) return;
    await fetch("/api/memories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, category: "fact", importance: 4 }),
    });
    newMemoryInput.value = "";
    loadMemories();
  });

  // 保存设置
  settingsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    settingsFeedback.textContent = "保存中…";
    const payload = {
      user_nickname: document.getElementById("cfgNickname").value.trim(),
      default_provider: document.getElementById("cfgProvider").value,
      deepseek_api_key: document.getElementById("cfgDeepseekKey").value.trim(),
      deepseek_model: document.getElementById("cfgDeepseekModel").value.trim(),
      gemini_api_key: document.getElementById("cfgGeminiKey").value.trim(),
      gemini_model: document.getElementById("cfgGeminiModel").value.trim(),
      ollama_base_url: document.getElementById("cfgOllamaUrl").value.trim(),
      ollama_model: document.getElementById("cfgOllamaModel").value.trim(),
      custom_base_url: document.getElementById("cfgCustomUrl").value.trim(),
      custom_api_key: document.getElementById("cfgCustomKey").value.trim(),
      custom_model: document.getElementById("cfgCustomModel").value.trim(),
      custom_supports_vision: document.getElementById("cfgCustomVision").checked,
      tts_provider: document.getElementById("cfgTtsProvider").value,
      edge_tts_voice: document.getElementById("cfgEdgeVoice").value.trim(),
      edge_tts_rate: document.getElementById("cfgEdgeRate").value.trim(),
      edge_tts_pitch: document.getElementById("cfgEdgePitch").value.trim(),
      cosyvoice_url: document.getElementById("cfgCosyvoiceUrl").value.trim(),
      cosyvoice_prompt_audio: document.getElementById("cfgCosyvoicePromptAudio").value.trim(),
      cosyvoice_prompt_text: document.getElementById("cfgCosyvoicePromptText").value.trim(),
      cosyvoice_stream: document.getElementById("cfgCosyvoiceStream").checked,
      gptsovits_url: document.getElementById("cfgGptsovitsUrl").value.trim(),
      gptsovits_ref_audio: document.getElementById("cfgGptsovitsRefAudio").value.trim(),
      gptsovits_prompt_text: document.getElementById("cfgGptsovitsPromptText").value.trim(),
      asr_provider: document.getElementById("cfgAsrProvider").value,
      wake_word_phrases: document.getElementById("cfgWakePhrases").value.trim(),
      proactive_care_enabled: document.getElementById("cfgProactiveEnabled").checked,
      dnd_start: document.getElementById("cfgDndStart").value.trim(),
      dnd_end: document.getElementById("cfgDndEnd").value.trim(),
      proactive_cooldown_minutes: parseInt(document.getElementById("cfgProactiveCooldown").value, 10) || 45,
      avatar_mode: document.getElementById("cfgAvatarMode").value,
      avatar_model_url: document.getElementById("cfgAvatarModelUrl").value.trim(),
      device_auth_token: document.getElementById("cfgDeviceToken").value.trim(),
      persist_env: true,
    };
    const res = await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (res.ok) {
      updateConfigUI(data);
      document.getElementById("cfgDeepseekKey").value = "";
      document.getElementById("cfgGeminiKey").value = "";
      document.getElementById("cfgCustomKey").value = "";
      document.getElementById("cfgDeviceToken").value = "";
      settingsFeedback.style.color = "#166534";
      settingsFeedback.textContent = "✅ 已保存并写入 .env！";
    } else {
      settingsFeedback.style.color = "#b91c1c";
      settingsFeedback.textContent = `❌ ${data.detail || "保存失败"}`;
    }
  });

  // 初始化
  (async () => {
    try {
      await Promise.all([
        loadStatus(),
        loadHistory(),
        loadMemories(),
        loadReminders(),
        loadDiaries(),
        loadMcpServers(),
      ]);
    } catch (err) {
      console.error("初始化数据失败:", err);
    }
    connectWS();
  })();
})();
