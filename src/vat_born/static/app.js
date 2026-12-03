// Vat-Born mobile-first PWA client — vanilla ES module, zero build step.

const els = {
  campaignTitle: document.getElementById("campaign-title"),
  campaignSub: document.getElementById("campaign-sub"),
  btnCampaigns: document.getElementById("btn-campaigns"),
  btnTtsToggle: document.getElementById("btn-tts-toggle"),
  ttsWaves: document.getElementById("tts-waves"),
  btnSheet: document.getElementById("btn-sheet"),
  vitalsBar: document.getElementById("vitals-bar"),
  vitalLocation: document.getElementById("vital-location"),
  vitalWounds: document.getElementById("vital-wounds"),
  vitalSupply: document.getElementById("vital-supply"),
  clockStrip: document.getElementById("clock-strip"),
  chronicle: document.getElementById("chronicle"),
  deadBanner: document.getElementById("dead-banner"),
  deadText: document.getElementById("dead-text"),
  btnNewcharOpen: document.getElementById("btn-newchar-open"),
  composer: document.getElementById("composer"),
  btnMic: document.getElementById("btn-mic"),
  micTimer: document.getElementById("mic-timer"),
  inputAction: document.getElementById("input-action"),
  btnSend: document.getElementById("btn-send"),
  drawerBackdrop: document.getElementById("drawer-backdrop"),
  drawer: document.getElementById("drawer"),
  drawerBody: document.getElementById("drawer-body"),
  modalBackdrop: document.getElementById("modal-backdrop"),
  modal: document.getElementById("modal"),
  modalTitle: document.getElementById("modal-title"),
  modalBody: document.getElementById("modal-body"),
  btnModalClose: document.getElementById("btn-modal-close"),
  ttsAudio: document.getElementById("tts-audio"),
};

const appState = {
  config: null,
  campaignName: localStorage.getItem("vb_campaign") || null,
  state: null,
  gmState: null,
  busy: false,
  activeTab: "sheet",
  readAloud: localStorage.getItem("vb_read_aloud") === "1",
  autoSendVoice: localStorage.getItem("vb_auto_send_voice") !== "0",
  voice: localStorage.getItem("vb_voice") || "",
  model: localStorage.getItem("vb_model") || "",
  showGm: false,
  lastTracesByMsgId: new Map(),
  playingBtn: null,
  ttsObjectUrl: null,
  recorder: null,
};

// --- Utilities ---

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdown(md) {
  const safe = esc(md || "");
  const blocks = safe.split(/\n{2,}/);
  return blocks
    .map((block) => {
      const lines = block.split("\n");
      if (lines.every((l) => /^\s*[-*]\s+/.test(l))) {
        const items = lines.map((l) => `<li>${inlineMd(l.replace(/^\s*[-*]\s+/, ""))}</li>`).join("");
        return `<ul>${items}</ul>`;
      }
      const html = lines.map((l) => inlineMd(l.replace(/^#{1,4}\s+/, ""))).join("<br>");
      return `<p>${html}</p>`;
    })
    .join("");
}

function inlineMd(text) {
  return text
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>")
    .replace(/_([^_]+)_/g, "<em>$1</em>");
}

function showToast(msg) {
  const existing = document.querySelector(".toast");
  if (existing) existing.remove();
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

async function apiJson(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function fmtMod(n) {
  return n >= 0 ? `+${n}` : `${n}`;
}

// --- Boot ---

async function boot() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  updateTtsButton();
  bindEvents();

  try {
    appState.config = await apiJson("/api/config");
    if (!appState.voice) {
      appState.voice = appState.config.voice?.default_voice || "bm_george";
    }
    if (!appState.model) {
      appState.model = appState.config.model || "";
    }
    const campaigns = appState.config.campaigns || [];
    const savedValid = appState.campaignName && campaigns.some((c) => c.name === appState.campaignName);
    if (savedValid) {
      await loadCampaign(appState.campaignName);
    } else if (campaigns.length > 0) {
      await loadCampaign(campaigns[0].name);
    } else {
      renderEmptyState();
    }
  } catch (err) {
    els.campaignSub.textContent = "Offline or server error";
    showToast(err.message);
  }
}

async function loadCampaign(name) {
  appState.campaignName = name;
  localStorage.setItem("vb_campaign", name);
  appState.gmState = null;
  appState.showGm = false;
  appState.state = await apiJson(`/api/campaigns/${encodeURIComponent(name)}`);
  renderAll();
  scrollChronicleToBottom();
}

// --- Rendering ---

function renderEmptyState() {
  els.campaignTitle.textContent = "Solo DM";
  els.campaignSub.textContent = "No active campaign";
  els.vitalsBar.hidden = true;
  els.clockStrip.hidden = true;
  els.deadBanner.hidden = true;
  els.chronicle.innerHTML = `
    <div class="empty-state">
      <h1>Begin a chronicle</h1>
      <p>Choose a setting, roll a character, and play by text or voice with un-fudgeable dice and Blades-style clocks.</p>
      <button id="btn-empty-start" class="primary-btn" type="button">New campaign</button>
    </div>
  `;
  document.getElementById("btn-empty-start")?.addEventListener("click", openNewCampaignModal);
}

function renderAll() {
  const st = appState.state;
  if (!st) {
    renderEmptyState();
    return;
  }
  const { campaign, character, clocks, messages } = st;
  els.campaignTitle.textContent = campaign.setting_title;
  els.campaignSub.textContent = `${character.name} — Day ${campaign.day}, ${campaign.phase}`;

  els.vitalsBar.hidden = false;
  els.vitalLocation.textContent = character.location;
  els.vitalWounds.textContent = `Wounds ${character.wounds}/${character.max_wounds}`;
  els.vitalWounds.className = `vital-chip${character.wounds >= 2 ? " hurt" : ""}`;
  els.vitalSupply.textContent = `Supply ${character.supply}/${character.max_supply}`;
  els.vitalSupply.className = `vital-chip${character.supply <= 1 ? " low" : ""}`;

  // Visible clocks strip
  const visibleClocks = (clocks || []).filter((c) => c.visible);
  if (visibleClocks.length > 0) {
    els.clockStrip.hidden = false;
    els.clockStrip.innerHTML = visibleClocks
      .map((c) => {
        const hot = c.kind === "threat" && c.filled >= c.segments - 1 ? " hot" : "";
        const segs = Array.from({ length: c.segments }, (_, i) => {
          const filled = i < c.filled ? ` filled ${c.kind}` : "";
          return `<span class="clock-seg${filled}"></span>`;
        }).join("");
        return `<button class="clock-pill ${c.kind}${hot}" type="button" data-open-clocks>
          <span>${esc(c.name)}</span>
          <span class="clock-segs">${segs}</span>
        </button>`;
      })
      .join("");
    els.clockStrip.querySelectorAll("[data-open-clocks]").forEach((btn) => {
      btn.addEventListener("click", () => openDrawer("clocks"));
    });
  } else {
    els.clockStrip.hidden = true;
    els.clockStrip.innerHTML = "";
  }

  // Dead banner
  if (!character.alive) {
    els.deadBanner.hidden = false;
    els.deadText.textContent = `${character.name} died at ${character.location} (${character.cause_of_death || "fallen"}). The world persists.`;
    els.inputAction.disabled = true;
    els.btnSend.disabled = true;
    els.btnMic.disabled = true;
  } else {
    els.deadBanner.hidden = true;
    els.inputAction.disabled = appState.busy;
    els.btnSend.disabled = appState.busy;
    els.btnMic.disabled = appState.busy;
  }

  // Chronicle
  els.chronicle.innerHTML = "";
  for (const msg of messages || []) {
    const traces = appState.lastTracesByMsgId.get(msg.id);
    if (traces && traces.length > 0) {
      els.chronicle.appendChild(buildTraceGroup(traces));
    }
    els.chronicle.appendChild(buildMessageEl(msg));
  }

  if (els.drawer.classList.contains("open")) {
    renderDrawerTab();
  }
}

function buildTraceGroup(traces) {
  const wrap = document.createElement("div");
  wrap.className = "trace-group";
  for (const t of traces) {
    const slip = document.createElement("div");
    slip.className = `trace-slip ${t.kind}`;
    slip.textContent = t.text;
    wrap.appendChild(slip);
  }
  return wrap;
}

function buildMessageEl(msg) {
  const wrap = document.createElement("article");
  if (msg.role === "user") {
    wrap.className = "entry entry-player";
    wrap.textContent = msg.content;
    return wrap;
  }
  wrap.className = "entry entry-dm";
  wrap.innerHTML = renderMarkdown(msg.content);
  const tools = document.createElement("div");
  tools.className = "entry-dm-tools";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "speak-btn";
  btn.textContent = "Listen";
  btn.addEventListener("click", () => speakText(msg.content, btn));
  tools.appendChild(btn);
  wrap.appendChild(tools);
  return wrap;
}

function scrollChronicleToBottom() {
  requestAnimationFrame(() => {
    els.chronicle.scrollTop = els.chronicle.scrollHeight;
  });
}

// --- Turn submission ---

async function submitTurn(text) {
  const clean = text.trim();
  if (!clean || appState.busy || !appState.campaignName) return;

  unlockAudio();
  appState.busy = true;
  els.inputAction.value = "";
  autoSizeTextarea();
  els.inputAction.disabled = true;
  els.btnSend.disabled = true;
  els.btnMic.disabled = true;

  // Optimistic player entry + thinking line
  const playerNode = document.createElement("article");
  playerNode.className = "entry entry-player";
  playerNode.textContent = clean;
  els.chronicle.appendChild(playerNode);

  const thinking = document.createElement("div");
  thinking.className = "thinking";
  thinking.textContent = "The DM considers the dice…";
  els.chronicle.appendChild(thinking);
  scrollChronicleToBottom();

  try {
    const res = await apiJson(`/api/campaigns/${encodeURIComponent(appState.campaignName)}/turn`, {
      method: "POST",
      body: JSON.stringify({ text: clean, model: appState.model || null }),
    });
    appState.state = res.state;
    const msgs = res.state.messages || [];
    const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");
    if (lastAssistant && res.traces?.length) {
      appState.lastTracesByMsgId.set(lastAssistant.id, res.traces);
    }
    appState.busy = false;
    renderAll();
    scrollChronicleToBottom();
    if (appState.readAloud && res.reply) {
      const lastBtn = els.chronicle.querySelector(".entry-dm:last-of-type .speak-btn");
      speakText(res.reply, lastBtn);
    }
  } catch (err) {
    thinking.remove();
    appState.busy = false;
    renderAll();
    els.inputAction.value = clean;
    autoSizeTextarea();
    showToast(err.message);
  }
}

// --- TTS playback (Kokoro on ml.lan or OpenAI) ---

function unlockAudio() {
  // Warm up the audio element on a user gesture so iOS Safari allows async playback after fetch().
  try {
    els.ttsAudio.muted = true;
    const p = els.ttsAudio.play();
    if (p && typeof p.catch === "function") p.catch(() => {});
    els.ttsAudio.pause();
    els.ttsAudio.muted = false;
  } catch {
    // ignore
  }
}

function stopAudio() {
  els.ttsAudio.pause();
  els.ttsAudio.currentTime = 0;
  if (appState.playingBtn) {
    appState.playingBtn.textContent = "Listen";
    appState.playingBtn.classList.remove("playing");
    appState.playingBtn = null;
  }
}

async function speakText(text, btnEl) {
  if (appState.playingBtn && appState.playingBtn === btnEl && !els.ttsAudio.paused) {
    stopAudio();
    return;
  }
  stopAudio();
  if (btnEl) {
    btnEl.textContent = "Loading…";
    btnEl.classList.add("playing");
    appState.playingBtn = btnEl;
  }
  try {
    const res = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, voice: appState.voice || null }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `TTS failed (${res.status})`);
    }
    const blob = await res.blob();
    if (appState.ttsObjectUrl) URL.revokeObjectURL(appState.ttsObjectUrl);
    appState.ttsObjectUrl = URL.createObjectURL(blob);
    els.ttsAudio.src = appState.ttsObjectUrl;
    if (btnEl) btnEl.textContent = "Stop";
    await els.ttsAudio.play();
  } catch (err) {
    stopAudio();
    showToast(err.message);
  }
}

els.ttsAudio.addEventListener("ended", stopAudio);
els.ttsAudio.addEventListener("error", stopAudio);

function updateTtsButton() {
  els.btnTtsToggle.setAttribute("aria-pressed", appState.readAloud ? "true" : "false");
  els.ttsWaves.style.opacity = appState.readAloud ? "1" : "0.25";
}

// --- Universal 16kHz PCM WAV Microphone Recorder (works on iOS Safari & desktop without ffmpeg) ---

async function toggleMic() {
  if (appState.recorder) {
    await stopRecordingAndTranscribe();
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showToast("Mic requires HTTPS on a phone (or use your iPhone keyboard dictation mic).");
    return;
  }
  unlockAudio();
  stopAudio();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    const source = ctx.createMediaStreamSource(stream);
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    const chunks = [];
    processor.onaudioprocess = (ev) => {
      chunks.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
    };
    source.connect(processor);
    processor.connect(ctx.destination);

    const startedAt = Date.now();
    els.btnMic.classList.add("recording");
    els.micTimer.hidden = false;
    els.micTimer.textContent = "0:00";
    const interval = setInterval(() => {
      const secs = Math.floor((Date.now() - startedAt) / 1000);
      els.micTimer.textContent = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
    }, 250);

    appState.recorder = { stream, ctx, source, processor, chunks, interval };
  } catch (err) {
    showToast(`Mic error: ${err.message}`);
  }
}

async function stopRecordingAndTranscribe() {
  const rec = appState.recorder;
  if (!rec) return;
  appState.recorder = null;
  clearInterval(rec.interval);
  rec.processor.disconnect();
  rec.source.disconnect();
  rec.stream.getTracks().forEach((t) => t.stop());
  const sampleRate = rec.ctx.sampleRate;
  await rec.ctx.close().catch(() => {});

  els.btnMic.classList.remove("recording");
  els.micTimer.hidden = true;

  const wavBuffer = encodeWav16k(rec.chunks, sampleRate);
  els.inputAction.placeholder = "Transcribing…";
  try {
    const res = await fetch("/api/stt", {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: wavBuffer,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `STT failed (${res.status})`);
    const transcript = (data.text || "").trim();
    if (!transcript) {
      showToast("Didn't catch any speech.");
      return;
    }
    if (appState.autoSendVoice && appState.campaignName && appState.state?.character?.alive) {
      await submitTurn(transcript);
    } else {
      els.inputAction.value = els.inputAction.value ? `${els.inputAction.value} ${transcript}` : transcript;
      autoSizeTextarea();
      els.inputAction.focus();
    }
  } catch (err) {
    showToast(err.message);
  } finally {
    els.inputAction.placeholder = "What do you do?";
  }
}

function encodeWav16k(floatChunks, inputRate) {
  let totalLen = 0;
  for (const c of floatChunks) totalLen += c.length;
  const merged = new Float32Array(totalLen);
  let offset = 0;
  for (const c of floatChunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  const targetRate = 16000;
  const ratio = inputRate / targetRate;
  const outLen = Math.max(1, Math.floor(merged.length / ratio));
  const buffer = new ArrayBuffer(44 + outLen * 2);
  const view = new DataView(buffer);

  const writeStr = (pos, s) => {
    for (let i = 0; i < s.length; i++) view.setUint8(pos + i, s.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + outLen * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, outLen * 2, true);

  let pos = 44;
  for (let i = 0; i < outLen; i++) {
    const sample = Math.max(-1, Math.min(1, merged[Math.floor(i * ratio)] || 0));
    view.setInt16(pos, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
    pos += 2;
  }
  return buffer;
}

// --- Drawer ---

function openDrawer(tab = "sheet") {
  appState.activeTab = tab;
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
  });
  els.drawerBackdrop.hidden = false;
  els.drawer.classList.add("open");
  els.drawer.setAttribute("aria-hidden", "false");
  renderDrawerTab();
}

function closeDrawer() {
  els.drawerBackdrop.hidden = true;
  els.drawer.classList.remove("open");
  els.drawer.setAttribute("aria-hidden", "true");
}

function renderDrawerTab() {
  const st = appState.state;
  const tab = appState.activeTab;

  if (tab === "setup") {
    renderOptionsTab();
    return;
  }
  if (!st) {
    els.drawerBody.innerHTML = `<p class="list-item-desc">Start or select a campaign first.</p>`;
    return;
  }
  if (tab === "sheet") {
    const ch = st.character;
    const inv = ch.inventory.length
      ? ch.inventory.map((i) => `<span class="chip">${esc(i)}</span>`).join("")
      : `<span class="list-item-desc">Empty</span>`;
    const conds = ch.conditions.length
      ? ch.conditions.map((c) => `<span class="chip cond">${esc(c)}</span>`).join("")
      : `<span class="list-item-desc">None</span>`;
    els.drawerBody.innerHTML = `
      <div class="list-item-head">
        <span class="list-item-title">${esc(ch.name)}</span>
        <span class="list-item-meta">Day ${st.campaign.day}, ${esc(st.campaign.phase)}</span>
      </div>
      <p class="list-item-desc">${esc(ch.background)}</p>
      <div class="stat-grid">
        <div class="stat-box"><div class="stat-name">Grit</div><div class="stat-val">${fmtMod(ch.stats.grit)}</div></div>
        <div class="stat-box"><div class="stat-name">Cunning</div><div class="stat-val">${fmtMod(ch.stats.cunning)}</div></div>
        <div class="stat-box"><div class="stat-name">Nerve</div><div class="stat-val">${fmtMod(ch.stats.nerve)}</div></div>
        <div class="stat-box"><div class="stat-name">Wit</div><div class="stat-val">${fmtMod(ch.stats.wit)}</div></div>
      </div>
      <div class="list-item-head">
        <span>Wounds: <strong>${ch.wounds}/${ch.max_wounds}</strong> (${esc(ch.wound_label)})</span>
        <span>Supply: <strong>${ch.supply}/${ch.max_supply}</strong></span>
      </div>
      <div class="sheet-section"><h3>Inventory</h3><div class="chip-list">${inv}</div></div>
      <div class="sheet-section"><h3>Conditions</h3><div class="chip-list">${conds}</div></div>
      ${
        st.events?.length
          ? `<div class="sheet-section"><h3>Recent rolls & events</h3>${st.events
              .slice(-8)
              .reverse()
              .map((e) => `<div class="list-item"><div class="list-item-desc">Day ${e.day} (${esc(e.phase)}) — ${esc(e.summary)}</div></div>`)
              .join("")}</div>`
          : ""
      }
    `;
    return;
  }

  if (tab === "clocks") {
    const visible = (st.clocks || []).filter((c) => c.visible);
    if (!visible.length) {
      els.drawerBody.innerHTML = `<p class="list-item-desc">No active visible clocks.</p>`;
      return;
    }
    els.drawerBody.innerHTML = visible
      .map((c) => {
        const segs = Array.from({ length: c.segments }, (_, i) => {
          const filled = i < c.filled ? ` filled ${c.kind}` : "";
          return `<span class="clock-seg${filled}"></span>`;
        }).join("");
        return `<div class="list-item">
          <div class="list-item-head">
            <span class="list-item-title">${esc(c.name)}</span>
            <span class="list-item-meta">${c.filled}/${c.segments}</span>
          </div>
          <div style="margin:6px 0"><span class="clock-segs">${segs}</span></div>
          ${c.description ? `<p class="list-item-desc">${esc(c.description)}</p>` : ""}
        </div>`;
      })
      .join("");
    return;
  }

  if (tab === "map") {
    const places = st.places || [];
    const graves = st.graves || [];
    els.drawerBody.innerHTML =
      places
        .map((p) => {
          const here = p.name.toLowerCase() === st.character.location.toLowerCase();
          return `<div class="list-item">
            <div class="list-item-head">
              <span class="list-item-title">${esc(p.name)}</span>
              ${here ? `<span class="list-item-meta" style="color:var(--brass)">Here</span>` : ""}
            </div>
            ${p.description ? `<p class="list-item-desc">${esc(p.description)}</p>` : ""}
            ${p.connections?.length ? `<p class="list-item-desc">Exits: ${esc(p.connections.join(", "))}</p>` : ""}
            ${p.notes ? `<p class="list-item-desc" style="color:var(--brass)">${esc(p.notes)}</p>` : ""}
          </div>`;
        })
        .join("") +
      (graves.length
        ? `<div class="sheet-section"><h3>Fallen characters</h3>${graves
            .map(
              (g) =>
                `<div class="list-item"><div class="list-item-title">${esc(g.character_name)}</div><p class="list-item-desc">Day ${g.day} at ${esc(g.location)} — ${esc(g.cause_of_death)}</p></div>`,
            )
            .join("")}</div>`
        : "");
    return;
  }

  if (tab === "npcs") {
    const npcs = st.npcs || [];
    if (!npcs.length) {
      els.drawerBody.innerHTML = `<p class="list-item-desc">No people or factions met yet.</p>`;
      return;
    }
    els.drawerBody.innerHTML = npcs
      .map(
        (n) => `<div class="list-item">
          <div class="list-item-head">
            <span class="list-item-title">${esc(n.name)}</span>
            <span class="list-item-meta">${esc(n.disposition)}</span>
          </div>
          <p class="list-item-desc">${esc(n.location)}${n.description ? ` — ${esc(n.description)}` : ""}</p>
        </div>`,
      )
      .join("");
  }
}

function renderOptionsTab() {
  const voiceCfg = appState.config?.voice || { voices: ["bm_george"], stt_available: false, tts_available: false };
  const voiceOptions = (voiceCfg.voices || ["bm_george"])
    .map((v) => `<option value="${esc(v)}"${v === appState.voice ? " selected" : ""}>${esc(v)}</option>`)
    .join("");

  let gmHtml = "";
  if (appState.showGm && appState.gmState) {
    const hiddenClocks = (appState.gmState.clocks || []).filter((c) => !c.visible);
    const notes = Object.entries(appState.gmState.gm_notes || {});
    gmHtml = `
      <div class="sheet-section">
        <h3>Behind the GM screen</h3>
        ${hiddenClocks
          .map(
            (c) =>
              `<div class="list-item"><div class="list-item-head"><span class="list-item-title">${esc(c.name)}</span><span class="list-item-meta">${c.filled}/${c.segments}</span></div><p class="list-item-desc">${esc(c.description)}</p></div>`,
          )
          .join("")}
        ${notes
          .map(
            ([k, v]) =>
              `<div class="list-item"><div class="list-item-title">${esc(k)}</div><p class="list-item-desc">${esc(v)}</p></div>`,
          )
          .join("")}
      </div>
    `;
  }

  els.drawerBody.innerHTML = `
    <div class="toggle-row">
      <span>Auto-send voice transcripts</span>
      <input id="opt-autosend" type="checkbox"${appState.autoSendVoice ? " checked" : ""}>
    </div>
    <div class="field" style="margin-top:14px">
      <label for="opt-voice">Narrator voice (${voiceCfg.tts_available ? "online" : "offline"})</label>
      <select id="opt-voice">${voiceOptions}</select>
    </div>
    <div class="field">
      <label for="opt-model">LLM model slug (OpenRouter / OpenAI-compatible)</label>
      <input id="opt-model" type="text" value="${esc(appState.model)}" placeholder="deepseek/deepseek-v4.1-flash">
    </div>
    <p class="list-item-desc">Whisper STT: ${voiceCfg.stt_available ? "connected" : "unreachable"} · Kokoro TTS: ${voiceCfg.tts_available ? "connected" : "unreachable"}</p>
    <div class="row-btns">
      <button id="opt-campaigns" class="secondary-btn" type="button">Switch campaign</button>
      <button id="opt-gm-toggle" class="secondary-btn" type="button">${appState.showGm ? "Hide GM notes" : "Peek GM screen"}</button>
    </div>
    ${gmHtml}
  `;

  document.getElementById("opt-autosend")?.addEventListener("change", (e) => {
    appState.autoSendVoice = e.target.checked;
    localStorage.setItem("vb_auto_send_voice", appState.autoSendVoice ? "1" : "0");
  });
  document.getElementById("opt-voice")?.addEventListener("change", (e) => {
    appState.voice = e.target.value;
    localStorage.setItem("vb_voice", appState.voice);
  });
  document.getElementById("opt-model")?.addEventListener("change", (e) => {
    appState.model = e.target.value.trim();
    localStorage.setItem("vb_model", appState.model);
    showToast(`Model set to ${appState.model || "server default"}`);
  });
  document.getElementById("opt-campaigns")?.addEventListener("click", () => {
    closeDrawer();
    openCampaignsModal();
  });
  document.getElementById("opt-gm-toggle")?.addEventListener("click", async () => {
    if (!appState.campaignName) return;
    if (appState.showGm) {
      appState.showGm = false;
      renderOptionsTab();
      return;
    }
    try {
      appState.gmState = await apiJson(`/api/campaigns/${encodeURIComponent(appState.campaignName)}?include_gm=true`);
      appState.showGm = true;
      renderOptionsTab();
    } catch (err) {
      showToast(err.message);
    }
  });
}

// --- Modals (Campaign picker, New campaign, New character) ---

function openModal(title, html) {
  els.modalTitle.textContent = title;
  els.modalBody.innerHTML = html;
  els.modalBackdrop.hidden = false;
  els.modal.classList.add("open");
  els.modal.setAttribute("aria-hidden", "false");
}

function closeModal() {
  els.modalBackdrop.hidden = true;
  els.modal.classList.remove("open");
  els.modal.setAttribute("aria-hidden", "true");
}

async function openCampaignsModal() {
  const data = await apiJson("/api/campaigns").catch(() => ({ campaigns: [] }));
  const list = data.campaigns || [];
  const items = list.length
    ? list
        .map(
          (c) => `<button class="setting-card${c.name === appState.campaignName ? " selected" : ""}" data-pick="${esc(c.name)}" type="button">
            <strong>${esc(c.name)} — ${esc(c.setting_title)}</strong>
            <span>${esc(c.char_name)} (${c.alive ? "alive" : "dead"}) at ${esc(c.location)}, Day ${c.day}</span>
          </button>`,
        )
        .join("")
    : `<p class="list-item-desc">No saved campaigns yet.</p>`;

  openModal(
    "Campaigns",
    `${items}<div class="row-btns"><button id="btn-modal-new" class="primary-btn" type="button">New campaign</button></div>`,
  );

  els.modalBody.querySelectorAll("[data-pick]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      closeModal();
      await loadCampaign(btn.dataset.pick);
    });
  });
  document.getElementById("btn-modal-new")?.addEventListener("click", openNewCampaignModal);
}

function openNewCampaignModal() {
  const settings = appState.config?.settings || [];
  let selected = settings[0]?.slug || "frontier-osr";
  const currentSetting = () => settings.find((s) => s.slug === selected) || settings[0];

  const cards = settings
    .map(
      (s) => `<button class="setting-card${s.slug === selected ? " selected" : ""}" data-slug="${esc(s.slug)}" type="button">
        <strong>${esc(s.title)}</strong>
        <span>${esc(s.tagline)}</span>
      </button>`,
    )
    .join("");

  openModal(
    "New campaign",
    `
      ${cards}
      <div class="field"><label for="nc-campaign">Campaign name</label><input id="nc-campaign" type="text" value="${esc(selected)}-${Math.floor(Math.random() * 90 + 10)}"></div>
      <div class="field"><label for="nc-name">Character name</label><input id="nc-name" type="text" value="${esc(currentSetting()?.default_name || "")}"></div>
      <div class="field"><label for="nc-bg">Background</label><input id="nc-bg" type="text" value="${esc(currentSetting()?.default_background || "")}"></div>
      <div class="row-btns">
        <button id="nc-submit" class="primary-btn" type="button">Start campaign</button>
      </div>
    `,
  );

  els.modalBody.querySelectorAll("[data-slug]").forEach((btn) => {
    btn.addEventListener("click", () => {
      selected = btn.dataset.slug;
      els.modalBody.querySelectorAll("[data-slug]").forEach((b) => b.classList.toggle("selected", b === btn));
      const s = currentSetting();
      if (s) {
        document.getElementById("nc-campaign").value = `${s.slug}-${Math.floor(Math.random() * 90 + 10)}`;
        document.getElementById("nc-name").value = s.default_name;
        document.getElementById("nc-bg").value = s.default_background;
      }
    });
  });

  document.getElementById("nc-submit")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "Setting the scene…";
    unlockAudio();
    try {
      const res = await apiJson("/api/campaigns", {
        method: "POST",
        body: JSON.stringify({
          campaign: document.getElementById("nc-campaign").value.trim() || selected,
          setting: selected,
          char_name: document.getElementById("nc-name").value.trim(),
          char_background: document.getElementById("nc-bg").value.trim(),
          model: appState.model || null,
        }),
      });
      appState.campaignName = res.campaign;
      localStorage.setItem("vb_campaign", res.campaign);
      appState.state = res.state;
      closeModal();
      renderAll();
      scrollChronicleToBottom();
      if (appState.readAloud && res.reply) {
        const lastBtn = els.chronicle.querySelector(".entry-dm:last-of-type .speak-btn");
        speakText(res.reply, lastBtn);
      }
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Start campaign";
      showToast(err.message);
    }
  });
}

function openNewCharModal() {
  openModal(
    "New character",
    `
      <p class="list-item-desc" style="margin-bottom:14px">Two days pass. The world, clocks, and your last character's bones stay where they were.</p>
      <div class="field"><label for="rc-name">Character name</label><input id="rc-name" type="text" placeholder="Leave blank for setting default"></div>
      <div class="field"><label for="rc-bg">Background</label><input id="rc-bg" type="text" placeholder="Leave blank for setting default"></div>
      <div class="row-btns"><button id="rc-submit" class="primary-btn" type="button">Enter the world</button></div>
    `,
  );
  document.getElementById("rc-submit")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "Waking…";
    try {
      const res = await apiJson(`/api/campaigns/${encodeURIComponent(appState.campaignName)}/newchar`, {
        method: "POST",
        body: JSON.stringify({
          char_name: document.getElementById("rc-name").value.trim(),
          char_background: document.getElementById("rc-bg").value.trim(),
          model: appState.model || null,
        }),
      });
      appState.state = res.state;
      closeModal();
      renderAll();
      scrollChronicleToBottom();
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Enter the world";
      showToast(err.message);
    }
  });
}

// --- Events ---

function autoSizeTextarea() {
  els.inputAction.style.height = "auto";
  els.inputAction.style.height = `${Math.min(els.inputAction.scrollHeight, 140)}px`;
}

function bindEvents() {
  els.btnCampaigns.addEventListener("click", openCampaignsModal);
  els.btnSheet.addEventListener("click", () => openDrawer("sheet"));
  els.drawerBackdrop.addEventListener("click", closeDrawer);
  els.modalBackdrop.addEventListener("click", closeModal);
  els.btnModalClose.addEventListener("click", closeModal);
  els.btnNewcharOpen.addEventListener("click", openNewCharModal);
  els.btnMic.addEventListener("click", toggleMic);

  els.btnTtsToggle.addEventListener("click", () => {
    appState.readAloud = !appState.readAloud;
    localStorage.setItem("vb_read_aloud", appState.readAloud ? "1" : "0");
    updateTtsButton();
    if (!appState.readAloud) stopAudio();
    showToast(appState.readAloud ? "Read DM aloud enabled" : "Read DM aloud muted");
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      appState.activeTab = btn.dataset.tab;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderDrawerTab();
    });
  });

  els.inputAction.addEventListener("input", autoSizeTextarea);
  els.inputAction.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      els.composer.requestSubmit();
    }
  });

  els.composer.addEventListener("submit", (e) => {
    e.preventDefault();
    submitTurn(els.inputAction.value);
  });
}

boot();
