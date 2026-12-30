const ACCENT_PRESETS = [
  { name: "\u00cdndigo", hex: "#7c5cff" },
  { name: "Azul", hex: "#3b82f6" },
  { name: "Verde", hex: "#22c55e" },
  { name: "Cian", hex: "#06b6d4" },
  { name: "Rosa", hex: "#ec4899" },
  { name: "\u00c1mbar", hex: "#f59e0b" },
];

const ACCOUNT_PRESETS = [
  "#7c5cff",
  "#06b6d4",
  "#22c55e",
  "#f59e0b",
  "#ec4899",
  "#3b82f6",
];

const RES_OPTIONS = [
  { value: "Por defecto", label: "Por defecto" },
  { value: "1280x720", label: "1280x720" },
  { value: "1600x900", label: "1600x900" },
  { value: "1920x1080", label: "1920x1080" },
  { value: "2560x1440", label: "2560x1440" },
];

const state = {
  api: null,
  boot: null,
  activeView: "home",
  logOffset: 0,
  logPollTimer: null,
  msPollTimer: null,
  msUri: "",
  accentTimer: null,
  acctColorTimers: {},
  modalAction: null,
  settingsTab: "game",
};

const skinCtrl = {
  uuid: null,
  cache: {},
  yaw: -24,
  pitch: -12,
  velYaw: 0,
  velPitch: 0,
  dragging: false,
  lastX: 0,
  lastY: 0,
  lastMoveTs: 0,
  lastReleaseTs: 0,
  lastFrameTs: 0,
  rafId: null,
  fallbackUrl: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function hexToRgb(hex) {
  const clean = String(hex || "").replace("#", "");
  if (clean.length !== 6) return [124, 92, 255];
  const n = parseInt(clean, 16);
  if (Number.isNaN(n)) return [124, 92, 255];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function pickContrastText(rgb) {
  const lum = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
  return lum > 0.66 ? "#111318" : "#ffffff";
}

function applyTheme(mode, accentHex) {
  const safeMode = mode === "dark" ? "dark" : "acrylic";
  document.documentElement.dataset.theme = safeMode;
  $("theme-acrylic").classList.toggle("active", safeMode === "acrylic");
  $("theme-dark").classList.toggle("active", safeMode === "dark");

  const hex = /^#[0-9a-fA-F]{6}$/.test(accentHex || "") ? accentHex : "#7c5cff";
  const rgb = hexToRgb(hex);
  const root = document.documentElement.style;
  root.setProperty("--accent", hex);
  root.setProperty("--accent-rgb", `${rgb[0]}, ${rgb[1]}, ${rgb[2]}`);
  root.setProperty("--accent-soft", `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0.18)`);
  root.setProperty("--accent-border", `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0.45)`);
  root.setProperty("--accent-text", pickContrastText(rgb));

  $("accent-custom").value = hex;
  document.querySelectorAll(".swatch").forEach((el) => {
    el.classList.toggle("active", el.dataset.hex.toLowerCase() === hex.toLowerCase());
  });
}

function cubeSvg(size, variant) {
  const top = variant === "modded" ? "#8b6eff" : "#46b65a";
  const hi = variant === "modded" ? "#b29cff" : "#63d673";
  const body = variant === "modded" ? "#2d2848" : "#5c3d28";
  return `<svg viewBox="0 0 48 48" width="${size}" height="${size}" fill="none">
    <rect x="6" y="10" width="36" height="32" rx="7" fill="${body}"/>
    <path d="M6 17a7 7 0 0 1 7-7h22a7 7 0 0 1 7 7v4l-5 3-6-3-7 4-6-4-6 3-6-3v-4z" fill="${top}"/>
    <path d="M6 17a7 7 0 0 1 7-7h22a7 7 0 0 1 7 7v1H6v-1z" fill="${hi}"/>
  </svg>`;
}

/* ---------------------------------------------------------
   Cabeza 3D CSS (Steve procedural como respaldo sin red)
--------------------------------------------------------- */
function getFallbackSteveUrl() {
  if (skinCtrl.fallbackUrl) return skinCtrl.fallbackUrl;
  const cv = document.createElement("canvas");
  cv.width = 64;
  cv.height = 64;
  const ctx = cv.getContext("2d");

  const skin = "#c99772";
  const skinDark = "#b5825d";
  const hair = "#3b2618";
  const hairHi = "#4a3020";

  // Top (8,0) y Bottom (16,0)
  ctx.fillStyle = hair;
  ctx.fillRect(8, 0, 8, 8);
  ctx.fillStyle = hairHi;
  ctx.fillRect(10, 2, 3, 2);
  ctx.fillStyle = skinDark;
  ctx.fillRect(16, 0, 8, 8);

  // Right (0,8), Front (8,8), Left (16,8), Back (24,8)
  ctx.fillStyle = skin;
  ctx.fillRect(0, 8, 32, 8);
  ctx.fillStyle = hair;
  ctx.fillRect(24, 8, 8, 8);
  ctx.fillRect(0, 8, 8, 4);
  ctx.fillRect(0, 8, 3, 5);
  ctx.fillRect(16, 8, 8, 4);
  ctx.fillRect(21, 8, 3, 5);
  ctx.fillRect(8, 8, 8, 2);
  ctx.fillRect(8, 10, 1, 1);
  ctx.fillRect(15, 10, 1, 1);

  // Ojos, nariz y boca en Front (8,8)
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(9, 12, 1, 1);
  ctx.fillRect(14, 12, 1, 1);
  ctx.fillStyle = "#4b41b8";
  ctx.fillRect(10, 12, 1, 1);
  ctx.fillRect(13, 12, 1, 1);
  ctx.fillStyle = "#9f6c4e";
  ctx.fillRect(11, 13, 2, 1);
  ctx.fillStyle = "#5c3926";
  ctx.fillRect(10, 14, 4, 1);
  ctx.fillStyle = skinDark;
  ctx.fillRect(10, 15, 4, 1);

  skinCtrl.fallbackUrl = cv.toDataURL("image/png");
  return skinCtrl.fallbackUrl;
}

function extractFaceDataUrl(img, sx, sy, flipY, tint) {
  const cv = document.createElement("canvas");
  cv.width = 8;
  cv.height = 8;
  const ctx = cv.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  if (flipY) {
    ctx.translate(0, 8);
    ctx.scale(1, -1);
  }
  ctx.drawImage(img, sx, sy, 8, 8, 0, 0, 8, 8);
  if (tint) {
    ctx.globalCompositeOperation = "source-atop";
    ctx.fillStyle = tint;
    ctx.fillRect(0, 0, 8, 8);
  }
  return cv.toDataURL("image/png");
}

function hasVisibleOverlay(img) {
  const cv = document.createElement("canvas");
  cv.width = 32;
  cv.height = 16;
  const ctx = cv.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(img, 32, 0, 32, 16, 0, 0, 32, 16);
  const data = ctx.getImageData(0, 0, 32, 16).data;
  let visibleCount = 0;
  let allOpaque = true;
  let sameAsFirst = true;
  const r0 = data[0];
  const g0 = data[1];
  const b0 = data[2];
  for (let i = 0; i < data.length; i += 4) {
    const a = data[i + 3];
    if (a > 0) visibleCount++;
    if (a < 255) allOpaque = false;
    if (data[i] !== r0 || data[i + 1] !== g0 || data[i + 2] !== b0) sameAsFirst = false;
  }
  if (visibleCount === 0) return false;
  if (img.height === 32 && allOpaque && sameAsFirst) return false;
  return true;
}

function applySkinTexture(dataUrl) {
  const img = new Image();
  img.onload = () => {
    const innerCoords = {
      top: [8, 0, false, "rgba(255,255,255,0.06)"],
      bottom: [16, 0, true, "rgba(0,0,0,0.22)"],
      right: [0, 8, false, "rgba(0,0,0,0.09)"],
      front: [8, 8, false, null],
      left: [16, 8, false, "rgba(0,0,0,0.09)"],
      back: [24, 8, false, "rgba(0,0,0,0.16)"],
    };
    const outerCoords = {
      top: [40, 0, false, null],
      bottom: [48, 0, true, null],
      right: [32, 8, false, null],
      front: [40, 8, false, null],
      left: [48, 8, false, null],
      back: [56, 8, false, null],
    };

    document.querySelectorAll('#skin-cube .face-img[data-layer="inner"]').forEach((el) => {
      const cfg = innerCoords[el.dataset.face];
      if (cfg) el.src = extractFaceDataUrl(img, cfg[0], cfg[1], cfg[2], cfg[3]);
    });

    const showOuter = hasVisibleOverlay(img);
    const outerWrap = $("skin-layer-outer");
    outerWrap.classList.toggle("hidden", !showOuter);
    if (showOuter) {
      document.querySelectorAll('#skin-cube .face-img[data-layer="outer"]').forEach((el) => {
        const cfg = outerCoords[el.dataset.face];
        if (cfg) el.src = extractFaceDataUrl(img, cfg[0], cfg[1], cfg[2], cfg[3]);
      });
    }
  };
  img.onerror = () => {
    if (dataUrl !== getFallbackSteveUrl()) {
      applySkinTexture(getFallbackSteveUrl());
    }
  };
  img.src = dataUrl;
}

function updateSkinCubeTransform() {
  const cube = $("skin-cube");
  if (!cube) return;
  cube.style.transform = `rotateX(${skinCtrl.pitch.toFixed(2)}deg) rotateY(${skinCtrl.yaw.toFixed(2)}deg)`;
}

function stepSkinLoop(ts) {
  skinCtrl.rafId = requestAnimationFrame(stepSkinLoop);
  if (!skinCtrl.lastFrameTs) skinCtrl.lastFrameTs = ts;
  const dt = Math.min((ts - skinCtrl.lastFrameTs) / 1000, 0.05);
  skinCtrl.lastFrameTs = ts;

  if (document.visibilityState !== "visible") return;
  if ($("skin-showcase").classList.contains("hidden")) return;

  if (!skinCtrl.dragging) {
    const sinceRelease = ts - skinCtrl.lastReleaseTs;
    const autoSpeed = 22; // grados por segundo
    if (sinceRelease < 1400) {
      skinCtrl.yaw += skinCtrl.velYaw * dt;
      skinCtrl.pitch += skinCtrl.velPitch * dt;
      const damp = Math.pow(0.08, dt);
      skinCtrl.velYaw *= damp;
      skinCtrl.velPitch *= damp;
    } else {
      skinCtrl.velYaw += (autoSpeed - skinCtrl.velYaw) * Math.min(1, dt * 2.2);
      skinCtrl.yaw += skinCtrl.velYaw * dt;
      skinCtrl.pitch += (-12 - skinCtrl.pitch) * Math.min(1, dt * 1.4);
    }
    skinCtrl.pitch = Math.max(-65, Math.min(65, skinCtrl.pitch));
    updateSkinCubeTransform();
  }
}

function bindSkinStageEvents() {
  const stage = $("skin-stage");
  if (!stage) return;

  stage.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    skinCtrl.dragging = true;
    skinCtrl.lastX = e.clientX;
    skinCtrl.lastY = e.clientY;
    skinCtrl.lastMoveTs = performance.now();
    skinCtrl.velYaw = 0;
    skinCtrl.velPitch = 0;
    try {
      stage.setPointerCapture(e.pointerId);
    } catch (_err) {}
  });

  stage.addEventListener("pointermove", (e) => {
    if (!skinCtrl.dragging) return;
    const now = performance.now();
    const dt = Math.max((now - skinCtrl.lastMoveTs) / 1000, 0.008);
    const dx = e.clientX - skinCtrl.lastX;
    const dy = e.clientY - skinCtrl.lastY;
    skinCtrl.lastX = e.clientX;
    skinCtrl.lastY = e.clientY;
    skinCtrl.lastMoveTs = now;

    const dYaw = dx * 0.65;
    const dPitch = -dy * 0.55;
    skinCtrl.yaw += dYaw;
    skinCtrl.pitch = Math.max(-65, Math.min(65, skinCtrl.pitch + dPitch));
    skinCtrl.velYaw = Math.max(-240, Math.min(240, dYaw / dt));
    skinCtrl.velPitch = Math.max(-180, Math.min(180, dPitch / dt));
    updateSkinCubeTransform();
  });

  const endDrag = () => {
    if (!skinCtrl.dragging) return;
    skinCtrl.dragging = false;
    skinCtrl.lastReleaseTs = performance.now();
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", endDrag);

  stage.addEventListener("dblclick", () => {
    skinCtrl.yaw = -24;
    skinCtrl.pitch = -12;
    skinCtrl.velYaw = 0;
    skinCtrl.velPitch = 0;
    skinCtrl.lastReleaseTs = 0;
    updateSkinCubeTransform();
  });

  if (!skinCtrl.rafId) {
    skinCtrl.rafId = requestAnimationFrame(stepSkinLoop);
  }
}

async function _origSyncSkinShowcase() {
  const box = $("skin-showcase");
  const active = state.boot && state.boot.active_account;
  const settings = (state.boot && state.boot.settings) || {};
  const showHead = settings.show_skin_head !== false;
  const headSize = Math.max(50, Math.min(110, parseInt(settings.skin_head_size, 10) || 74));
  box.style.setProperty("--head-size", `${headSize}px`);

  if (!active || !showHead) {
    box.classList.add("hidden");
    if (!active) skinCtrl.uuid = null;
    return;
  }

  const SKIN_WIDE_MIN_WIDTH = 1520;
  const canShowHere = state.activeView === "home" || window.innerWidth >= SKIN_WIDE_MIN_WIDTH;
  box.classList.toggle("hidden", !canShowHere);

  if (skinCtrl.uuid === active.uuid) return;
  const targetUuid = active.uuid;
  skinCtrl.uuid = targetUuid;

  if (skinCtrl.cache[targetUuid]) {
    applySkinTexture(skinCtrl.cache[targetUuid]);
    return;
  }

  applySkinTexture(getFallbackSteveUrl());
  if (!state.api || !state.api.get_skin_data) return;

  try {
    const res = await state.api.get_skin_data(targetUuid);
    if (res && res.ok && res.data_url) {
      skinCtrl.cache[targetUuid] = res.data_url;
      if (skinCtrl.uuid === targetUuid) {
        applySkinTexture(res.data_url);
      }
    }
  } catch (_err) {}
}

function previewAccountColor(uuid, hex) {
  if (!state.boot) return;
  (state.boot.accounts || []).forEach((a) => {
    if (a.uuid === uuid) a.color = hex;
  });
  if (state.boot.active_account && state.boot.active_account.uuid === uuid) {
    state.boot.active_account.color = hex;
  }
  const textCol = pickContrastText(hexToRgb(hex));
  document.querySelectorAll(`[data-acct-avatar="${CSS.escape(uuid)}"]`).forEach((el) => {
    el.style.background = hex;
    el.style.color = textCol;
  });
  if (state.boot.active_account && state.boot.active_account.uuid === uuid) {
    $("acct-avatar").style.background = hex;
    $("acct-avatar-letter").style.color = textCol;
  }
  document.querySelectorAll(`[data-acct-swatch-for="${CSS.escape(uuid)}"]`).forEach((sw) => {
    sw.classList.toggle("active", sw.dataset.hex.toLowerCase() === hex.toLowerCase());
  });
}

function saveAccountColorDebounced(uuid, hex, immediate = false) {
  previewAccountColor(uuid, hex);
  if (state.acctColorTimers[uuid]) {
    clearTimeout(state.acctColorTimers[uuid]);
  }
  const commit = async () => {
    const res = await state.api.set_account_color(uuid, hex);
    if (res && res.ok) state.boot = res.state;
  };
  if (immediate) commit();
  else state.acctColorTimers[uuid] = setTimeout(commit, 160);
}

/* ---------------------------------------------------------
   Menus, vistas y logica existente
--------------------------------------------------------- */
function closeAllMenus(except = null) {
  if (except !== $("acct-menu")) {
    $("acct-menu").classList.add("hidden");
  }
  document.querySelectorAll(".cselect-menu").forEach((m) => {
    if (m !== except) m.classList.add("hidden");
  });
}

function renderCustomSelect(container, { options, value, onChange, placeholder = "Seleccionar..." }) {
  container.innerHTML = "";
  if (!options || options.length === 0) {
    container.innerHTML = `<div class="cselect-btn" style="opacity:.6;cursor:default">${escapeHtml(placeholder)}</div>`;
    return;
  }
  const activeOpt =
    options.find((o) => o.value === value && !o.disabled) ||
    options.find((o) => !o.disabled) ||
    options[0];

  const wrap = document.createElement("div");
  wrap.className = "cselect";

  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "cselect-btn";
  btn.innerHTML = `<span class="cselect-label">${escapeHtml(activeOpt.label)}</span>
    <svg class="caret" viewBox="0 0 20 20" width="14" height="14" fill="currentColor"><path d="M5.5 7.5l4.5 4.5 4.5-4.5H5.5z"/></svg>`;

  const menu = document.createElement("div");
  menu.className = "cselect-menu hidden";

  options.forEach((opt) => {
    const item = document.createElement("button");
    item.type = "button";
    const isAct = opt.value === activeOpt.value && !opt.disabled;
    item.className = "cselect-opt" + (isAct ? " active" : "") + (opt.disabled ? " is-disabled" : "");
    item.textContent = opt.label;
    if (opt.disabled) {
      item.disabled = true;
    } else {
      item.addEventListener("click", (e) => {
        e.stopPropagation();
        menu.classList.add("hidden");
        if (opt.value !== activeOpt.value) {
          onChange(opt.value);
        }
      });
    }
    menu.appendChild(item);
  });

  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const wasHidden = menu.classList.contains("hidden");
    closeAllMenus(wasHidden ? menu : null);
    menu.classList.toggle("hidden", !wasHidden);
  });

  wrap.appendChild(btn);
  wrap.appendChild(menu);
  container.appendChild(wrap);
}

function _origGetEffectiveSource() {
  const b = state.boot;
  if (!b) return "koda";
  const hasMc = b.mc && b.mc.exists && b.mc.profiles.length > 0;
  if (b.settings.profile_source === "minecraft" && hasMc) return "minecraft";
  return "koda";
}

function getProfileRamInfo(source, profileId) {
  const s = (state.boot && state.boot.settings) || {};
  const globalMb = Math.max(512, parseInt(s.max_memory_mb, 10) || 4096);
  const overrides = s.profile_ram_overrides || {};
  const key = source === "minecraft" ? `mc:${profileId}` : `koda:${profileId}`;
  const customMb = profileId ? parseInt(overrides[key], 10) : NaN;
  if (!Number.isNaN(customMb) && customMb >= 512) {
    return { custom: true, mb: customMb, globalMb };
  }
  return { custom: false, mb: globalMb, globalMb };
}

function getKodaLoaderInfo(profileId) {
  const s = (state.boot && state.boot.settings) || {};
  const map = s.profile_loaders || {};
  const entry = profileId && map[profileId];
  if (entry && entry.loader === "fabric") {
    return { loader: "fabric", loader_version: entry.loader_version || "" };
  }
  return { loader: "vanilla", loader_version: "" };
}

function getSelectedMcProfile() {
  const profs = (state.boot && state.boot.mc && state.boot.mc.profiles) || [];
  if (!profs.length) return null;
  const targetId = state.boot.settings.last_mc_profile_id;
  return profs.find((p) => p.raw_id === targetId) || profs[0];
}

function setView(view, opts = {}) {
  state.activeView = view;
  const navHome = $("nav-home");
  const navMp = $("nav-modpacks");
  const navSet = $("nav-settings");
  if (navHome) navHome.classList.toggle("active", view === "home" || view === "instance");
  if (navMp) navMp.classList.toggle("active", view === "modpacks");
  if (navSet) navSet.classList.toggle("active", view === "settings");

  const vHome = $("view-home");
  const vInst = $("view-instance");
  const vMp = $("view-modpacks");
  const vSet = $("view-settings");
  if (vHome) vHome.classList.toggle("active", view === "home");
  if (vInst) vInst.classList.toggle("active", view === "instance");
  if (vMp) vMp.classList.toggle("active", view === "modpacks");
  if (vSet) vSet.classList.toggle("active", view === "settings");

  if (view !== "instance" && typeof renderSidebarInstanceCascade === "function") renderSidebarInstanceCascade(false);
  if (view === "home") {
    renderUnifiedHome();
  } else if (view === "instance") {
    renderInstanceView();
  } else if (view === "modpacks") {
    ensureModpacksInitialized();
  } else if (view === "settings" && $("java-details") && $("java-details").open) {
    loadJavas();
  }

  if (!opts || !opts.fromHistory) {
    if (typeof recordNavSnapshot === "function") {
      recordNavSnapshot();
    }
  }
  if (typeof syncNavHistoryButtons === "function") {
    syncNavHistoryButtons();
  }
  syncSkinShowcase();
}

function _origRenderTopbar() {
  const b = state.boot;
  const src = getEffectiveSource();
  const hasMc = b.mc && b.mc.exists && b.mc.profiles.length > 0;

  $("source-mc").disabled = !hasMc;
  $("source-mc").style.opacity = hasMc ? "1" : "0.4";
  $("source-mc").classList.toggle("active", src === "minecraft");
  $("source-koda").classList.toggle("active", src === "koda");

  const active = b.active_account;
  const accounts = b.accounts || [];
  if (active) {
    const col = active.color || "#7c5cff";
    const letter = active.username.charAt(0).toUpperCase();
    $("acct-name").textContent = active.username;
    $("acct-avatar").style.background = col;
    $("acct-avatar-letter").textContent = letter;
    $("acct-avatar-letter").style.color = pickContrastText(hexToRgb(col));
    $("acct-dot").classList.remove("offline");
  } else {
    $("acct-name").textContent = "Iniciar sesi\u00f3n";
    $("acct-avatar").style.background = "";
    $("acct-avatar-letter").textContent = "?";
    $("acct-avatar-letter").style.color = "#fff";
    $("acct-dot").classList.add("offline");
  }

  const list = $("acct-menu-list");
  list.innerHTML = "";
  if (accounts.length === 0) {
    const empty = document.createElement("div");
    empty.className = "menu-link";
    empty.style.cursor = "default";
    empty.textContent = "Sin cuentas vinculadas";
    list.appendChild(empty);
  } else {
    accounts.forEach((acc) => {
      const isAct = active && active.uuid === acc.uuid;
      const col = acc.color || "#7c5cff";
      const txtCol = pickContrastText(hexToRgb(col));
      const letter = acc.username.charAt(0).toUpperCase();
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "acct-menu-item" + (isAct ? " active" : "");
      btn.innerHTML = `
        <span class="acct-mini-avatar" data-acct-avatar="${escapeHtml(acc.uuid)}" style="background:${escapeHtml(col)};color:${txtCol}">
          ${escapeHtml(letter)}
          ${isAct ? '<span class="acct-dot acct-dot-sm"></span>' : ""}
        </span>
        <span class="acct-menu-name">${escapeHtml(acc.username)}</span>
      `;
      btn.addEventListener("click", async () => {
        $("acct-menu").classList.add("hidden");
        const res = await state.api.select_account(acc.uuid);
        if (res && res.ok) {
          state.boot = res.state;
          renderAll();
        }
      });
      list.appendChild(btn);
    });
  }
}

const instanceState = {
  source: null,
  profileId: null,
  tab: "content",
  category: "mods",
  loading: false,
  error: "",
  locked: false,
  summary: null,
  reqId: 0,
};

let lastLaunchSnapshot = null;
let launchClickPending = false;
let launchPendingTimer = null;
let launchingProfileLabel = "";
let profileCardSize = (() => {
  try {
    const saved = localStorage.getItem("koda_profile_size");
    return saved === "sm" || saved === "md" || saved === "lg" ? saved : "md";
  } catch (_err) {
    return "md";
  }
})();

function evaluateLaunchBusy(l) {
  if (!l || typeof l !== "object") return false;
  if (
    l.running === true ||
    l.active === true ||
    l.busy === true ||
    l.is_running === true ||
    l.is_busy === true ||
    l.launching === true ||
    l.is_launching === true ||
    l.downloading === true
  ) {
    return true;
  }
  const st = String(l.status || l.state || l.phase || "").trim().toLowerCase();
  if (
    st === "launching" ||
    st === "downloading" ||
    st === "preparing" ||
    st === "starting" ||
    st === "running" ||
    st === "verifying" ||
    st === "installing" ||
    st === "busy" ||
    st === "working"
  ) {
    return true;
  }
  if (
    st === "idle" ||
    st === "ready" ||
    st === "done" ||
    st === "stopped" ||
    st === "closed" ||
    st === "exited" ||
    st === "finished" ||
    st === "error" ||
    st === "failed" ||
    st === "canceled" ||
    st === "cancelled"
  ) {
    return false;
  }
  return false;
}

function isLaunchBusy(launch) {
  if (launch && typeof launch === "object") {
    return evaluateLaunchBusy(launch);
  }
  if (lastLaunchSnapshot && typeof lastLaunchSnapshot === "object") {
    return evaluateLaunchBusy(lastLaunchSnapshot);
  }
  return evaluateLaunchBusy(state.boot && state.boot.launch);
}

function syncPlayButtons(busy) {
  const locked = Boolean(busy || launchClickPending);
  document.querySelectorAll(".btn-play-sm").forEach((btn) => {
    const isBad = btn.dataset.bad === "1";
    btn.disabled = isBad || locked;
  });
  const qpBtn = document.getElementById("qp-play-btn");
  const qpLbl = document.getElementById("qp-play-label");
  if (qpBtn) {
    const isBad = qpBtn.dataset.bad === "1";
    qpBtn.disabled = isBad || locked;
  }
  if (qpLbl) {
    const lSt = (state.boot && state.boot.launch && state.boot.launch.status) || "";
    qpLbl.textContent = !locked ? "Jugar" : lSt === "running" ? "En juego" : "Iniciando...";
  }
}

function applyProfileSize(size) {
  const next = size === "sm" || size === "lg" ? size : "md";
  profileCardSize = next;
  try {
    localStorage.setItem("koda_profile_size", next);
  } catch (_err) {
  }
  const wrap = $("home-unified");
  const slot = $("home-launch-slot");
  [wrap, slot].forEach((el) => {
    if (!el) return;
    el.classList.remove("size-sm", "size-md", "size-lg");
    el.classList.add(`size-${next}`);
  });
  document.querySelectorAll(".hu-size-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.size === next);
  });
  if (typeof scheduleSkinClearance === "function") scheduleSkinClearance();
}

function clearLaunchPending() {
  launchClickPending = false;
  if (launchPendingTimer) {
    clearTimeout(launchPendingTimer);
    launchPendingTimer = null;
  }
}

function renderLaunchStrip(launch, forcedErr = "", persistSnapshot = true) {
  if (persistSnapshot && launch && typeof launch === "object") {
    clearLaunchPending();
    lastLaunchSnapshot = launch;
    if (state.boot) state.boot.launch = launch;
    if (!evaluateLaunchBusy(launch)) {
      launchingProfileLabel = "";
    }
  }

  let l = launch && typeof launch === "object" ? launch : (lastLaunchSnapshot || (state.boot && state.boot.launch) || {});
  let busy = evaluateLaunchBusy(l);
  if (!persistSnapshot && launchClickPending && !busy) {
    busy = true;
    l = {
      status: "starting",
      message: launchingProfileLabel
        ? `Iniciando ${launchingProfileLabel}...`
        : "Preparando Minecraft...",
    };
  }

  const st = String(l.status || l.state || l.phase || "").trim().toLowerCase();
  const err = forcedErr || l.error || (st === "error" || st === "failed" ? (l.message || l.status_text || "Error al iniciar Minecraft.") : "");
  const fallbackMsg = launchingProfileLabel
    ? `Preparando / ejecutando ${launchingProfileLabel}...`
    : "Preparando / ejecutando Minecraft...";
  const msg = forcedErr || l.message || l.status_text || l.phase || (busy ? fallbackMsg : "");
  const pct =
    typeof l.progress === "number" && !Number.isNaN(l.progress)
      ? Math.max(0, Math.min(100, l.progress <= 1 && l.progress > 0 ? Math.round(l.progress * 100) : Math.round(l.progress)))
      : null;

  const host = $("home-unified");
  const logBtnId = host ? host.dataset.legacyLogId : "";
  const slots = [$("home-launch-slot"), $("instance-launch-slot")];

  slots.forEach((slot) => {
    if (!slot) return;
    if (slot.id === "home-launch-slot") {
      slot.classList.remove("size-sm", "size-md", "size-lg");
      slot.classList.add(`size-${profileCardSize}`);
    }
    if (!busy && !err) {
      slot.innerHTML = "";
      return;
    }
    slot.innerHTML = `
      <div class="koda-launch-strip${err ? " is-err" : ""}">
        <div class="koda-launch-info">
          <div class="koda-launch-msg">${escapeHtml(err || msg)}</div>
          ${busy && pct !== null ? `<div class="koda-launch-prog"><div class="koda-launch-prog-fill" style="width:${pct}%"></div></div>` : ""}
        </div>
        <div class="koda-launch-actions">
          ${logBtnId ? `<button type="button" class="btn-ghost-xs koda-open-log-btn">Registro</button>` : ""}
          ${err && !busy ? `<button type="button" class="btn-ghost-xs koda-dismiss-err-btn">Cerrar</button>` : ""}
        </div>
      </div>
    `;
    const logBtn = slot.querySelector(".koda-open-log-btn");
    if (logBtn && logBtnId) {
      logBtn.addEventListener("click", () => {
        const legacyLog = document.getElementById(logBtnId);
        if (legacyLog) legacyLog.click();
      });
    }
    const dismissBtn = slot.querySelector(".koda-dismiss-err-btn");
    if (dismissBtn) {
      dismissBtn.addEventListener("click", () => {
        lastLaunchSnapshot = { status: "idle", running: false };
        if (state.boot) state.boot.launch = lastLaunchSnapshot;
        renderLaunchStrip(lastLaunchSnapshot, "", true);
      });
    }
  });

  syncPlayButtons(busy);
}

async function launchProfileDirect(source, profileId) {
  if (launchClickPending || isLaunchBusy()) {
    return;
  }

  const prof = findInstanceProfile(source, profileId);
  launchClickPending = true;
  launchingProfileLabel = prof && prof.name ? prof.name : "";
  syncPlayButtons(true);
  renderLaunchStrip(
    {
      status: "starting",
      message: launchingProfileLabel
        ? `Iniciando ${launchingProfileLabel}...`
        : "Preparando Minecraft...",
    },
    "",
    false
  );

  if (launchPendingTimer) clearTimeout(launchPendingTimer);
  launchPendingTimer = setTimeout(() => {
    if (launchClickPending && !evaluateLaunchBusy(lastLaunchSnapshot)) {
      clearLaunchPending();
      renderLaunchStrip(lastLaunchSnapshot || { status: "idle", running: false }, "", false);
    }
  }, 5000);

  let selRes;
  try {
    selRes =
      source === "minecraft"
        ? await state.api.select_mc_profile(profileId)
        : await state.api.select_koda_profile(profileId);
  } catch (_err) {
    selRes = { ok: false, error: "Error al seleccionar el perfil." };
  }

  if (!selRes || !selRes.ok) {
    clearLaunchPending();
    launchingProfileLabel = "";
    renderLaunchStrip(
      { status: "idle", running: false },
      (selRes && selRes.error) || "No se pudo seleccionar el perfil.",
      false
    );
    syncPlayButtons(false);
    return;
  }

  if (state.api && typeof state.api.record_recent_profile === "function") {
    try {
      const rRes = await state.api.record_recent_profile(source, profileId);
      if (rRes && rRes.ok && rRes.state) selRes.state = rRes.state;
    } catch (_err) {}
  }

  state.boot = selRes.state;
  renderAll();
  syncPlayButtons(true);

  const host = $("home-unified");
  const playId = host ? host.dataset.legacyPlayId : "";
  const legacyBtn = playId ? document.getElementById(playId) : null;
  if (legacyBtn) {
    legacyBtn.disabled = false;
    legacyBtn.click();
  } else if (state.api.launch_active) {
    try {
      const lres = await state.api.launch_active();
      if (lres && !lres.ok) {
        clearLaunchPending();
        launchingProfileLabel = "";
        renderLaunchStrip({ status: "idle", running: false }, lres.error || "No se pudo iniciar.", false);
        syncPlayButtons(false);
      }
    } catch (_err) {
      clearLaunchPending();
      launchingProfileLabel = "";
      renderLaunchStrip({ status: "idle", running: false }, "Error al iniciar Minecraft.", false);
      syncPlayButtons(false);
    }
  }
}

function playIconSvg() {
  return '<svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor"><polygon points="6,4 20,12 6,20"/></svg>';
}

function createSizeToggleEl() {
  const seg = document.createElement("div");
  seg.className = "hu-size-seg";
  seg.setAttribute("role", "group");
  seg.setAttribute("aria-label", "Tama\u00f1o de perfiles");
  [
    ["sm", "S", "Compacto"],
    ["md", "M", "Normal"],
    ["lg", "L", "Grande"],
  ].forEach(([key, label, title]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "hu-size-btn" + (profileCardSize === key ? " active" : "");
    btn.dataset.size = key;
    btn.title = title;
    btn.textContent = label;
    btn.addEventListener("click", () => applyProfileSize(key));
    seg.appendChild(btn);
  });
  return seg;
}

function renderUnifiedHome() {
  const wrap = $("home-unified");
  if (!wrap || !state.boot) return;
  const b = state.boot;
  const src = getEffectiveSource();
  const busy = launchClickPending || isLaunchBusy();

  wrap.classList.add("hu-wrap");
  wrap.classList.remove("size-sm", "size-md", "size-lg");
  wrap.classList.add(`size-${profileCardSize}`);

  wrap.innerHTML = `
    <div class="section-hdr">
      <h1 class="page-title">${src === "minecraft" ? "Perfiles de .minecraft" : "Instancias KodaLauncher"}</h1>
      <div id="hu-actions" class="hdr-actions"></div>
    </div>
    <div id="hu-list" class="inst-list"></div>
  `;

  const actions = $("hu-actions");
  const list = $("hu-list");
  actions.appendChild(createSizeToggleEl());

  if (src === "minecraft") {
    const mcCreateBtn = document.createElement("button");
    mcCreateBtn.type = "button";
    mcCreateBtn.className = "btn-primary-sm";
    mcCreateBtn.textContent = "+ Crear perfil";
    mcCreateBtn.addEventListener("click", () => openMcProfileModal("create"));
    actions.appendChild(mcCreateBtn);

    const rescanBtn = document.createElement("button");
    rescanBtn.type = "button";
    rescanBtn.className = "btn-ghost-sm";
    rescanBtn.textContent = "Re-escanear";
    rescanBtn.addEventListener("click", async () => {
      const res = await state.api.rescan_minecraft();
      if (res && res.ok) {
        state.boot = res.state;
        renderAll();
      }
    });
    actions.appendChild(rescanBtn);

    const activeProf = getSelectedMcProfile();
    const profs = (b.mc && b.mc.profiles) || [];
    if (!profs.length) {
      renderMinecraftEmptyCard(list);
      renderLaunchStrip(b.launch, "", false);
      return;
    }

    const moddedCount = profs.filter((x) => x.status === "ready_modded").length;
    if (moddedCount >= 2) {
      const warn = document.createElement("div");
      warn.className = "hu-mc-warn";
      warn.textContent = "Si usas varios perfiles con mods en la misma carpeta .minecraft pueden ocurrir conflictos al cambiar de versi\u00f3n.";
      list.appendChild(warn);
    }

    profs.forEach((p) => {
      const isAct = activeProf && activeProf.raw_id === p.raw_id;
      const isBad = p.status === "missing_version" || p.status === "missing_parent";
      const isMod = p.status === "ready_modded";
      const ram = getProfileRamInfo("minecraft", p.raw_id);
      const ramTag = ram.custom ? ` \u00b7 RAM ${ram.mb} MB` : "";

      const meta = isMod
        ? `Fabric \u00b7 Base ${p.inherits_from}${ramTag}`
        : p.status === "ready_vanilla"
          ? `Vanilla \u00b7 ${p.version_id}${ramTag}`
          : p.status === "downloadable"
            ? `Vanilla \u00b7 ${p.version_id} (se descargar\u00e1 al jugar)${ramTag}`
            : p.status === "dynamic"
              ? `Versi\u00f3n din\u00e1mica oficial${ramTag}`
            : p.notes;

      const card = document.createElement("div");
      card.className = "inst-card is-clickable" + (isAct ? " active" : "");
      card.title = "Abrir perfil";
      card.innerHTML = `
        <div class="inst-icon">${cubeSvg(36, isMod ? "modded" : "vanilla")}</div>
        <div class="inst-info">
          <div class="inst-name">${escapeHtml(p.name)}</div>
          <div class="inst-meta${isBad ? " err" : ""}">${escapeHtml(meta)}</div>
        </div>
        <div class="inst-actions"></div>
      `;
      card.addEventListener("click", () => openInstanceView("minecraft", p.raw_id));

      const actWrap = card.querySelector(".inst-actions");
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn-play-sm";
      playBtn.dataset.bad = isBad ? "1" : "0";
      playBtn.disabled = busy || isBad;
      playBtn.innerHTML = `${playIconSvg()}<span>Jugar</span>`;
      playBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        launchProfileDirect("minecraft", p.raw_id);
      });
      actWrap.appendChild(playBtn);

      const editMcBtn = document.createElement("button");
      editMcBtn.type = "button";
      editMcBtn.className = "btn-ghost-xs";
      editMcBtn.textContent = "Editar";
      editMcBtn.title = "Editar nombre, versi\u00f3n y RAM del perfil en .minecraft";
      editMcBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openMcProfileModal("edit", p);
      });
      actWrap.appendChild(editMcBtn);

      const delMcBtn = document.createElement("button");
      delMcBtn.type = "button";
      delMcBtn.className = "btn-danger-xs";
      delMcBtn.textContent = "Eliminar";
      delMcBtn.title = "Eliminar este perfil de launcher_profiles.json";
      delMcBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openMcDeleteModal(p);
      });
      actWrap.appendChild(delMcBtn);

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn-ghost-xs";
      openBtn.textContent = "Carpeta";
      openBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        state.api.open_folder("mc_profile", p.raw_id);
      });
      actWrap.appendChild(openBtn);

      const favBtnMc = document.createElement("button");
      const isFavMc = _qpGetFavId("minecraft") === p.raw_id;
      favBtnMc.type = "button";
      favBtnMc.className = "btn-fav-star" + (isFavMc ? " is-fav" : "");
      favBtnMc.title = isFavMc
        ? "Quitar favorito de Jugar rápido"
        : "Fijar como favorito en Jugar rápido";
      favBtnMc.innerHTML = _qpStarSvg(14, isFavMc);
      favBtnMc.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleFavoriteProfile("minecraft", p.raw_id);
      });
      actWrap.appendChild(favBtnMc);

      list.appendChild(card);
    });
  } else {
    const createBtn = document.createElement("button");
    createBtn.type = "button";
    createBtn.className = "btn-primary-sm";
    createBtn.textContent = "+ Crear perfil";
    createBtn.addEventListener("click", () => openProfileModal("create"));
    actions.appendChild(createBtn);

    const profs = b.koda_profiles || [];
    const selId = b.selected_koda_profile ? b.selected_koda_profile.id : null;
    if (!profs.length) {
      list.innerHTML = `
        <div class="glass-card empty-note" style="display:flex;flex-direction:column;align-items:center;gap:12px;padding:30px">
          <div>A&uacute;n no tienes instancias propias en KodaLauncher.</div>
          <button id="hu-empty-create" class="btn-primary-sm" type="button">+ Crear primera instancia</button>
        </div>`;
      $("hu-empty-create").addEventListener("click", () => openProfileModal("create"));
      renderLaunchStrip(b.launch, "", false);
      return;
    }

    profs.forEach((p) => {
      const isAct = p.id === selId;
      const ldr = getKodaLoaderInfo(p.id);
      const isFabric = ldr.loader === "fabric";
      const ram = getProfileRamInfo("koda", p.id);
      const ramTag = ram.custom ? ` \u00b7 RAM ${ram.mb} MB` : "";
      const metaBase = isFabric
        ? `Fabric ${ldr.loader_version || "Loader"} \u00b7 ${p.version || ""}`
        : `Vanilla \u00b7 ${p.version || "Instancia aislada"}`;

      const card = document.createElement("div");
      card.className = "inst-card is-clickable" + (isAct ? " active" : "");
      card.title = "Abrir instancia";
      card.innerHTML = `
        <div class="inst-icon">${cubeSvg(36, isFabric ? "modded" : "vanilla")}</div>
        <div class="inst-info">
          <div class="inst-name">${escapeHtml(p.name)}</div>
          <div class="inst-meta">${escapeHtml(metaBase + ramTag)}</div>
        </div>
        <div class="inst-actions"></div>
      `;
      card.addEventListener("click", () => openInstanceView("koda", p.id));

      const actWrap = card.querySelector(".inst-actions");
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn-play-sm";
      playBtn.dataset.bad = "0";
      playBtn.disabled = busy;
      playBtn.innerHTML = `${playIconSvg()}<span>Jugar</span>`;
      playBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        launchProfileDirect("koda", p.id);
      });
      actWrap.appendChild(playBtn);

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn-ghost-xs";
      editBtn.textContent = "Editar";
      editBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openProfileModal("edit_koda", p);
      });
      actWrap.appendChild(editBtn);

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn-ghost-xs";
      openBtn.textContent = "Carpeta";
      openBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        state.api.open_folder("koda_profile", p.id);
      });
      actWrap.appendChild(openBtn);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-xs";
      delBtn.textContent = "Eliminar";
      delBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openProfileModal("delete", p);
      });
      actWrap.appendChild(delBtn);

      const favBtnKoda = document.createElement("button");
      const isFavKoda = _qpGetFavId("koda") === p.id;
      favBtnKoda.type = "button";
      favBtnKoda.className = "btn-fav-star" + (isFavKoda ? " is-fav" : "");
      favBtnKoda.title = isFavKoda
        ? "Quitar favorito de Jugar rápido"
        : "Fijar como favorito en Jugar rápido";
      favBtnKoda.innerHTML = _qpStarSvg(14, isFavKoda);
      favBtnKoda.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleFavoriteProfile("koda", p.id);
      });
      actWrap.appendChild(favBtnKoda);

      list.appendChild(card);
    });
  }

  renderLaunchStrip(b.launch, "", false);
  syncPlayButtons(busy);
  syncSkinShowcase();
}

function renderHome() {
  renderUnifiedHome();
}

function _origRenderLaunchState(launch) {
  if (!launch) return;
  const playBtn = $("play-btn");
  const playLabel = $("play-label");
  const playIcon = $("play-icon");
  const statusEl = $("hero-status");
  const dot = $("log-dot");

  if (launch.running) {
    playBtn.disabled = false;
    playBtn.classList.add("running");
    playLabel.textContent = "Detener juego";
    playIcon.innerHTML = `<rect x="6" y="6" width="12" height="12" rx="2"/>`;
    dot.classList.remove("hidden", "err");
  } else if (launch.busy) {
    playBtn.disabled = true;
    playBtn.classList.remove("running");
    playLabel.textContent = "Preparando...";
    playIcon.innerHTML = `<path d="M7 5.5v13l11-6.5L7 5.5z"/>`;
    dot.classList.remove("hidden", "err");
  } else {
    playBtn.disabled = false;
    playBtn.classList.remove("running");
    playLabel.textContent = "Jugar";
    playIcon.innerHTML = `<path d="M7 5.5v13l11-6.5L7 5.5z"/>`;
    if (launch.status_error) {
      dot.classList.remove("hidden");
      dot.classList.add("err");
    } else {
      dot.classList.add("hidden");
      dot.classList.remove("err");
    }
  }

  const showStatus = launch.busy || launch.running || launch.status_error;
  statusEl.classList.toggle("hidden", !showStatus);
  statusEl.classList.toggle("err", Boolean(launch.status_error));
  statusEl.textContent = showStatus ? (launch.status || "") : "";
}

function renderInstallations() {
  if (state.activeView === "instance") {
    renderInstanceView();
  }
}

function renderModsView() {
  if (state.activeView === "instance") {
    renderInstanceView();
  }
}

function openInstanceView(source, profileId) {
  instanceState.source = source;
  instanceState.profileId = profileId;
  instanceState.tab = "content";
  instanceState.category = "mods";
  instanceState.summary = null;
  instanceState.error = "";
  instanceState.locked = false;
  setView("instance");
  loadInstanceContentSummary();
}

async function loadInstanceContentSummary() {
  if (!instanceState.source || !instanceState.profileId) return;
  const reqId = ++instanceState.reqId;
  instanceState.loading = true;
  instanceState.error = "";
  renderInstanceView();

  try {
    const res = await state.api.inspect_instance_content(instanceState.source, instanceState.profileId);
    if (reqId !== instanceState.reqId) return;
    instanceState.loading = false;
    if (!res || !res.ok) {
      instanceState.error = (res && res.error) || "No se pudo leer el contenido.";
      renderInstanceView();
      return;
    }
    instanceState.locked = Boolean(res.locked);
    instanceState.summary = res.summary || null;
  } catch (_err) {
    if (reqId !== instanceState.reqId) return;
    instanceState.loading = false;
    instanceState.error = "Error leyendo la carpeta de la instancia.";
  }
  renderInstanceView();
}

function findInstanceProfile(source, profileId) {
  const b = state.boot || {};
  if (source === "minecraft") {
    return ((b.mc && b.mc.profiles) || []).find((p) => p.raw_id === profileId) || null;
  }
  return (b.koda_profiles || []).find((p) => p.id === profileId) || null;
}

function _ivCategoryMeta(cat) {
  switch (cat) {
    case "resourcepacks":
      return { label: "Resource Packs", title: "RESOURCE PACKS", folder: "resourcepacks", modrinth: "resourcepack" };
    case "shaders":
      return { label: "Shaders", title: "SHADERS", folder: "shaderpacks", modrinth: "shader" };
    case "datapacks":
      return { label: "Datapacks", title: "DATAPACKS", folder: "saves", modrinth: "datapack" };
    default:
      return { label: "Mods", title: "MODS", folder: "mods", modrinth: "mod" };
  }
}

function renderSidebarInstanceCascade(show, title, sum) {
  const el = $("sidebar-instance-nav");
  if (!el) return;
  if (!show) {
    el.classList.add("hidden");
    el.innerHTML = "";
    return;
  }
  const dpTotal = sum && Array.isArray(sum.worlds)
    ? sum.worlds.reduce((acc, w) => acc + (w.datapacks || 0), 0)
    : 0;
  const items = [
    { id: "mods", label: "Mods", count: sum && sum.mods ? sum.mods.count : "–" },
    { id: "resourcepacks", label: "Resource Packs", count: sum && sum.resourcepacks ? sum.resourcepacks.count : "–" },
    { id: "shaders", label: "Shaders", count: sum && sum.shaderpacks ? sum.shaderpacks.count : "–" },
    { id: "datapacks", label: "Datapacks", count: sum ? dpTotal : "–" },
  ];
  el.classList.remove("hidden");
  el.innerHTML = `
    <div class="sc-header" title="${escapeHtml(title || "")}">${escapeHtml(title || "Instancia")}</div>
    ${items
      .map(
        (it) => `
      <button type="button" class="sc-btn${instanceState.category === it.id ? " active" : ""}" data-cat="${it.id}">
        <span>${it.label}</span>
        <span class="sc-count">${it.count}</span>
      </button>`
      )
      .join("")}
  `;
  el.querySelectorAll(".sc-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = btn.dataset.cat || "mods";
      if (instanceState.category === next) return;
      instanceState.category = next;
      if (typeof recordNavSnapshot === "function") recordNavSnapshot();
      renderInstanceView();
    });
  });
}

function renderInstanceView() {
  const root = $("instance-view-root");
  if (!root || !state.boot) {
    renderSidebarInstanceCascade(false);
    return;
  }
  const curSrc = getEffectiveSource();
  if (!instanceState.profileId || instanceState.source !== curSrc) {
    renderSidebarInstanceCascade(false);
    setView("home");
    return;
  }

  const prof = findInstanceProfile(instanceState.source, instanceState.profileId);
  if (!prof) {
    setView("home");
    return;
  }

  const isMc = instanceState.source === "minecraft";
  const allowMc = Boolean(state.boot.settings && state.boot.settings.allow_modrinth_appdata);
  const locked = isMc && !allowMc;
  const busy = launchClickPending || isLaunchBusy();

  let title = prof.name;
  let versionStr = "";
  let loaderLabel = "Vanilla";
  let isModded = false;
  let isBad = false;
  let ramInfo = getProfileRamInfo(instanceState.source, instanceState.profileId);

  if (isMc) {
    isModded = prof.status === "ready_modded";
    isBad = prof.status === "missing_version" || prof.status === "missing_parent";
    versionStr = prof.inherits_from || prof.version_id || "Din\u00e1mica";
    loaderLabel = isModded ? "Fabric (.minecraft)" : "Vanilla (.minecraft)";
  } else {
    const ldr = getKodaLoaderInfo(prof.id);
    isModded = ldr.loader === "fabric";
    versionStr = prof.version || state.boot.active_koda_version || "";
    loaderLabel = isModded ? `Fabric ${ldr.loader_version || "Loader"}` : "Vanilla";
  }

  const sum = instanceState.summary;
  let tabBodyHtml = "";

  if (locked) {
    tabBodyHtml = `
      <div class="glass-card mods-lock-card">
        <div class="mods-lock-icon">
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="4" y="11" width="16" height="10" rx="2"/>
            <path d="M8 11V7a4 4 0 0 1 8 0v4"/>
          </svg>
        </div>
        <h2 class="card-title">Modrinth bloqueado en .minecraft</h2>
        <p class="mods-lock-msg">Por razones de seguridad no es posible gestionar contenido de Modrinth en .minecraft de AppData. Activa la opci&oacute;n en Configuraci&oacute;n o usa una instancia aislada de KodaLauncher.</p>
        <div class="mods-lock-actions">
          <button id="iv-go-koda" class="btn-primary-sm" type="button">Cambiar a KodaLauncher</button>
          <button id="iv-go-settings" class="btn-ghost-sm" type="button">Ir a Configuraci&oacute;n</button>
        </div>
      </div>
    `;
  } else if (instanceState.tab === "explore") {
    const meta = _ivCategoryMeta(instanceState.category);
    tabBodyHtml = `
      <div class="glass-card iv-table-card">
        <div class="iv-table-head-row">
          <div>
            <h2 class="iv-table-title">${meta.title}</h2>
            <p class="card-desc" style="margin:4px 0 0">Explorar Modrinth &middot; MC ${escapeHtml(versionStr)} &middot; ${escapeHtml(loaderLabel)}</p>
          </div>
          <span class="mono-pill">project_type: ${meta.modrinth}</span>
        </div>
        <div class="iv-table-wrap">
          <div class="iv-tbl-header">
            <span>Nombre</span>
            <span>Versi&oacute;n</span>
            <span style="text-align:right">Categor&iacute;a</span>
          </div>
          <div class="iv-tbl-empty">
            Listo para conectar la b&uacute;squeda e instalaci&oacute;n de <strong>${meta.label}</strong> desde Modrinth para esta instancia${instanceState.category === "datapacks" ? " (con selector de mundo)" : ""}.
          </div>
        </div>
      </div>
    `;
  } else {
    const meta = _ivCategoryMeta(instanceState.category);
    if (instanceState.loading) {
      tabBodyHtml = `<div class="glass-card empty-note">Leyendo contenido de la instancia...</div>`;
    } else if (instanceState.error) {
      tabBodyHtml = `<div class="glass-card empty-note">${escapeHtml(instanceState.error)}</div>`;
    } else if (sum) {
      let rows = [];
      let col2 = "Versi&oacute;n / Estado";
      let col3 = "Categor&iacute;a";
      if (instanceState.category === "mods") {
        rows = (sum.mods.items || []).map((it) => ({
          name: it.name,
          ver: it.enabled ? "Activo" : "Desactivado",
          cat: "Mod",
          disabled: !it.enabled,
        }));
      } else if (instanceState.category === "resourcepacks") {
        rows = (sum.resourcepacks.items || []).map((it) => ({
          name: it.name,
          ver: it.enabled ? "Activo" : "Desactivado",
          cat: "Resource Pack",
          disabled: !it.enabled,
        }));
      } else if (instanceState.category === "shaders") {
        rows = (sum.shaderpacks.items || []).map((it) => ({
          name: it.name,
          ver: sum.has_iris ? "Iris listo" : "Sin Iris",
          cat: "Shader",
          disabled: !it.enabled,
        }));
      } else if (instanceState.category === "datapacks") {
        col2 = "Mundo";
        (sum.worlds || []).forEach((w) => {
          if ((w.datapacks || 0) > 0) {
            rows.push({
              name: `${w.datapacks} datapack(s)`,
              ver: w.name || w.folder || "Mundo",
              cat: "Datapack",
              disabled: false,
            });
          }
        });
      }

      const bodyRows = rows.length
        ? rows
            .map(
              (r) => `
          <div class="iv-tbl-row${r.disabled ? " is-disabled" : ""}">
            <span class="iv-tbl-name" title="${escapeHtml(r.name)}">${escapeHtml(r.name)}</span>
            <span class="iv-tbl-ver">${escapeHtml(r.ver)}</span>
            <span class="iv-tbl-cat"><span class="mono-pill">${escapeHtml(r.cat)}</span></span>
          </div>`
            )
            .join("")
        : `<div class="iv-tbl-empty">Esta instancia a&uacute;n no tiene archivos en <strong>${meta.folder}/</strong>.</div>`;

      tabBodyHtml = `
        <div class="glass-card iv-table-card">
          <div class="iv-table-head-row">
            <h2 class="iv-table-title">${meta.title}</h2>
            <div style="display:flex;gap:8px;align-items:center">
              <button id="iv-rescan-content" type="button" class="btn-ghost-xs">Refrescar</button>
              <button type="button" class="btn-ghost-xs iv-open-sub" data-sub="${meta.folder}">Abrir carpeta</button>
            </div>
          </div>
          <div class="iv-table-wrap">
            <div class="iv-tbl-header">
              <span>Nombre</span>
              <span>${col2}</span>
              <span style="text-align:right">${col3}</span>
            </div>
            ${bodyRows}
          </div>
        </div>
      `;
    }
  }

  renderSidebarInstanceCascade(true, title, sum);

  root.innerHTML = `
    <div class="iv-back-row">
      <button id="iv-back-btn" class="btn-ghost-xs" type="button">&larr; Volver a Inicio</button>
    </div>
    <div class="glass-card iv-hero">
      <div class="iv-hero-left">
        <div class="iv-icon-box">${cubeSvg(36, isModded ? "modded" : "vanilla")}</div>
        <div>
          <h1 class="iv-title">${escapeHtml(title)}</h1>
          <div class="mods-meta-pills">
            <span class="mono-pill">MC ${escapeHtml(versionStr)}</span>
            <span class="mono-pill">${escapeHtml(loaderLabel)}</span>
            <span class="mono-pill">${ramInfo.custom ? `RAM ${ramInfo.mb} MB (perfil)` : `RAM ${ramInfo.mb} MB (global)`}</span>
          </div>
        </div>
      </div>
      <div class="iv-actions">
        <button id="iv-play-btn" class="btn-play-sm" type="button" data-bad="${isBad ? "1" : "0"}" ${busy || isBad ? "disabled" : ""}>${playIconSvg()}<span>Jugar</span></button>
        <button id="iv-edit-btn" class="btn-ghost-sm" type="button">${isMc ? "RAM" : "Editar"}</button>
        <button id="iv-folder-btn" class="btn-ghost-sm" type="button">Carpeta</button>
        ${!isMc ? '<button id="iv-del-btn" class="btn-danger-xs" type="button">Eliminar</button>' : ""}
      </div>
    </div>
    <div class="iv-tabs">
      <button id="iv-tab-content" class="iv-tab${instanceState.tab === "content" ? " active" : ""}" type="button">Contenido</button>
      <button id="iv-tab-explore" class="iv-tab${instanceState.tab === "explore" ? " active" : ""}" type="button">Explorar Modrinth</button>
    </div>
    <div>${tabBodyHtml}</div>
  `;

  $("iv-back-btn").addEventListener("click", () => { renderSidebarInstanceCascade(false); setView("home"); });
  $("iv-play-btn").addEventListener("click", () => launchProfileDirect(instanceState.source, instanceState.profileId));
  $("iv-edit-btn").addEventListener("click", () => openProfileModal(isMc ? "ram_mc" : "edit_koda", prof));
  $("iv-folder-btn").addEventListener("click", () =>
    state.api.open_folder(isMc ? "mc_profile" : "koda_profile", instanceState.profileId)
  );
  const delBtn = $("iv-del-btn");
  if (delBtn) delBtn.addEventListener("click", () => openProfileModal("delete", prof));

  $("iv-tab-content").addEventListener("click", () => {
    if (instanceState.tab === "content") return;
    instanceState.tab = "content";
    if (typeof recordNavSnapshot === "function") recordNavSnapshot();
    renderInstanceView();
  });
  $("iv-tab-explore").addEventListener("click", () => {
    if (instanceState.tab === "explore") return;
    instanceState.tab = "explore";
    if (typeof recordNavSnapshot === "function") recordNavSnapshot();
    renderInstanceView();
  });

  const goKoda = $("iv-go-koda");
  if (goKoda) {
    goKoda.addEventListener("click", async () => {
      const res = await state.api.set_profile_source("koda");
      if (res && res.ok) {
        state.boot = res.state;
        setView("home");
        renderAll();
      }
    });
  }
  const goSet = $("iv-go-settings");
  if (goSet) {
    goSet.addEventListener("click", () => {
      setSettingsTab("launcher", false);
      setView("settings");
    });
  }
  const rescanBtn = $("iv-rescan-content");
  if (rescanBtn) rescanBtn.addEventListener("click", loadInstanceContentSummary);

  root.querySelectorAll(".iv-open-sub").forEach((b) => {
    b.addEventListener("click", () => {
      state.api.open_instance_subfolder(instanceState.source, instanceState.profileId, b.dataset.sub || "");
    });
  });

  renderLaunchStrip(state.boot.launch, "", false);
}

/* Explorador de Modpacks (Modrinth API v2) */
const MP_CAT_LABELS = {
  adventure: "Aventura",
  challenging: "Desafiante",
  combat: "Combate",
  "kitchen-sink": "Kitchen Sink",
  lightweight: "Ligero",
  magic: "Magia",
  multiplayer: "Multijugador",
  optimization: "Optimizaci\u00f3n",
  quests: "Misiones",
  technology: "Tecnolog\u00eda",
};

const mpState = {
  initialized: false,
  filtersLoaded: false,
  categories: [],
  loaders: ["fabric", "neoforge", "forge", "quilt"],
  gameVersions: [],
  query: "",
  version: "",
  loader: "",
  category: "",
  sort: "downloads",
  limit: 20,
  offset: 0,
  loading: false,
  error: "",
  hits: [],
  totalHits: 0,
  reqId: 0,
  modalUrl: "",
};

function formatCompactNum(n) {
  const num = Number(n) || 0;
  if (num >= 1000000) return `${(num / 1000000).toFixed(1)}M`;
  if (num >= 1000) return `${(num / 1000).toFixed(1)}k`;
  return String(num);
}

function catLabel(slug) {
  const s = String(slug || "").toLowerCase();
  if (MP_CAT_LABELS[s]) return MP_CAT_LABELS[s];
  return s.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function loaderLabel(slug) {
  const s = String(slug || "").toLowerCase();
  if (s === "neoforge") return "NeoForge";
  if (s === "fabric") return "Fabric";
  if (s === "forge") return "Forge";
  if (s === "quilt") return "Quilt";
  return catLabel(s);
}

function safeIconUrl(url) {
  const s = String(url || "");
  return s.startsWith("https://") ? s : "";
}

function renderModpackFilters() {
  const vOpts = [{ value: "", label: "Todas" }].concat(
    (mpState.gameVersions || []).map((v) => ({ value: v, label: v }))
  );
  renderCustomSelect($("mp-version-wrap"), {
    options: vOpts,
    value: mpState.version,
    onChange: (val) => {
      mpState.version = val;
      mpState.offset = 0;
      renderModpackFilters();
      runModpackSearch();
    },
  });

  const lOpts = [{ value: "", label: "Todos" }].concat(
    (mpState.loaders || []).map((l) => ({ value: l, label: loaderLabel(l) }))
  );
  renderCustomSelect($("mp-loader-wrap"), {
    options: lOpts,
    value: mpState.loader,
    onChange: (val) => {
      mpState.loader = val;
      mpState.offset = 0;
      renderModpackFilters();
      runModpackSearch();
    },
  });

  const sOpts = [
    { value: "downloads", label: "M\u00e1s descargados" },
    { value: "relevance", label: "Relevancia" },
    { value: "follows", label: "M\u00e1s seguidos" },
    { value: "updated", label: "Actualizados" },
    { value: "newest", label: "M\u00e1s recientes" },
  ];
  renderCustomSelect($("mp-sort-wrap"), {
    options: sOpts,
    value: mpState.sort,
    onChange: (val) => {
      mpState.sort = val;
      mpState.offset = 0;
      renderModpackFilters();
      runModpackSearch();
    },
  });

  const catBar = $("mp-categories");
  if (!catBar) return;
  const allCats = [""].concat(mpState.categories || []);
  catBar.innerHTML = "";
  allCats.forEach((c) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "mp-cat-chip" + (mpState.category === c ? " active" : "");
    chip.textContent = c === "" ? "Todas" : catLabel(c);
    chip.addEventListener("click", () => {
      mpState.category = c;
      mpState.offset = 0;
      renderModpackFilters();
      runModpackSearch();
    });
    catBar.appendChild(chip);
  });
}

async function ensureModpacksInitialized() {
  if (!mpState.initialized) {
    mpState.initialized = true;
    renderModpackFilters();
    loadModpackFilters();
    runModpackSearch();
  }
}

async function loadModpackFilters() {
  if (mpState.filtersLoaded) return;
  const res = await state.api.get_modpack_filters();
  if (res && res.ok) {
    mpState.filtersLoaded = true;
    if (Array.isArray(res.categories)) mpState.categories = res.categories;
    if (Array.isArray(res.loaders) && res.loaders.length) mpState.loaders = res.loaders;
    if (Array.isArray(res.game_versions)) mpState.gameVersions = res.game_versions;
    renderModpackFilters();
  }
}

async function runModpackSearch() {
  const reqId = ++mpState.reqId;
  mpState.loading = true;
  mpState.error = "";
  renderModpackResults();

  try {
    const res = await state.api.search_modpacks(
      mpState.query,
      mpState.version,
      mpState.loader,
      mpState.category,
      mpState.sort,
      mpState.limit,
      mpState.offset
    );
    if (reqId !== mpState.reqId) return;
    mpState.loading = false;
    if (!res || !res.ok) {
      mpState.error = (res && res.error) || "No se pudo consultar Modrinth.";
      mpState.hits = [];
      mpState.totalHits = 0;
    } else {
      mpState.hits = res.hits || [];
      mpState.totalHits = res.total_hits || 0;
    }
  } catch (_err) {
    if (reqId !== mpState.reqId) return;
    mpState.loading = false;
    mpState.error = "Error conectando con Modrinth.";
    mpState.hits = [];
    mpState.totalHits = 0;
  }
  renderModpackResults();
}

function renderModpackResults() {
  const meta = $("mp-meta-line");
  const grid = $("mp-results");
  const pag = $("mp-pagination");
  if (!grid || !meta || !pag) return;

  if (mpState.loading) {
    meta.textContent = "Buscando en Modrinth...";
    grid.innerHTML = "";
    pag.innerHTML = "";
    return;
  }

  if (mpState.error) {
    meta.textContent = "";
    grid.innerHTML = `<div class="glass-card empty-note">${escapeHtml(mpState.error)}</div>`;
    pag.innerHTML = "";
    return;
  }

  if (!mpState.hits.length) {
    meta.textContent = "0 resultados";
    grid.innerHTML = `<div class="glass-card empty-note">No se encontraron modpacks con esos filtros.</div>`;
    pag.innerHTML = "";
    return;
  }

  const page = Math.floor(mpState.offset / mpState.limit) + 1;
  const totalPages = Math.max(1, Math.ceil(mpState.totalHits / mpState.limit));
  meta.textContent = `${mpState.totalHits.toLocaleString()} modpacks encontrados \u00b7 P\u00e1gina ${page} de ${totalPages}`;

  grid.innerHTML = "";
  mpState.hits.forEach((h) => {
    const icon = safeIconUrl(h.icon_url);
    const loaderPills = (h.loaders || [])
      .map((l) => `<span class="mp-pill loader">${escapeHtml(loaderLabel(l))}</span>`)
      .join("");
    const catPills = (h.categories || [])
      .slice(0, 3)
      .map((c) => `<span class="mp-pill">${escapeHtml(catLabel(c))}</span>`)
      .join("");

    const card = document.createElement("div");
    card.className = "mp-card";
    card.innerHTML = `
      <div class="mp-card-head">
        ${icon ? `<img class="mp-icon" src="${escapeHtml(icon)}" alt="" loading="lazy" />` : `<div class="mp-icon-fallback">${cubeSvg(24, "modded")}</div>`}
        <div style="min-width:0;flex:1">
          <div class="mp-card-title">${escapeHtml(h.title)}</div>
          <div class="mp-card-author">por ${escapeHtml(h.author || "Desconocido")}</div>
        </div>
      </div>
      <div class="mp-card-desc">${escapeHtml(h.description || "")}</div>
      <div class="mp-pill-row">${loaderPills}${catPills}</div>
      <div class="mp-card-foot">
        <span>${formatCompactNum(h.downloads)} descargas \u00b7 ${formatCompactNum(h.follows)} seguidores</span>
        <span>${h.latest_mc_version ? `MC ${escapeHtml(h.latest_mc_version)}` : ""}</span>
      </div>
    `;
    card.addEventListener("click", () => openModpackDetail(h));
    grid.appendChild(card);
  });

  pag.innerHTML = `
    <button id="mp-prev" class="btn-ghost-sm" type="button" ${page <= 1 ? "disabled" : ""}>&larr; Anterior</button>
    <span class="mp-page-label">P\u00e1gina ${page} de ${totalPages}</span>
    <button id="mp-next" class="btn-ghost-sm" type="button" ${page >= totalPages ? "disabled" : ""}>Siguiente &rarr;</button>
  `;
  const prevBtn = $("mp-prev");
  const nextBtn = $("mp-next");
  if (prevBtn && page > 1) {
    prevBtn.addEventListener("click", () => {
      mpState.offset = Math.max(0, mpState.offset - mpState.limit);
      runModpackSearch();
    });
  }
  if (nextBtn && page < totalPages) {
    nextBtn.addEventListener("click", () => {
      mpState.offset += mpState.limit;
      runModpackSearch();
    });
  }
}

async function openModpackDetail(hit) {
  const modal = $("modal-modpack");
  const body = $("mp-modal-body");
  if (!modal || !body) return;
  mpState.modalUrl = hit.slug ? `https://modrinth.com/modpack/${hit.slug}` : "";
  body.innerHTML = `<div class="empty-note">Cargando detalle de ${escapeHtml(hit.title)}...</div>`;
  modal.classList.remove("hidden");

  const res = await state.api.get_modpack_detail(hit.project_id || hit.slug, mpState.version, mpState.loader);
  if (!res || !res.ok || !res.project) {
    body.innerHTML = `<div class="modal-error">${escapeHtml((res && res.error) || "No se pudo cargar el detalle.")}</div>`;
    return;
  }

  const p = res.project;
  mpState.modalUrl = p.web_url || mpState.modalUrl;
  const icon = safeIconUrl(p.icon_url);
  const pills = (p.loaders || [])
    .map((l) => `<span class="mp-pill loader">${escapeHtml(loaderLabel(l))}</span>`)
    .concat((p.categories || []).slice(0, 6).map((c) => `<span class="mp-pill">${escapeHtml(catLabel(c))}</span>`))
    .join("");

  const verRows = (res.versions || [])
    .map(
      (v) => `
      <div class="mp-ver-row">
        <div class="mp-ver-main">
          <div class="mp-ver-title">${escapeHtml(v.name || v.version_number)}</div>
          <div class="mp-ver-sub">${escapeHtml((v.loaders || []).map(loaderLabel).join(", "))} \u00b7 MC ${escapeHtml((v.game_versions || []).slice(-3).join(", "))} \u00b7 ${escapeHtml(v.date_published)}</div>
        </div>
        <span class="mono-pill">${formatCompactNum(v.downloads)} dl</span>
      </div>`
    )
    .join("");

  body.innerHTML = `
    <div class="mp-detail-head">
      ${icon ? `<img class="mp-detail-icon" src="${escapeHtml(icon)}" alt="" />` : `<div class="mp-icon-fallback" style="width:68px;height:68px">${cubeSvg(34, "modded")}</div>`}
      <div style="min-width:0;flex:1">
        <h2 class="card-title" style="font-size:18px;margin:0 0 4px">${escapeHtml(p.title)}</h2>
        <p class="card-desc" style="margin:0 0 8px">${escapeHtml(p.description || "")}</p>
        <div class="mp-pill-row">${pills}</div>
      </div>
    </div>
    <div class="mods-meta-pills">
      <span class="mono-pill">${formatCompactNum(p.downloads)} descargas</span>
      <span class="mono-pill">${formatCompactNum(p.followers)} seguidores</span>
      ${p.license ? `<span class="mono-pill">${escapeHtml(p.license)}</span>` : ""}
    </div>
    <div class="mp-detail-note">La instalaci&oacute;n autom&aacute;tica de paquetes <strong>.mrpack</strong> (creando una instancia aislada de KodaLauncher) se activar&aacute; en la <strong>Fase 3</strong> junto con el soporte de Forge / NeoForge.</div>
    <div class="mp-label" style="margin-top:6px">Versiones recientes${res.filtered ? " (filtradas)" : ""}</div>
    <div class="mp-ver-list">${verRows || '<div class="empty-note">Sin versiones coincidentes con el filtro actual.</div>'}</div>
  `;
}

function setSettingsTab(tab, refreshJava = false) {
  const valid = ["game", "launcher", "accounts", "system"];
  const next = valid.includes(tab) ? tab : "game";
  state.settingsTab = next;
  valid.forEach((t) => {
    const btn = $(`stab-${t}`);
    const panel = $(`spanel-${t}`);
    if (btn) btn.classList.toggle("active", t === next);
    if (panel) panel.classList.toggle("active", t === next);
  });
  if (refreshJava && next === "system" && $("java-details").open) {
    loadJavas();
  }
}

function applySkinHeadControls(show, size) {
  const safeSize = Math.max(50, Math.min(110, parseInt(size, 10) || 74));
  $("skin-head-toggle").checked = Boolean(show);
  $("skin-size-slider").value = String(safeSize);
  $("skin-size-value").textContent = `${safeSize} px`;
  $("skin-size-slider").disabled = !show;
  $("skin-head-size-row").classList.toggle("is-disabled", !show);
  $("skin-size-reset").disabled = !show || safeSize === 74;
  $("skin-showcase").style.setProperty("--head-size", `${safeSize}px`);
}

function renderSettings() {
  const b = state.boot;
  const s = b.settings;
  const maxGb = b.max_ram_gb || 16;
  const slider = $("ram-slider");
  slider.max = String(maxGb);
  const curGb = Math.max(1, Math.min(maxGb, Math.round((s.max_memory_mb || 4096) / 1024)));
  slider.value = String(curGb);
  $("ram-value").textContent = `${curGb * 1024} MB`;
  $("ram-max-label").textContent = `${maxGb} GB`;

  renderCustomSelect($("res-select-wrap"), {
    options: RES_OPTIONS,
    value: s.resolution || "1280x720",
    onChange: async (val) => {
      const res = await state.api.update_settings({ resolution: val });
      if (res && res.ok) {
        state.boot = res.state;
        renderSettings();
      }
    },
  });

  $("snap-check").checked = Boolean(s.show_snapshots);

  const accWrap = $("settings-accounts");
  accWrap.innerHTML = "";
  const accounts = b.accounts || [];
  const active = b.active_account;
  if (!accounts.length) {
    accWrap.innerHTML = `<div class="empty-note" style="padding:14px">No hay cuentas Microsoft conectadas todav\u00eda.</div>`;
  } else {
    accounts.forEach((acc) => {
      const isAct = active && active.uuid === acc.uuid;
      const col = acc.color || "#7c5cff";
      const txtCol = pickContrastText(hexToRgb(col));
      const row = document.createElement("div");
      row.className = "acct-row";
      row.innerHTML = `
        <div class="acct-row-left">
          <span class="acct-avatar" data-acct-avatar="${escapeHtml(acc.uuid)}" style="width:34px;height:34px;font-size:13px;background:${escapeHtml(col)};color:${txtCol}">
            ${escapeHtml(acc.username.charAt(0).toUpperCase())}
            ${isAct ? '<span class="acct-dot"></span>' : ""}
          </span>
          <div>
            <div class="acct-row-name">${escapeHtml(acc.username)}</div>
            <div class="acct-row-uuid">${escapeHtml(acc.uuid)}</div>
            <div class="acct-color-bar"></div>
          </div>
        </div>
        <div class="hdr-actions"></div>
      `;

      const bar = row.querySelector(".acct-color-bar");
      ACCOUNT_PRESETS.forEach((hex) => {
        const sw = document.createElement("button");
        sw.type = "button";
        sw.className = "acct-swatch" + (hex.toLowerCase() === col.toLowerCase() ? " active" : "");
        sw.style.background = hex;
        sw.dataset.hex = hex;
        sw.dataset.acctSwatchFor = acc.uuid;
        sw.title = `Color ${hex}`;
        sw.addEventListener("click", () => saveAccountColorDebounced(acc.uuid, hex, true));
        bar.appendChild(sw);
      });

      const freeInput = document.createElement("input");
      freeInput.type = "color";
      freeInput.className = "acct-color-free";
      freeInput.value = col;
      freeInput.title = "Color personalizado";
      freeInput.addEventListener("input", (e) => saveAccountColorDebounced(acc.uuid, e.target.value, false));
      bar.appendChild(freeInput);

      const btns = row.querySelector(".hdr-actions");
      if (isAct) {
        const pill = document.createElement("span");
        pill.className = "pill-active";
        pill.textContent = "Activa";
        btns.appendChild(pill);
      } else {
        const useBtn = document.createElement("button");
        useBtn.type = "button";
        useBtn.className = "btn-ghost-xs";
        useBtn.textContent = "Usar";
        useBtn.addEventListener("click", async () => {
          const res = await state.api.select_account(acc.uuid);
          if (res && res.ok) {
            state.boot = res.state;
            renderAll();
          }
        });
        btns.appendChild(useBtn);
      }
      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "btn-danger-xs";
      rmBtn.textContent = "Quitar";
      rmBtn.addEventListener("click", async () => {
        const res = await state.api.remove_account(acc.uuid);
        if (res && res.ok) {
          state.boot = res.state;
          if (!state.boot.active_account) {
            skinCtrl.uuid = null;
            delete skinCtrl.cache[acc.uuid];
            const box = $("skin-showcase");
            if (box) box.classList.add("hidden");
          }
          renderAll();
        }
      });
      btns.appendChild(rmBtn);
      accWrap.appendChild(row);
    });
  }

  if (b.mc && b.mc.exists) {
    const ready = b.mc.profiles.filter((p) => p.status === "ready_modded" || p.status === "ready_vanilla").length;
    $("settings-mc-summary").textContent = `${b.mc.profiles.length} perfiles en .minecraft (${ready} listos) \u00b7 solo lectura`;
  } else {
    $("settings-mc-summary").textContent = "No se encontr\u00f3 carpeta .minecraft est\u00e1ndar.";
  }

  applySkinHeadControls(s.show_skin_head !== false, s.skin_head_size || 74);
  $("allow-mc-modrinth-check").checked = Boolean(s.allow_modrinth_appdata);
  const _oldVerChk = $("old-versions-check");
  if (_oldVerChk) _oldVerChk.checked = Boolean(s.show_old_versions);
  setSettingsTab(state.settingsTab, false);
  applyTheme(s.theme_mode, s.accent_color);
}


/* Idioma (auto -> es/en) */
const I18N = {
  en: {
    nav_home: "Home",
    nav_modpacks: "Modpacks",
    nav_worlds: "Worlds",
    nav_settings: "Settings",
    settings_title: "Settings",
    stab_game: "Game",
    stab_launcher: "Launcher",
    stab_accounts: "Accounts",
    stab_system: "System",
    appearance_title: "Appearance",
    appearance_desc: "Visual finish and interface accent color.",
    theme_label: "Visual mode",
    theme_acrylic: "Dark acrylic",
    theme_dark: "Matte dark",
    lang_label: "Language",
    sign_in: "Sign in",
    no_accounts: "No Microsoft accounts linked yet.",
    no_mc_title: "No .minecraft folder found",
  },
  es: {
    nav_home: "Inicio",
    nav_modpacks: "Modpacks",
    nav_worlds: "Mundos",
    nav_settings: "Configuración",
    settings_title: "Configuración",
    stab_game: "Juego",
    stab_launcher: "Launcher",
    stab_accounts: "Cuentas",
    stab_system: "Sistema",
    appearance_title: "Apariencia",
    appearance_desc: "Acabado visual y color de acento de la interfaz.",
    theme_label: "Modo visual",
    theme_acrylic: "Acrílico oscuro",
    theme_dark: "Oscuro mate",
    lang_label: "Idioma",
    sign_in: "Iniciar sesión",
    no_accounts: "No hay cuentas Microsoft conectadas todavía.",
    no_mc_title: "No se encontró la carpeta .minecraft",
  },
};

function getLanguagePref() {
  if (state && state.preferredLanguage) return state.preferredLanguage;
  return (state.boot && state.boot.settings && state.boot.settings.language) || "auto";
}

function resolveLanguage(pref) {
  const clean = String(pref || getLanguagePref() || "auto").toLowerCase();
  if (clean === "en" || clean === "es") return clean;
  const sysLang = (
    (state.boot && state.boot.system_language) ||
    navigator.language ||
    "en"
  ).toLowerCase();
  return sysLang.startsWith("es") ? "es" : "en";
}

function t(key, fallback = "") {
  const pref = getLanguagePref();
  const lang = resolveLanguage(pref);
  return (I18N[lang] && I18N[lang][key]) || (I18N.en && I18N.en[key]) || fallback || key;
}

function applyI18n() {
  const pref = getLanguagePref();
  const lang = resolveLanguage(pref);
  document.documentElement.setAttribute("lang", lang);

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const k = el.getAttribute("data-i18n");
    if (k) el.textContent = t(k, el.textContent);
  });

  const setText = (id, key) => {
    const el = $(id);
    if (el) el.textContent = t(key, el.textContent);
  };
  setText("nav-home", "nav_home");
  setText("nav-modpacks", "nav_modpacks");
  setText("nav-worlds", "nav_worlds");
  setText("nav-settings", "nav_settings");
  setText("stab-game", "stab_game");
  setText("stab-launcher", "stab_launcher");
  setText("stab-accounts", "stab_accounts");
  setText("stab-system", "stab_system");
  setText("theme-acrylic", "theme_acrylic");
  setText("theme-dark", "theme_dark");

  ["auto", "en", "es"].forEach((code) => {
    const btn = $(`lang-${code}`);
    if (btn) btn.classList.toggle("active", pref === code);
  });
}

function renderAll() {
  if (!state.boot) return;
  renderTopbar();
  renderHome();
  renderInstallations();
  renderModsView();
  renderSettings();
  applyI18n();
  if (typeof syncSkinShowcase === "function") syncSkinShowcase();
}

async function loadJavas() {
  $("java-list").textContent = "Buscando instalaciones de Java...";
  const res = await state.api.scan_javas();
  if (!res || !res.javas || !res.javas.length) {
    $("java-list").textContent = "No se encontraron runtimes Java v\u00e1lidos.";
    return;
  }
  $("java-list").textContent = res.javas
    .map((j) => {
      const bits = j.is_64bit ? "64-bit" : "32-bit";
      return `Java ${j.major} (${j.version_str}) [${bits}] ${j.component || "-"}\n  ${j.path}`;
    })
    .join("\n\n");
}

function startLogPolling() {
  if (state.logPollTimer) clearInterval(state.logPollTimer);
  state.logPollTimer = setInterval(async () => {
    if (!state.api) return;
    try {
      const p = await state.api.poll_launch(state.logOffset);
      _kodaCheckMcScanSeq(p);
      if (!p) return;
      renderLaunchState(p);
      if (p.total_lines < state.logOffset) {
        $("log-body").textContent = "";
        state.logOffset = 0;
      }
      if (p.new_lines && p.new_lines.length) {
        const body = $("log-body");
        const nearBottom = body.scrollHeight - body.scrollTop - body.clientHeight < 60;
        body.textContent += p.new_lines.join("\n") + "\n";
        state.logOffset = p.total_lines;
        if (nearBottom) body.scrollTop = body.scrollHeight;
      }
    } catch (_e) {}
  }, 420);
}

/* Modal perfiles KodaLauncher / RAM .minecraft */
const modalState = {
  version: "",
  loader: "vanilla",
  fabricVersion: "",
  fabricLoaders: [],
  fabricReqId: 0,
  fabricGameVersions: null,
  fabricGamesLoading: false,
  fabricGamesReqId: 0,
  fabricGamesError: "",
  catalogLoading: false,
};

function setVersionHint(text, tone = "") {
  const el = $("pm-version-hint");
  if (!el) return;
  el.textContent = text || "";
  el.classList.toggle("is-warn", tone === "warn");
  el.classList.toggle("is-err", tone === "err");
}

function updateModalConfirmAvailability() {
  const btn = $("pm-confirm-btn");
  const mode = state.modalAction ? state.modalAction.mode : "";
  if (!btn) return;
  if (mode !== "create" && mode !== "edit_koda") {
    btn.disabled = false;
    return;
  }
  if (modalState.loader !== "fabric") {
    btn.disabled = false;
    return;
  }
  if (modalState.fabricGamesLoading) {
    btn.disabled = true;
    return;
  }
  if (modalState.fabricGameVersions && !modalState.fabricGameVersions.has(modalState.version)) {
    btn.disabled = true;
    return;
  }
  btn.disabled = !modalState.fabricVersion;
}

function buildVersionOptions() {
  const b = state.boot || {};
  const installed = b.installed_koda_versions || [];
  const instSet = new Set(installed);
  const showSnaps = Boolean(b.settings && b.settings.show_snapshots);
  const checkFabric = modalState.loader === "fabric" && modalState.fabricGameVersions instanceof Set;

  const opts = [];
  const pushOpt = (id, baseLabel) => {
    const supported = !checkFabric || modalState.fabricGameVersions.has(id);
    opts.push({
      value: id,
      label: supported ? baseLabel : `${baseLabel} \u00b7 Sin Fabric`,
      disabled: !supported,
    });
  };

  installed.forEach((v) => pushOpt(v, `${v} (Instalada)`));
  (b.manifest_versions || []).forEach((m) => {
    if (!m.id || instSet.has(m.id)) return;
    if (m.type === "release" || (showSnaps && m.type === "snapshot")) {
      pushOpt(m.id, m.type === "snapshot" ? `${m.id} (snapshot)` : m.id);
    }
  });

  if (modalState.version && !opts.some((o) => o.value === modalState.version)) {
    pushOpt(modalState.version, modalState.version);
  }
  return opts;
}

function renderModalVersionPicker() {
  const opts = buildVersionOptions();
  const hasMatchEnabled = opts.some((o) => o.value === modalState.version && !o.disabled);
  if (!hasMatchEnabled) {
    const firstEnabled = opts.find((o) => !o.disabled);
    if (firstEnabled) {
      modalState.version = firstEnabled.value;
    }
  }

  renderCustomSelect($("pm-version-wrap"), {
    options: opts,
    value: modalState.version,
    placeholder: "Sin versiones cargadas",
    onChange: (val) => {
      modalState.version = val;
      if (modalState.loader === "fabric") {
        if (modalState.fabricGameVersions) {
          const compatCount = opts.filter((o) => !o.disabled).length;
          setVersionHint(`Solo versiones compatibles con Fabric (${compatCount} en esta lista).`);
        }
        renderModalVersionPicker();
        loadFabricVersionsInModal(val, "");
      } else {
        setVersionHint("");
        renderModalVersionPicker();
      }
    },
  });
  updateModalConfirmAvailability();
}

function renderModalFabricPicker() {
  const list = modalState.fabricLoaders || [];
  const opts = list.map((l) => ({
    value: l.version,
    label: l.stable ? `${l.version} (estable)` : l.version,
  }));
  if (modalState.fabricVersion && !opts.some((o) => o.value === modalState.fabricVersion)) {
    opts.unshift({ value: modalState.fabricVersion, label: `${modalState.fabricVersion} (guardada)` });
  }
  renderCustomSelect($("pm-fabric-wrap"), {
    options: opts,
    value: modalState.fabricVersion,
    placeholder: "No disponible",
    onChange: (val) => {
      modalState.fabricVersion = val;
      renderModalFabricPicker();
      updateModalConfirmAvailability();
    },
  });
  updateModalConfirmAvailability();
}

async function ensureFabricGameVersions() {
  if (modalState.fabricGameVersions instanceof Set) {
    return modalState.fabricGameVersions;
  }
  const reqId = ++modalState.fabricGamesReqId;
  modalState.fabricGamesLoading = true;
  modalState.fabricGamesError = "";
  setVersionHint("Verificando compatibilidad con Fabric...");
  updateModalConfirmAvailability();

  try {
    const res = await state.api.get_fabric_game_versions();
    if (reqId !== modalState.fabricGamesReqId) return modalState.fabricGameVersions;
    modalState.fabricGamesLoading = false;
    if (res && res.ok && Array.isArray(res.versions) && res.versions.length > 0) {
      modalState.fabricGameVersions = new Set(res.versions);
      return modalState.fabricGameVersions;
    }
    modalState.fabricGamesError = (res && res.error) || "No se pudo consultar Fabric Meta.";
    return null;
  } catch (_err) {
    if (reqId !== modalState.fabricGamesReqId) return modalState.fabricGameVersions;
    modalState.fabricGamesLoading = false;
    modalState.fabricGamesError = "Sin conexi\u00f3n con Fabric Meta.";
    return null;
  } finally {
    if (reqId === modalState.fabricGamesReqId) {
      modalState.fabricGamesLoading = false;
      updateModalConfirmAvailability();
    }
  }
}

async function loadFabricVersionsInModal(mcVer, preferredVer = "") {
  const reqId = ++modalState.fabricReqId;
  $("pm-fabric-status").textContent = "Consultando...";
  modalState.fabricLoaders = [];
  modalState.fabricVersion = preferredVer || "";
  renderModalFabricPicker();

  const res = await state.api.get_fabric_loaders(mcVer);
  if (reqId !== modalState.fabricReqId || modalState.loader !== "fabric") return;

  if (!res || !res.ok) {
    $("pm-fabric-status").textContent = (res && res.error) || "Sin conexi\u00f3n con Fabric Meta";
    modalState.fabricVersion = preferredVer || "";
    renderModalFabricPicker();
    return;
  }
  const loaders = res.loaders || [];
  modalState.fabricLoaders = loaders;
  if (!loaders.length) {
    $("pm-fabric-status").textContent = `No hay Fabric para ${mcVer}`;
    modalState.fabricVersion = "";
    renderModalFabricPicker();
    return;
  }
  $("pm-fabric-status").textContent = `${loaders.length} versiones`;
  if (preferredVer && loaders.some((l) => l.version === preferredVer)) {
    modalState.fabricVersion = preferredVer;
  } else {
    const firstStable = loaders.find((l) => l.stable);
    modalState.fabricVersion = firstStable ? firstStable.version : loaders[0].version;
  }
  renderModalFabricPicker();
}

async function loadCatalogForModal() {
  if (modalState.catalogLoading) return;
  const btn = $("pm-refresh-catalog");
  modalState.catalogLoading = true;
  btn.disabled = true;
  btn.textContent = "Cargando...";
  try {
    const res = await state.api.load_manifest_catalog();
    if (res && res.ok) {
      state.boot = res.state;
    }
  } catch (_err) {
  } finally {
    modalState.catalogLoading = false;
    btn.disabled = false;
    btn.textContent = "Cargar cat\u00e1logo";
  }

  if (modalState.loader === "fabric" && !(modalState.fabricGameVersions instanceof Set)) {
    await ensureFabricGameVersions();
  }
  renderModalVersionPicker();
  if (modalState.loader === "fabric") {
    if (modalState.fabricGameVersions instanceof Set) {
      const opts = buildVersionOptions();
      const compatCount = opts.filter((o) => !o.disabled).length;
      setVersionHint(`Solo versiones compatibles con Fabric (${compatCount} en esta lista).`);
    } else if (modalState.fabricGamesError) {
      setVersionHint(modalState.fabricGamesError, "err");
    }
  }
}

async function setModalLoader(loader, preferredFabricVer = "") {
  const prevVersion = modalState.version;
  modalState.loader = loader === "fabric" ? "fabric" : "vanilla";
  $("pm-loader-vanilla").classList.toggle("active", modalState.loader === "vanilla");
  $("pm-loader-fabric").classList.toggle("active", modalState.loader === "fabric");
  $("pm-fabric-row").classList.toggle("hidden", modalState.loader !== "fabric");

  if (modalState.loader === "vanilla") {
    setVersionHint("");
    renderModalVersionPicker();
    updateModalConfirmAvailability();
    return;
  }

  const supported = await ensureFabricGameVersions();
  if (modalState.loader !== "fabric") return;

  if (!supported) {
    setVersionHint(modalState.fabricGamesError || "No se pudo verificar compatibilidad con Fabric.", "err");
    renderModalVersionPicker();
    if (modalState.version) {
      loadFabricVersionsInModal(modalState.version, preferredFabricVer);
    }
    return;
  }

  const opts = buildVersionOptions();
  const compatCount = opts.filter((o) => !o.disabled).length;
  renderModalVersionPicker();

  if (prevVersion && modalState.version !== prevVersion) {
    setVersionHint(`${prevVersion} no tiene Fabric; se cambi\u00f3 a ${modalState.version}.`, "warn");
    loadFabricVersionsInModal(modalState.version, "");
  } else {
    setVersionHint(`Solo versiones compatibles con Fabric (${compatCount} en esta lista).`);
    if (modalState.version) {
      loadFabricVersionsInModal(modalState.version, preferredFabricVer);
    }
  }
}

function syncModalRamUI(globalMb) {
  const enabled = $("pm-ram-custom-toggle").checked;
  $("pm-ram-slider-wrap").classList.toggle("hidden", !enabled);
  const gb = parseInt($("pm-ram-slider").value, 10) || 4;
  $("pm-ram-value").textContent = `${gb * 1024} MB`;
  $("pm-ram-note").textContent = enabled
    ? `RAM dedicada para este perfil (${gb * 1024} MB)`
    : `Usa la RAM global (${globalMb} MB)`;
}

function openProfileModal(mode, profile = null) {
  state.modalAction = { mode, profile };
  $("pm-error").classList.add("hidden");
  $("pm-error").textContent = "";
  setVersionHint("");

  const b = state.boot || {};
  const maxGb = b.max_ram_gb || 16;
  const globalMb = Math.max(512, parseInt((b.settings && b.settings.max_memory_mb) || 4096, 10));
  $("pm-ram-slider").max = String(maxGb);
  $("pm-ram-max-label").textContent = `${maxGb} GB`;

  const isDelete = mode === "delete";
  const isRamMc = mode === "ram_mc";
  $("pm-body").classList.toggle("hidden", !isDelete);
  $("pm-fields").classList.toggle("hidden", isDelete);
  $("pm-name-group").classList.toggle("hidden", isRamMc);
  $("pm-version-group").classList.toggle("hidden", isRamMc);
  $("pm-loader-group").classList.toggle("hidden", isRamMc);
  $("pm-ram-group").classList.toggle("hidden", isDelete);

  if (mode === "create") {
    $("pm-title").textContent = "Crear instancia KodaLauncher";
    $("pm-confirm-btn").textContent = "Crear";
    $("pm-input").value = "";
    modalState.version = b.active_koda_version || (b.installed_koda_versions && b.installed_koda_versions[0]) || "26.4";
    modalState.fabricVersion = "";
    renderModalVersionPicker();
    setModalLoader("vanilla");
    $("pm-ram-custom-toggle").checked = false;
    $("pm-ram-slider").value = String(Math.max(1, Math.min(maxGb, Math.round(globalMb / 1024))));
    syncModalRamUI(globalMb);
    if (!b.manifest_versions || !b.manifest_versions.length) {
      loadCatalogForModal();
    }
  } else if (mode === "edit_koda") {
    $("pm-title").textContent = "Configurar instancia";
    $("pm-confirm-btn").textContent = "Guardar";
    $("pm-input").value = profile.name || "";
    modalState.version = profile.version || b.active_koda_version || "26.4";
    const ldr = getKodaLoaderInfo(profile.id);
    modalState.fabricVersion = ldr.loader_version || "";
    renderModalVersionPicker();
    setModalLoader(ldr.loader, ldr.loader_version || "");
    const ram = getProfileRamInfo("koda", profile.id);
    $("pm-ram-custom-toggle").checked = ram.custom;
    $("pm-ram-slider").value = String(Math.max(1, Math.min(maxGb, Math.round(ram.mb / 1024))));
    syncModalRamUI(globalMb);
    if (!b.manifest_versions || !b.manifest_versions.length) {
      loadCatalogForModal();
    }
  } else if (mode === "ram_mc") {
    $("pm-title").textContent = `RAM de ${profile.name}`;
    $("pm-confirm-btn").textContent = "Guardar";
    const ram = getProfileRamInfo("minecraft", profile.raw_id);
    $("pm-ram-custom-toggle").checked = ram.custom;
    $("pm-ram-slider").value = String(Math.max(1, Math.min(maxGb, Math.round(ram.mb / 1024))));
    syncModalRamUI(globalMb);
  } else if (mode === "delete") {
    $("pm-title").textContent = "Eliminar perfil";
    $("pm-body").textContent = `\u00bfEliminar "${profile.name}" de KodaLauncher? Esta acci\u00f3n no se puede deshacer.`;
    $("pm-confirm-btn").textContent = "Eliminar";
  }

  updateModalConfirmAvailability();
  $("modal-profile").classList.remove("hidden");
  if (mode === "create" || mode === "edit_koda") {
    setTimeout(() => $("pm-input").focus(), 40);
  }
}

async function confirmProfileModal() {
  const act = state.modalAction;
  if (!act) return;

  if ((act.mode === "create" || act.mode === "edit_koda") && modalState.loader === "fabric") {
    if (modalState.fabricGameVersions instanceof Set && !modalState.fabricGameVersions.has(modalState.version)) {
      $("pm-error").textContent = `Fabric no est\u00e1 disponible para Minecraft ${modalState.version}.`;
      $("pm-error").classList.remove("hidden");
      return;
    }
  }

  const customRamOn = $("pm-ram-custom-toggle").checked;
  const chosenRam = customRamOn ? (parseInt($("pm-ram-slider").value, 10) || 4) * 1024 : null;

  let res;
  if (act.mode === "create") {
    res = await state.api.create_koda_instance(
      $("pm-input").value,
      modalState.version,
      modalState.loader,
      modalState.loader === "fabric" ? modalState.fabricVersion : "",
      chosenRam
    );
  } else if (act.mode === "edit_koda") {
    res = await state.api.update_koda_instance(
      act.profile.id,
      $("pm-input").value,
      modalState.version,
      modalState.loader,
      modalState.loader === "fabric" ? modalState.fabricVersion : "",
      chosenRam
    );
  } else if (act.mode === "ram_mc") {
    res = await state.api.set_profile_ram("minecraft", act.profile.raw_id, chosenRam);
  } else if (act.mode === "delete") {
    res = await state.api.delete_koda_profile(act.profile.id);
  }

  if (res && res.ok) {
    state.boot = res.state;
    $("modal-profile").classList.add("hidden");
    const wasDeleteCurrent = act.mode === "delete" && state.activeView === "instance" && instanceState.source === "koda" && instanceState.profileId === act.profile.id;
    state.modalAction = null;
    if (wasDeleteCurrent) setView("home");
    renderAll();
  } else {
    $("pm-error").textContent = (res && res.error) || "No se pudo completar la acci\u00f3n.";
    $("pm-error").classList.remove("hidden");
  }
}

/* Modal Microsoft Login */
async function openMsLogin() {
  state.msUri = "";
  $("ms-status-text").textContent = "Solicitando c\u00f3digo de dispositivo a Microsoft...";
  $("ms-code-box").classList.add("hidden");
  $("ms-copy-btn").classList.add("hidden");
  $("ms-open-url-btn").classList.add("hidden");
  $("modal-ms-login").classList.remove("hidden");

  await state.api.start_ms_login();
  if (state.msPollTimer) clearInterval(state.msPollTimer);
  state.msPollTimer = setInterval(async () => {
    const st = await state.api.get_ms_login_state();
    if (!st) return;
    if (st.code) {
      $("ms-code-val").textContent = st.code;
      $("ms-code-box").classList.remove("hidden");
      $("ms-copy-btn").classList.remove("hidden");
      if (st.uri) {
        state.msUri = st.uri;
        $("ms-open-url-btn").classList.remove("hidden");
        $("ms-status-text").textContent = `Ingresa este c\u00f3digo en ${st.uri}:`;
      }
    }
    if (st.status === "success") {
      clearInterval(state.msPollTimer);
      $("modal-ms-login").classList.add("hidden");
      state.boot = await state.api.get_bootstrap();
      skinCtrl.uuid = null;
      renderAll();
      if (typeof syncSkinShowcase === "function") syncSkinShowcase();
    } else if (st.status === "error") {
      clearInterval(state.msPollTimer);
      $("ms-status-text").textContent = st.error || "No se pudo iniciar sesi\u00f3n.";
      $("ms-code-box").classList.add("hidden");
      $("ms-copy-btn").classList.add("hidden");
    } else if (st.status === "cancelled") {
      clearInterval(state.msPollTimer);
      $("modal-ms-login").classList.add("hidden");
    }
  }, 500);
}

function bindEvents() {
  document.addEventListener("click", () => closeAllMenus());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeAllMenus();
  });

  $("nav-home").addEventListener("click", () => setView("home"));
  const _navMp = $("nav-modpacks");
  if (_navMp) _navMp.addEventListener("click", () => setView("modpacks"));
  const _mpSearchBtn = $("mp-search-btn");
  if (_mpSearchBtn) _mpSearchBtn.addEventListener("click", () => { mpState.query = $("mp-search-input").value.trim(); mpState.offset = 0; runModpackSearch(); });
  const _mpSearchInp = $("mp-search-input");
  if (_mpSearchInp) _mpSearchInp.addEventListener("keydown", (e) => { if (e.key === "Enter") { mpState.query = _mpSearchInp.value.trim(); mpState.offset = 0; runModpackSearch(); } });
  const _mpRefresh = $("mp-refresh-btn");
  if (_mpRefresh) _mpRefresh.addEventListener("click", () => { mpState.filtersLoaded = false; loadModpackFilters(); runModpackSearch(); });
  const _mpClose = $("mp-modal-close");
  if (_mpClose) _mpClose.addEventListener("click", () => $("modal-modpack").classList.add("hidden"));
  const _mpWeb = $("mp-modal-web");
  if (_mpWeb) _mpWeb.addEventListener("click", () => { if (mpState.modalUrl) state.api.open_modrinth_url(mpState.modalUrl); });
  const _mpModal = $("modal-modpack");
  if (_mpModal) _mpModal.addEventListener("click", (e) => { if (e.target === _mpModal) _mpModal.classList.add("hidden"); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && _mpModal && !_mpModal.classList.contains("hidden")) _mpModal.classList.add("hidden"); });
  $("nav-settings").addEventListener("click", () => setView("settings"));

async function _kodaOnSourceChanged(res) {
  if (state.activeView === "worlds" && typeof _kwLoadOverview === "function") {
    const nextSrc =
      (res && res.state && res.state.settings && res.state.settings.profile_source) ||
      (state.boot && state.boot.settings && state.boot.settings.profile_source) ||
      (typeof getEffectiveSource === "function" ? getEffectiveSource() : "minecraft");
    _kwState.source = nextSrc;
    _kwState.profileId = "";
    _kwState.selectedWorld = "";
    _kwState.selectedDetail = null;
    if (typeof _kwClearBackupNotice === "function") _kwClearBackupNotice();
    await _kwLoadOverview(nextSrc);
  }
}

  $("source-mc").addEventListener("click", async () => {
    const res = await state.api.set_profile_source("minecraft");
    if (res && res.ok) {
      state.boot = res.state;
      renderAll();
      await _kodaOnSourceChanged(res);
    }
  });
  $("source-koda").addEventListener("click", async () => {
    const res = await state.api.set_profile_source("koda");
    if (res && res.ok) {
      state.boot = res.state;
      renderAll();
      await _kodaOnSourceChanged(res);
    }
  });

  $("acct-trigger").addEventListener("click", (e) => {
    e.stopPropagation();
    const accts = (state.boot && state.boot.accounts) || [];
    if (!accts.length) {
      closeAllMenus(null);
      openMsLogin();
      return;
    }
    const menu = $("acct-menu");
    const wasHidden = menu.classList.contains("hidden");
    closeAllMenus(wasHidden ? menu : null);
    menu.classList.toggle("hidden", !wasHidden);
  });
  $("acct-manage-btn").addEventListener("click", () => {
    $("acct-menu").classList.add("hidden");
    setSettingsTab("accounts", false);
    setView("settings");
  });

  $("play-btn").addEventListener("click", async () => {
    if (state.boot && state.boot.launch && state.boot.launch.running) {
      await state.api.stop_game();
      return;
    }
    const pNow = await state.api.poll_launch(state.logOffset);
    if (pNow && pNow.running) {
      await state.api.stop_game();
      return;
    }
    const res = await state.api.launch_active();
    if (res && !res.ok && res.error) {
      renderLaunchState({ busy: false, running: false, status: res.error, status_error: true });
    }
  });

  $("open-dir-btn").addEventListener("click", () => state.api.open_folder("active"));
  $("log-toggle-btn").addEventListener("click", () => $("log-drawer").classList.toggle("hidden"));
  $("log-close-btn").addEventListener("click", () => $("log-drawer").classList.add("hidden"));
  $("log-clear-btn").addEventListener("click", async () => {
    await state.api.clear_log();
    $("log-body").textContent = "";
    state.logOffset = 0;
  });

  $("hero-catalog-btn").addEventListener("click", async () => {
    const btn = $("hero-catalog-btn");
    btn.disabled = true;
    btn.style.opacity = "0.5";
    const res = await state.api.load_manifest_catalog();
    btn.disabled = false;
    btn.style.opacity = "1";
    if (res && res.ok) {
      state.boot = res.state;
      renderAll();
    }
  });

  // Configuracion
  $("ram-slider").addEventListener("input", (e) => {
    const gb = parseInt(e.target.value, 10) || 4;
    $("ram-value").textContent = `${gb * 1024} MB`;
  });
  $("ram-slider").addEventListener("change", async (e) => {
    const gb = parseInt(e.target.value, 10) || 4;
    const res = await state.api.update_settings({ max_memory_mb: gb * 1024 });
    if (res && res.ok) state.boot = res.state;
  });

  $("snap-check").addEventListener("change", async (e) => {
    const res = await state.api.update_settings({ show_snapshots: e.target.checked });
    if (res && res.ok) {
      state.boot = res.state;
      renderHome();
    }
  });

  ["game", "launcher", "accounts", "system"].forEach((t) => {
    $(`stab-${t}`).addEventListener("click", () => setSettingsTab(t, true));
  });

  $("skin-head-toggle").addEventListener("change", async (e) => {
    const checked = e.target.checked;
    const curSize = parseInt($("skin-size-slider").value, 10) || 74;
    if (state.boot && state.boot.settings) state.boot.settings.show_skin_head = checked;
    applySkinHeadControls(checked, curSize);
    syncSkinShowcase();
    const res = await state.api.update_settings({ show_skin_head: checked });
    if (res && res.ok) {
      state.boot = res.state;
      syncSkinShowcase();
    }
  });

  $("skin-size-slider").addEventListener("input", (e) => {
    const sz = Math.max(50, Math.min(110, parseInt(e.target.value, 10) || 74));
    if (state.boot && state.boot.settings) state.boot.settings.skin_head_size = sz;
    applySkinHeadControls($("skin-head-toggle").checked, sz);
  });

  $("skin-size-slider").addEventListener("change", async (e) => {
    const sz = Math.max(50, Math.min(110, parseInt(e.target.value, 10) || 74));
    const res = await state.api.update_settings({ skin_head_size: sz });
    if (res && res.ok) {
      state.boot = res.state;
      syncSkinShowcase();
    }
  });

  $("skin-size-reset").addEventListener("click", async () => {
    if (state.boot && state.boot.settings) state.boot.settings.skin_head_size = 74;
    applySkinHeadControls($("skin-head-toggle").checked, 74);
    const res = await state.api.update_settings({ skin_head_size: 74 });
    if (res && res.ok) {
      state.boot = res.state;
      syncSkinShowcase();
    }
  });

  $("theme-acrylic").addEventListener("click", async () => {
    applyTheme("acrylic", state.boot.settings.accent_color);
    const res = await state.api.update_settings({ theme_mode: "acrylic" });
    if (res && res.ok) state.boot = res.state;
  });
  $("theme-dark").addEventListener("click", async () => {
    applyTheme("dark", state.boot.settings.accent_color);
    const res = await state.api.update_settings({ theme_mode: "dark" });
    if (res && res.ok) state.boot = res.state;
  });

  ["auto", "en", "es"].forEach((code) => {
    const btn = $(`lang-${code}`);
    if (!btn) return;
    btn.addEventListener("click", async () => {
      if (state.boot && state.boot.settings) state.boot.settings.language = code;
      applyI18n();
      const res = await state.api.update_settings({ language: code });
      if (res && res.ok) {
        state.boot = res.state;
        renderAll();
      }
    });
  });

  const swWrap = $("accent-swatches");
  ACCENT_PRESETS.forEach((p) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "swatch";
    b.style.background = p.hex;
    b.dataset.hex = p.hex;
    b.title = p.name;
    b.addEventListener("click", async () => {
      applyTheme(state.boot.settings.theme_mode, p.hex);
      const res = await state.api.update_settings({ accent_color: p.hex });
      if (res && res.ok) state.boot = res.state;
    });
    swWrap.appendChild(b);
  });

  $("accent-custom").addEventListener("input", (e) => {
    const hex = e.target.value;
    applyTheme(state.boot.settings.theme_mode, hex);
    if (state.accentTimer) clearTimeout(state.accentTimer);
    state.accentTimer = setTimeout(async () => {
      const res = await state.api.update_settings({ accent_color: hex });
      if (res && res.ok) state.boot = res.state;
    }, 150);
  });

  $("btn-ms-login").addEventListener("click", openMsLogin);
  $("ms-copy-btn").addEventListener("click", async () => {
    const code = $("ms-code-val").textContent.trim();
    try {
      await navigator.clipboard.writeText(code);
      $("ms-copy-btn").textContent = "Copiado";
      setTimeout(() => ($("ms-copy-btn").textContent = "Copiar c\u00f3digo"), 1400);
    } catch (_e) {}
  });
  $("ms-open-url-btn").addEventListener("click", () => {
    if (state.msUri) state.api.open_login_url(state.msUri);
  });
  $("ms-cancel-btn").addEventListener("click", async () => {
    if (state.msPollTimer) clearInterval(state.msPollTimer);
    await state.api.cancel_ms_login();
    $("modal-ms-login").classList.add("hidden");
  });

  $("pm-confirm-btn").addEventListener("click", confirmProfileModal);
  $("pm-cancel-btn").addEventListener("click", () => {
    $("modal-profile").classList.add("hidden");
    state.modalAction = null;
  });
  $("pm-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") confirmProfileModal();
  });

  $("pm-loader-vanilla").addEventListener("click", () => setModalLoader("vanilla"));
  $("pm-loader-fabric").addEventListener("click", () => setModalLoader("fabric", modalState.fabricVersion));
  $("pm-refresh-catalog").addEventListener("click", loadCatalogForModal);
  $("pm-ram-custom-toggle").addEventListener("change", () => {
    const gm = Math.max(512, parseInt((state.boot && state.boot.settings && state.boot.settings.max_memory_mb) || 4096, 10));
    syncModalRamUI(gm);
  });
  $("pm-ram-slider").addEventListener("input", () => {
    const gm = Math.max(512, parseInt((state.boot && state.boot.settings && state.boot.settings.max_memory_mb) || 4096, 10));
    syncModalRamUI(gm);
  });
  $("allow-mc-modrinth-check").addEventListener("change", async (e) => {
    const res = await state.api.update_settings({ allow_modrinth_appdata: e.target.checked });
    if (res && res.ok) {
      state.boot = res.state;
      renderModsView();
    }
  });

  $("btn-mc-rescan").addEventListener("click", async () => {
    const res = await state.api.rescan_minecraft();
    if (res && res.ok) {
      state.boot = res.state;
      renderAll();
    }
  });
  $("btn-mc-open").addEventListener("click", () => state.api.open_folder("mc"));

  $("java-details").addEventListener("toggle", (e) => {
    if (e.target.open) loadJavas();
  });
  $("btn-java-scan").addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    $("java-details").open = true;
    loadJavas();
  });

  bindSkinStageEvents();
  window.addEventListener("resize", () => syncSkinShowcase());
}

async function initApp() {
  if (!window.pywebview || !window.pywebview.api) return;
  state.api = window.pywebview.api;
  bindEvents();
  state.boot = await state.api.get_bootstrap();
  renderAll();
  startLogPolling();
}

window.addEventListener("pywebviewready", initApp);
if (window.pywebview && window.pywebview.api) {
  initApp();
}


/* Wrapper seguro de renderLaunchState para barra de lanzamiento unificada */
function renderLaunchState(launch) {
  if (typeof _origRenderLaunchState === "function") {
    try {
      _origRenderLaunchState(launch);
    } catch (_err) {
      // Mantiene viva la barra unificada aunque cambien nodos heredados
    }
  }
  renderLaunchStrip(launch, "", true);
}


/* =========================================================
 * Navegacion Atras / Adelante + mouse lateral + clearance cabeza 3D
 * ========================================================= */
const KODA_SKIN_CANDIDATE_IDS = ["skin-showcase"];

const kodaNavHistory = {
  stack: [],
  index: -1,
  lastMouseNavAt: 0,
};

function buildNavSnapshot() {
  const v = state.activeView || "home";
  return {
    view: v,
    instanceSource: v === "instance" ? instanceState.source : null,
    instanceProfileId: v === "instance" ? instanceState.profileId : null,
    instanceTab: v === "instance" ? (instanceState.tab || "content") : "content",
  };
}

function sameNavSnapshot(a, b) {
  if (!a || !b) return false;
  return (
    a.view === b.view &&
    a.instanceSource === b.instanceSource &&
    a.instanceProfileId === b.instanceProfileId &&
    a.instanceTab === b.instanceTab
  );
}

function recordNavSnapshot() {
  const snap = buildNavSnapshot();
  if (kodaNavHistory.index >= 0 && sameNavSnapshot(kodaNavHistory.stack[kodaNavHistory.index], snap)) {
    syncNavHistoryButtons();
    return;
  }
  if (kodaNavHistory.index < kodaNavHistory.stack.length - 1) {
    kodaNavHistory.stack = kodaNavHistory.stack.slice(0, kodaNavHistory.index + 1);
  }
  kodaNavHistory.stack.push(snap);
  if (kodaNavHistory.stack.length > 50) {
    kodaNavHistory.stack.shift();
  }
  kodaNavHistory.index = kodaNavHistory.stack.length - 1;
  syncNavHistoryButtons();
}

function syncNavHistoryButtons() {
  const backBtn = $("nav-back-btn");
  const fwdBtn = $("nav-fwd-btn");
  if (backBtn) backBtn.disabled = kodaNavHistory.index <= 0;
  if (fwdBtn) fwdBtn.disabled = kodaNavHistory.index >= kodaNavHistory.stack.length - 1;
}

function applyNavSnapshot(entry) {
  if (!entry) return;
  if (entry.view === "instance") {
    const curSrc = getEffectiveSource();
    const prof = entry.instanceProfileId ? findInstanceProfile(entry.instanceSource, entry.instanceProfileId) : null;
    if (!prof || entry.instanceSource !== curSrc) {
      setView("home", { fromHistory: true });
      return;
    }
    const sameProfile =
      instanceState.source === entry.instanceSource &&
      instanceState.profileId === entry.instanceProfileId;
    instanceState.source = entry.instanceSource;
    instanceState.profileId = entry.instanceProfileId;
    instanceState.tab = entry.instanceTab || "content";
    instanceState.category = entry.instanceCategory || "mods";
    setView("instance", { fromHistory: true });
    if (!sameProfile || !instanceState.summary) {
      loadInstanceContentSummary();
    }
    return;
  }
  setView(entry.view || "home", { fromHistory: true });
}

function navGoBack() {
  const mpModal = $("modal-modpack");
  if (mpModal && !mpModal.classList.contains("hidden")) {
    mpModal.classList.add("hidden");
    return;
  }
  if (kodaNavHistory.index <= 0) return;
  kodaNavHistory.index -= 1;
  applyNavSnapshot(kodaNavHistory.stack[kodaNavHistory.index]);
  syncNavHistoryButtons();
}

function navGoForward() {
  if (kodaNavHistory.index >= kodaNavHistory.stack.length - 1) return;
  kodaNavHistory.index += 1;
  applyNavSnapshot(kodaNavHistory.stack[kodaNavHistory.index]);
  syncNavHistoryButtons();
}

function findSkinShowcaseEl() {
  for (const id of KODA_SKIN_CANDIDATE_IDS) {
    const el = document.getElementById(id);
    if (el) return el;
  }
  const candidates = Array.from(document.querySelectorAll('[id*="skin" i], [class*="skin" i]'));
  for (const el of candidates) {
    const cs = getComputedStyle(el);
    if (cs.position !== "fixed" && cs.position !== "absolute") continue;
    const r = el.getBoundingClientRect();
    if (r.width >= 48 && r.height >= 48) return el;
  }
  return null;
}

let _skinClearanceRaf = 0;

function scheduleSkinClearance() {
  if (_skinClearanceRaf) cancelAnimationFrame(_skinClearanceRaf);
  _skinClearanceRaf = requestAnimationFrame(() => {
    _skinClearanceRaf = 0;
    updateSkinClearance();
  });
}

function updateSkinClearance() {
  const views = ["view-home", "view-instance", "view-modpacks", "view-worlds", "view-settings"];
  const activeId =
    state.activeView === "instance"
      ? "view-instance"
      : state.activeView === "modpacks"
        ? "view-modpacks"
        : state.activeView === "worlds"
          ? "view-worlds"
          : state.activeView === "settings"
            ? "view-settings"
            : "view-home";

  // Limpiar vistas no activas
  views.forEach((vid) => {
    if (vid !== activeId) {
      const vel = document.getElementById(vid);
      if (vel && vel.dataset.kodaPadApplied === "1") {
        vel.style.paddingRight = "";
        delete vel.dataset.kodaPadApplied;
      }
    }
  });

  const headEl = document.getElementById("right-rail-dock") || findSkinShowcaseEl();
  const activeViewEl = document.getElementById(activeId);
  if (!headEl || !activeViewEl) return;

  headEl.style.pointerEvents = "";

  // Guardar padding base de la vista antes de tocarlo
  if (activeViewEl.dataset.kodaBasePadR === undefined) {
    const csBase = getComputedStyle(activeViewEl);
    activeViewEl.dataset.kodaBasePadR = String(parseFloat(csBase.paddingRight) || 0);
    activeViewEl.dataset.kodaBasePadL = String(parseFloat(csBase.paddingLeft) || 0);
  }
  const basePadR = parseFloat(activeViewEl.dataset.kodaBasePadR) || 0;
  const basePadL = parseFloat(activeViewEl.dataset.kodaBasePadL) || 0;

  // Verificar si la app realmente muestra la cabeza en esta vista
  const headCs = getComputedStyle(headEl);
  const hiddenByApp =
    headEl.classList.contains("hidden") ||
    headCs.display === "none" ||
    headCs.visibility === "hidden";

  if (hiddenByApp) {
    headEl.classList.remove("koda-skin-crowded");
    if (activeViewEl.dataset.kodaPadApplied === "1") {
      activeViewEl.style.paddingRight = "";
      delete activeViewEl.dataset.kodaPadApplied;
    }
    return;
  }

  const viewRect = activeViewEl.getBoundingClientRect();
  const headRect = headEl.getBoundingClientRect();
  if (headRect.width < 10 || headRect.height < 10 || viewRect.width < 10) {
    return;
  }

  // Si la cabeza queda arriba de la vista, no hay solapamiento
  if (headRect.bottom <= viewRect.top + 6) {
    headEl.classList.remove("koda-skin-crowded");
    if (activeViewEl.dataset.kodaPadApplied === "1") {
      activeViewEl.style.paddingRight = "";
      delete activeViewEl.dataset.kodaPadApplied;
    }
    return;
  }

  const contentEl =
    activeId === "view-home"
      ? $("home-unified")
      : activeId === "view-instance"
        ? $("instance-view-root")
        : activeId === "view-worlds"
          ? document.querySelector("#view-worlds .kw-shell")
          : null;

  const gap = 22;
  const neededRightZone = Math.max(0, Math.ceil(viewRect.right - headRect.left + gap));

  if (!contentEl) {
    if (activeViewEl.dataset.kodaPadApplied === "1") {
      activeViewEl.style.paddingRight = "";
      delete activeViewEl.dataset.kodaPadApplied;
    }
    const hostEl = activeViewEl.parentElement;
    const availW = Math.max(viewRect.width, hostEl ? hostEl.getBoundingClientRect().width : 0);
    headEl.classList.toggle("koda-skin-crowded", availW < 1050);
    return;
  }

  const parsedMax = parseFloat(getComputedStyle(contentEl).maxWidth);
  const targetMaxW = Number.isFinite(parsedMax) && parsedMax > 0 ? parsedMax : 880;
  const innerUnpaddedW = Math.max(0, viewRect.width - basePadL - basePadR);
  const renderedCenteredW = Math.min(targetMaxW, innerUnpaddedW);
  const rightClearanceIfCentered = (innerUnpaddedW - renderedCenteredW) / 2 + basePadR;

  if (rightClearanceIfCentered >= neededRightZone) {
    headEl.classList.remove("koda-skin-crowded");
    if (activeViewEl.dataset.kodaPadApplied === "1") {
      activeViewEl.style.paddingRight = "";
      delete activeViewEl.dataset.kodaPadApplied;
    }
    return;
  }

  // Hay colision: primero intentamos reservar margen derecho si quedan >= 560px para tarjetas
  const remainingForCards = viewRect.width - basePadL - neededRightZone;
  if (remainingForCards >= 560) {
    headEl.classList.remove("koda-skin-crowded");
    activeViewEl.style.paddingRight = neededRightZone + "px";
    activeViewEl.dataset.kodaPadApplied = "1";
  } else {
    // Ventana demasiado estrecha: ocultamos suavemente la cabeza para no aplastar botones
    if (activeViewEl.dataset.kodaPadApplied === "1") {
      activeViewEl.style.paddingRight = "";
      delete activeViewEl.dataset.kodaPadApplied;
    }
    headEl.classList.add("koda-skin-crowded");
  }
}

function syncSkinShowcase() {
  const active = state.boot && state.boot.active_account;
  const box = $("skin-showcase");
  if (!active) {
    skinCtrl.uuid = null;
    if (box) box.classList.add("hidden");
  }
  if (typeof _origSyncSkinShowcase === "function") {
    try {
      _origSyncSkinShowcase();
    } catch (_err) {
    }
  }
  if (!active && box) box.classList.add("hidden");
  if (typeof renderQuickPlay === "function") {
    try {
      renderQuickPlay();
    } catch (_err) {}
  }
  if (active && typeof scheduleSkinClearance === "function") {
    scheduleSkinClearance();
  }
}

function initKodaNavAndSkinFix() {
  const backBtn = $("nav-back-btn");
  const fwdBtn = $("nav-fwd-btn");
  if (backBtn && !backBtn.dataset.bound) {
    backBtn.dataset.bound = "1";
    backBtn.addEventListener("click", () => navGoBack());
  }
  if (fwdBtn && !fwdBtn.dataset.bound) {
    fwdBtn.dataset.bound = "1";
    fwdBtn.addEventListener("click", () => navGoForward());
  }

  if (kodaNavHistory.stack.length === 0) {
    recordNavSnapshot();
  }
  syncNavHistoryButtons();

  // Botones laterales del mouse (3 = atras, 4 = adelante)
  const blockSideButtons = (e) => {
    if (e.button === 3 || e.button === 4) {
      e.preventDefault();
      e.stopPropagation();
    }
  };

  window.addEventListener("mousedown", blockSideButtons, { capture: true });
  window.addEventListener("auxclick", blockSideButtons, { capture: true });
  window.addEventListener(
    "mouseup",
    (e) => {
      if (e.button !== 3 && e.button !== 4) return;
      e.preventDefault();
      e.stopPropagation();
      const now = Date.now();
      if (now - kodaNavHistory.lastMouseNavAt < 80) return;
      kodaNavHistory.lastMouseNavAt = now;
      if (e.button === 3) {
        navGoBack();
      } else {
        navGoForward();
      }
    },
    { capture: true }
  );

  // Atajos de teclado tipo navegador: Alt+FlechaIzq / Alt+FlechaDer
  window.addEventListener("keydown", (e) => {
    if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      navGoBack();
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      navGoForward();
    }
  });

  window.addEventListener("resize", () => scheduleSkinClearance());
  scheduleSkinClearance();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initKodaNavAndSkinFix);
} else {
  initKodaNavAndSkinFix();
}


/* =========================================================
 * Fix giro 3D cabeza + desbloqueo/creacion de carpeta .minecraft
 * ========================================================= */
function getEffectiveSource() {
  const b = state.boot || {};
  const pref =
    (b.settings && (b.settings.profile_source || b.settings.source)) ||
    b.profile_source ||
    b.source;
  if (pref === "minecraft") return "minecraft";
  if (typeof _origGetEffectiveSource === "function") {
    return _origGetEffectiveSource();
  }
  return "koda";
}

function unlockMinecraftSourceButton() {
  const cluster = document.querySelector(".topbar-nav-cluster");
  if (!cluster) return;
  cluster.querySelectorAll("button").forEach((btn) => {
    const txt = (btn.textContent || "").trim().toLowerCase();
    if (txt === ".minecraft") {
      btn.disabled = false;
      btn.removeAttribute("disabled");
      btn.setAttribute("aria-disabled", "false");
      btn.classList.remove("disabled", "is-disabled");
      btn.style.pointerEvents = "";
      btn.style.opacity = "";
      btn.title = "Perfiles de .minecraft (clic para abrir o re-escanear)";
    }
  });
}

function renderTopbar() {
  if (typeof _origRenderTopbar === "function") {
    _origRenderTopbar();
  }
  unlockMinecraftSourceButton();
}

let mcEmptyReqSeq = 0;

async function renderMinecraftEmptyCard(listEl) {
  const reqId = ++mcEmptyReqSeq;
  listEl.innerHTML = `<div class="glass-card hu-mc-empty-card"><div class="hu-mc-empty-desc">Comprobando carpeta .minecraft...</div></div>`;

  let st = null;
  try {
    if (state.api && state.api.get_mc_folder_status) {
      st = await state.api.get_mc_folder_status();
    }
  } catch (_err) {
    st = null;
  }
  if (reqId !== mcEmptyReqSeq || !document.body.contains(listEl)) return;

  const exists = Boolean(st && st.exists);
  const pathText = (st && st.path) || "%APPDATA%\\.minecraft";
  const lpCorrupt = Boolean(st && st.lp_corrupt);
  const hasLp = Boolean(st && st.has_launcher_profiles);

  let title = "No se encontr\u00f3 la carpeta .minecraft";
  let desc = "Puedes crear una carpeta .minecraft limpia con la estructura b\u00e1sica (versions/, saves/, resourcepacks/ y launcher_profiles.json) o re-escanear si acabas de moverla.";
  let primaryLabel = "Crear carpeta .minecraft";

  if (exists && lpCorrupt) {
    title = "launcher_profiles.json est\u00e1 da\u00f1ado";
    desc = "La carpeta existe, pero su archivo de perfiles no se pudo leer. Abre la carpeta para revisarlo o hacer una copia antes de re-escanear.";
    primaryLabel = "";
  } else if (exists && !hasLp) {
    title = ".minecraft existe, pero no tiene perfiles";
    desc = "Se detect\u00f3 la carpeta, pero falta launcher_profiles.json. Puedes inicializarlo sin borrar tus mundos, mods ni resource packs existentes.";
    primaryLabel = "Inicializar perfiles";
  } else if (exists) {
    title = "No se detectaron perfiles en .minecraft";
    desc = "La carpeta existe, pero no hay perfiles listos para mostrar. Puedes inicializar el perfil base (con respaldo previo de launcher_profiles.json) o re-escanear.";
    primaryLabel = "Inicializar perfil base";
  }

  listEl.innerHTML = `
    <div class="glass-card hu-mc-empty-card">
      <div class="hu-mc-empty-icon">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
        </svg>
      </div>
      <h2 class="hu-mc-empty-title">${escapeHtml(title)}</h2>
      <p class="hu-mc-empty-desc">${escapeHtml(desc)}</p>
      <span class="mono-pill">${escapeHtml(pathText)}</span>
      <div class="hu-mc-empty-actions">
        ${primaryLabel ? `<button id="hu-mc-init-btn" class="btn-primary-sm" type="button">${escapeHtml(primaryLabel)}</button>` : ""}
        <button id="hu-mc-open-btn" class="btn-ghost-sm" type="button">${exists ? "Abrir .minecraft" : "Abrir AppData"}</button>
        <button id="hu-mc-rescan-btn" class="btn-ghost-sm" type="button">Re-escanear</button>
      </div>
      <div id="hu-mc-empty-msg" class="hu-mc-empty-msg"></div>
    </div>
  `;

  const msgEl = $("hu-mc-empty-msg");
  const initBtn = $("hu-mc-init-btn");
  if (initBtn) {
    initBtn.addEventListener("click", async () => {
      initBtn.disabled = true;
      initBtn.textContent = "Creando...";
      msgEl.textContent = "";
      msgEl.classList.remove("is-ok");
      try {
        const res = await state.api.init_minecraft_dir();
        if (res && res.ok) {
          if (res.state) state.boot = res.state;
          renderAll();
        } else {
          msgEl.textContent = (res && res.error) || "No se pudo inicializar .minecraft.";
          initBtn.disabled = false;
          initBtn.textContent = primaryLabel;
        }
      } catch (_err) {
        msgEl.textContent = "Error ejecutando init_minecraft_dir.";
        initBtn.disabled = false;
        initBtn.textContent = primaryLabel;
      }
    });
  }

  const openBtn = $("hu-mc-open-btn");
  if (openBtn) {
    openBtn.addEventListener("click", () => {
      if (state.api.open_mc_root_folder) {
        state.api.open_mc_root_folder();
      }
    });
  }

  const rescanBtn = $("hu-mc-rescan-btn");
  if (rescanBtn) {
    rescanBtn.addEventListener("click", async () => {
      const res = await state.api.rescan_minecraft();
      if (res && res.ok) {
        state.boot = res.state;
        renderAll();
      }
    });
  }
}

// Re-aplicar desbloqueo inicial al cargar
setTimeout(unlockMinecraftSourceButton, 50);


/* Modal crear/editar perfiles en .minecraft */
let _mcManifestCache = null;

async function _fetchMojangManifestVersions() {
  if (_mcManifestCache) return _mcManifestCache;
  try {
    const resp = await fetch("https://launchermeta.mojang.com/mc/game/version_manifest_v2.json");
    if (!resp.ok) return null;
    const data = await resp.json();
    if (data && Array.isArray(data.versions)) {
      _mcManifestCache = data.versions
        .map((v) => ({ id: String(v.id || ""), type: String(v.type || "release") }))
        .filter((v) => v.id);
      return _mcManifestCache;
    }
  } catch (_err) {
  }
  return null;
}

function openMcProfileModal(mode, profile = null) {
  const old = document.getElementById("modal-mc-profile");
  if (old) old.remove();

  const modal = document.createElement("div");
  modal.id = "modal-mc-profile";
  modal.className = "modal-backdrop";
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.innerHTML = `
    <div class="glass-card modal-card" style="width:min(450px,92vw)">
      <h2 id="mcp-title" class="card-title" style="margin:0 0 14px"></h2>
      <div style="display:flex;flex-direction:column;gap:11px">
        <div class="mp-filter-item">
          <label class="mp-label">Nombre del perfil</label>
          <input id="mcp-name" class="text-input" type="text" placeholder="Ej. Survival 1.21.4" />
        </div>
        <div class="mp-filter-item">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
            <label class="mp-label" style="margin:0">Versi&oacute;n de Minecraft</label>
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:11.5px;color:var(--text-dim);cursor:pointer">
              <input id="mcp-show-snaps" type="checkbox" />
              <span>Snapshots</span>
            </label>
          </div>
          <select id="mcp-ver-select" class="text-input"></select>
          <input id="mcp-ver-custom" class="text-input hidden" type="text" placeholder="ID exacto (ej. fabric-loader-0.16.9-1.21.4)" style="margin-top:6px" />
        </div>
        <div class="mp-filter-item">
          <label class="mp-label">RAM personalizada (MB, opcional)</label>
          <input id="mcp-ram" class="text-input" type="number" min="512" step="512" placeholder="Ej. 4096 (vac&iacute;o = global)" />
        </div>
        <div id="mcp-err" class="modal-error"></div>
      </div>
      <div class="modal-actions" style="margin-top:14px">
        <button id="mcp-cancel" class="btn-ghost-sm" type="button">Cancelar</button>
        <button id="mcp-save" class="btn-primary-sm" type="button">Guardar</button>
      </div>
    </div>
  `;
  document.body.appendChild(modal);

  const closeModal = () => modal.remove();
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  modal.querySelector("#mcp-cancel").addEventListener("click", closeModal);

  const titleEl = modal.querySelector("#mcp-title");
  const nameEl = modal.querySelector("#mcp-name");
  const selEl = modal.querySelector("#mcp-ver-select");
  const customEl = modal.querySelector("#mcp-ver-custom");
  const snapEl = modal.querySelector("#mcp-show-snaps");
  const ramEl = modal.querySelector("#mcp-ram");
  const errEl = modal.querySelector("#mcp-err");
  const saveBtn = modal.querySelector("#mcp-save");

  const initialVer = mode === "edit" && profile ? (profile.version_id || "latest-release") : "latest-release";

  const populateVersions = (manifestList, keepValue) => {
    const showSnaps = Boolean(snapEl.checked);
    const seen = new Set();
    const opts = [];

    const pushOpt = (val, label) => {
      if (!val || seen.has(val)) return;
      seen.add(val);
      opts.push({ val, label: label || val });
    };

    pushOpt("latest-release", "\u00daltima versi\u00f3n (latest-release)");
    pushOpt("latest-snapshot", "\u00daltima snapshot (latest-snapshot)");

    const b = state.boot || {};
    ((b.mc && b.mc.profiles) || []).forEach((p) => {
      if (p.version_id && p.version_id !== "latest-release" && p.version_id !== "latest-snapshot") {
        pushOpt(p.version_id, `${p.version_id} (instalada)`);
      }
      if (p.inherits_from) pushOpt(p.inherits_from, p.inherits_from);
    });

    const catVers = (manifestList && manifestList.length)
      ? manifestList
      : ((b.catalog && b.catalog.versions) || []).map((v) =>
          typeof v === "string" ? { id: v, type: "release" } : { id: v.id, type: v.type || "release" }
        );

    const showOld = Boolean(state.boot && state.boot.settings && state.boot.settings.show_old_versions);
    catVers.forEach((v) => {
      if (!v || !v.id) return;
      if (v.type === "snapshot" && !showSnaps) return;
      if ((v.type === "old_beta" || v.type === "old_alpha") && !showOld) return;
      if (v.type !== "release" && v.type !== "snapshot" && v.type !== "old_beta" && v.type !== "old_alpha") return;
      const vtag = v.type === "old_beta" ? "beta" : (v.type === "old_alpha" ? "alpha" : v.type);
      pushOpt(v.id, v.type === "release" ? v.id : `${v.id} (${vtag})`);
    });

    pushOpt("__custom__", "Otra versi\u00f3n (escribir manualmente)...");

    selEl.innerHTML = opts
      .map((o) => `<option value="${escapeHtml(o.val)}">${escapeHtml(o.label)}</option>`)
      .join("");

    if (keepValue && seen.has(keepValue)) {
      selEl.value = keepValue;
      customEl.classList.add("hidden");
    } else if (keepValue) {
      selEl.value = "__custom__";
      customEl.value = keepValue;
      customEl.classList.remove("hidden");
    } else {
      selEl.value = "latest-release";
      customEl.classList.add("hidden");
    }
  };

  selEl.addEventListener("change", () => {
    if (selEl.value === "__custom__") {
      customEl.classList.remove("hidden");
      customEl.focus();
    } else {
      customEl.classList.add("hidden");
    }
  });

  snapEl.addEventListener("change", () => {
    const cur = selEl.value === "__custom__" ? customEl.value.trim() : selEl.value;
    populateVersions(_mcManifestCache, cur);
  });

  if (mode === "edit" && profile) {
    titleEl.textContent = "Editar perfil (.minecraft)";
    nameEl.value = profile.name || "";
    const ramInfo = getProfileRamInfo("minecraft", profile.raw_id);
    ramEl.value = ramInfo && ramInfo.custom ? String(ramInfo.mb) : "";
  } else {
    titleEl.textContent = "Crear perfil (.minecraft)";
    nameEl.value = "";
    ramEl.value = "";
  }

  snapEl.checked = false;
  populateVersions(_mcManifestCache, initialVer);
  if (!_mcManifestCache) {
    _fetchMojangManifestVersions().then((list) => {
      if (list && document.body.contains(modal)) {
        const cur = selEl.value === "__custom__" ? customEl.value.trim() : selEl.value;
        populateVersions(list, cur);
      }
    });
  }

  saveBtn.addEventListener("click", async () => {
    errEl.textContent = "";
    const nm = nameEl.value.trim();
    const ver = selEl.value === "__custom__" ? customEl.value.trim() : selEl.value;
    const ramRaw = ramEl.value.trim();
    const ramVal = ramRaw ? parseInt(ramRaw, 10) : null;
    if (!nm) {
      errEl.textContent = "Escribe un nombre para el perfil.";
      return;
    }
    if (!ver) {
      errEl.textContent = "Elige o escribe una versi\u00f3n de Minecraft.";
      return;
    }
    saveBtn.disabled = true;
    try {
      const res =
        mode === "edit" && profile
          ? await state.api.update_mc_profile(profile.raw_id, nm, ver, ramVal)
          : await state.api.create_mc_profile(nm, ver, ramVal);
      if (res && res.ok) {
        if (res.state) state.boot = res.state;
        closeModal();
        renderAll();
      } else {
        errEl.textContent = (res && res.error) || "No se pudo guardar el perfil.";
      }
    } catch (_err) {
      errEl.textContent = "Error guardando el perfil en .minecraft.";
    } finally {
      if (document.body.contains(saveBtn)) saveBtn.disabled = false;
    }
  });

  setTimeout(() => nameEl.focus(), 40);
}

function openMcDeleteModal(profile) {
  if (!profile) return;
  const old = document.getElementById("modal-mc-delete");
  if (old) old.remove();

  const modal = document.createElement("div");
  modal.id = "modal-mc-delete";
  modal.className = "modal-backdrop";
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.innerHTML = `
    <div class="glass-card modal-card" style="width:min(420px,92vw)">
      <h2 class="card-title" style="margin:0 0 10px">Eliminar perfil (.minecraft)</h2>
      <p style="margin:0 0 12px;color:var(--text-muted);font-size:13.5px;line-height:1.45">
        Se eliminar&aacute; <strong>${escapeHtml(profile.name || profile.raw_id)}</strong> de <code>launcher_profiles.json</code> (se guarda copia de seguridad en <code>.bak</code>). Tus mundos y archivos no se borran.
      </p>
      <div id="mcd-err" class="modal-error"></div>
      <div class="modal-actions" style="margin-top:14px">
        <button id="mcd-cancel" class="btn-ghost-sm" type="button">Cancelar</button>
        <button id="mcd-confirm" class="btn-danger-xs" type="button" style="padding:8px 14px;font-size:13px">Eliminar</button>
      </div>
    </div>
  `;
  document.body.appendChild(modal);

  const closeModal = () => modal.remove();
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  modal.querySelector("#mcd-cancel").addEventListener("click", closeModal);

  const errEl = modal.querySelector("#mcd-err");
  const confirmBtn = modal.querySelector("#mcd-confirm");
  confirmBtn.addEventListener("click", async () => {
    errEl.textContent = "";
    confirmBtn.disabled = true;
    try {
      const res = await state.api.delete_mc_profile(profile.raw_id);
      if (res && res.ok) {
        if (res.state) state.boot = res.state;
        closeModal();
        renderAll();
      } else {
        errEl.textContent = (res && res.error) || "No se pudo eliminar el perfil.";
      }
    } catch (_err) {
      errEl.textContent = "Error al eliminar el perfil.";
    } finally {
      if (document.body.contains(confirmBtn)) confirmBtn.disabled = false;
    }
  });
}



/* Auto-refresh de perfiles .minecraft tras terminar descarga */
let _kodaLastMcScanSeq = 0;
let _kodaMcRefreshInFlight = false;
let _kodaPrevBusy = false;
let _kodaPrevRunning = false;

async function _kodaCheckMcScanSeq(pollData) {
  if (!pollData) return;
  const seq = typeof pollData.mc_scan_seq === "number" ? pollData.mc_scan_seq : _kodaLastMcScanSeq;
  const busyEnded = _kodaPrevBusy && !pollData.busy;
  const runEnded = _kodaPrevRunning && !pollData.running;
  _kodaPrevBusy = Boolean(pollData.busy);
  _kodaPrevRunning = Boolean(pollData.running);

  const hasPendingDl = Boolean(
    state.boot &&
    state.boot.mc &&
    Array.isArray(state.boot.mc.profiles) &&
    state.boot.mc.profiles.some((p) => p.status === "downloadable")
  );
  const needRefresh = seq > _kodaLastMcScanSeq || ((busyEnded || runEnded) && hasPendingDl);
  if (!needRefresh || _kodaMcRefreshInFlight) return;

  _kodaMcRefreshInFlight = true;
  try {
    if (state.api && typeof state.api.rescan_minecraft === "function") {
      const res = await state.api.rescan_minecraft();
      if (res && res.ok && res.state) {
        state.boot = res.state;
        if (seq > _kodaLastMcScanSeq) _kodaLastMcScanSeq = seq;
        const homeEl = document.getElementById("view-home");
        const onHome = state.activeView === "home" || (homeEl && homeEl.classList.contains("active"));
        if (onHome && typeof renderUnifiedHome === "function") {
          renderUnifiedHome();
        } else if (
          state.activeView === "instance" &&
          typeof instanceState !== "undefined" &&
          instanceState.source === "minecraft" &&
          typeof renderInstanceView === "function"
        ) {
          renderInstanceView();
        }
      }
    }
  } catch (_err) {
  } finally {
    _kodaMcRefreshInFlight = false;
  }
}


/* === Modulo Mundos y Packs + Toggle Versiones Antiguas === */
const _kwState = {
  inited: false,
  source: "minecraft",
  profileId: "",
  tab: "worlds",
  selectedWorld: "",
  selectedDetail: null,
  data: null,
  backupPollTimer: null,
  backupInfo: null,
  backupNoticeTimer: null,
  lastBackupSeq: 0,
};

function _kwPlaceholderIconSvg(size = 24) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg>`;
}

function _kwFolderSvg(size = 14) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`;
}

function _kwTrashSvg(size = 14) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>`;
}

function _kwArchiveSvg(size = 14) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="21 8 21 21 3 21 3 8"/><rect x="1" y="3" width="22" height="5"/><line x1="10" y1="12" x2="14" y2="12"/></svg>`;
}

function _kwDpLabel(enabledCnt, totalCnt) {
  const t = Number(totalCnt || 0);
  const e = enabledCnt === undefined || enabledCnt === null ? t : Number(enabledCnt);
  if (t > 0 && e !== t) return `Datapacks (${e}/${t})`;
  return `Datapacks (${t})`;
}

function _kwConfirmDialog({ title, message, confirmText = "Eliminar" }) {
  return new Promise((resolve) => {
    let modal = document.getElementById("kw-confirm-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "kw-confirm-modal";
      modal.className = "kw-modal-backdrop hidden";
      modal.innerHTML = `
        <div class="kw-modal-card" role="dialog" aria-modal="true">
          <h3 class="kw-modal-title" id="kw-cm-title"></h3>
          <p class="kw-modal-desc" id="kw-cm-desc"></p>
          <div class="kw-modal-actions">
            <button id="kw-cm-cancel" class="btn-ghost-sm" type="button">Cancelar</button>
            <button id="kw-cm-ok" class="kw-btn-danger" type="button">Eliminar</button>
          </div>
        </div>
      `;
      document.body.appendChild(modal);
    }
    const titleEl = modal.querySelector("#kw-cm-title");
    const descEl = modal.querySelector("#kw-cm-desc");
    const cancelBtn = modal.querySelector("#kw-cm-cancel");
    const okBtn = modal.querySelector("#kw-cm-ok");
    if (titleEl) titleEl.textContent = title || "Confirmar acci\u00f3n";
    if (descEl) descEl.textContent = message || "";
    if (okBtn) okBtn.textContent = confirmText;
    modal.classList.remove("hidden");

    const cleanup = (val) => {
      modal.classList.add("hidden");
      cancelBtn.removeEventListener("click", onCancel);
      okBtn.removeEventListener("click", onOk);
      modal.removeEventListener("click", onBackdrop);
      document.removeEventListener("keydown", onKey);
      resolve(val);
    };
    const onCancel = () => cleanup(false);
    const onOk = () => cleanup(true);
    const onBackdrop = (e) => { if (e.target === modal) cleanup(false); };
    const onKey = (e) => { if (e.key === "Escape") cleanup(false); };

    cancelBtn.addEventListener("click", onCancel);
    okBtn.addEventListener("click", onOk);
    modal.addEventListener("click", onBackdrop);
    document.addEventListener("keydown", onKey);
  });
}

function _kwSetTab(tab) {
  _kwState.tab = tab;
  const map = [
    ["worlds", "kw-tab-worlds", "kw-panel-worlds", "Abrir carpeta saves"],
    ["shaders", "kw-tab-shaders", "kw-panel-shaders", "Abrir carpeta Shaders"],
    ["resourcepacks", "kw-tab-resourcepacks", "kw-panel-resourcepacks", "Abrir carpeta Resource Packs"],
    ["backups", "kw-tab-backups", "kw-panel-backups", "Abrir carpeta backups"],
  ];
  map.forEach(([key, btnId, pnlId, lbl]) => {
    const b = document.getElementById(btnId);
    const p = document.getElementById(pnlId);
    if (b) b.classList.toggle("active", key === tab);
    if (p) p.classList.toggle("active", key === tab);
    if (key === tab) {
      const openLbl = document.getElementById("kw-open-active-label");
      if (openLbl) openLbl.textContent = lbl;
    }
  });
  if (tab === "backups") {
    _kwRenderBackupsTabStatus();
    _kwLoadAllBackups();
  }
}

function _kwUpdateSrcButtons() {
  const mcBtn = document.getElementById("kw-src-mc");
  const kdBtn = document.getElementById("kw-src-koda");
  if (mcBtn) mcBtn.classList.toggle("active", _kwState.source === "minecraft");
  if (kdBtn) kdBtn.classList.toggle("active", _kwState.source === "koda");
}

function _kwPopulateProfileSelect(sources) {
  const sel = document.getElementById("kw-profile-select");
  if (!sel || !sources) return;
  const list = _kwState.source === "koda" ? (sources.koda || []) : (sources.minecraft || []);
  sel.innerHTML = list
    .map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.label)}</option>`)
    .join("");
  if (list.some((x) => x.id === _kwState.profileId)) {
    sel.value = _kwState.profileId;
  } else if (list.length > 0) {
    _kwState.profileId = list[0].id;
    sel.value = list[0].id;
  } else {
    _kwState.profileId = "";
  }
  sel.style.display = list.length > 1 ? "" : "none";
}

function _kwRenderPacksList(elId, items, emptyText) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (!items || !items.length) {
    el.innerHTML = `<div class="kw-empty-list">${escapeHtml(emptyText)}</div>`;
    return;
  }
  el.innerHTML = items
    .map(
      (it) => `
      <div class="kw-pack-row">
        <div class="kw-pack-name">${escapeHtml(it.name)}</div>
        <div class="kw-pack-meta">${escapeHtml(it.is_dir ? "Carpeta" : "ZIP")} &middot; ${escapeHtml(it.size_str || "0 B")} &middot; ${escapeHtml(it.modified_str || "\u2014")}</div>
      </div>`
    )
    .join("");
}

function _kwSyncCardDatapackCount(folderName, enabledCnt, totalCnt) {
  document.querySelectorAll(".kw-world-card").forEach((c) => {
    if (c.dataset.folder === folderName) {
      const span = c.querySelector(".kw-dp-btn span");
      if (span) span.textContent = _kwDpLabel(enabledCnt, totalCnt);
    }
  });
  if (_kwState.data && Array.isArray(_kwState.data.worlds)) {
    const w = _kwState.data.worlds.find((x) => x.folder === folderName);
    if (w) {
      w.datapacks_count = totalCnt;
      w.datapacks_enabled_count = enabledCnt;
    }
  }
}

function _kwClearBackupNotice() {
  if (_kwState.backupNoticeTimer) {
    clearTimeout(_kwState.backupNoticeTimer);
    _kwState.backupNoticeTimer = null;
  }
  if (_kwState.backupInfo && _kwState.backupInfo.status !== "running") {
    _kwState.backupInfo = null;
  }
}

function _kwScheduleBackupNoticeClear(ms = 7000) {
  if (_kwState.backupNoticeTimer) {
    clearTimeout(_kwState.backupNoticeTimer);
    _kwState.backupNoticeTimer = null;
  }
  _kwState.backupNoticeTimer = setTimeout(() => {
    _kwState.backupNoticeTimer = null;
    if (_kwState.backupInfo && _kwState.backupInfo.status !== "running") {
      _kwState.backupInfo = null;
      _kwRenderBackupUI();
    }
  }, ms);
}


let _kwBkpReqSeq = 0;
let _kwBkpLastKey = "";

let _kwOpPending = false;
let _kwFocusBusy = false;
let _kwLastFocusCheck = 0;

function _kwRestoreDialog({ zipName, folderName, sizeStr, exists }) {
  return new Promise((resolve) => {
    let modal = document.getElementById("kw-restore-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "kw-restore-modal";
      modal.className = "modal-backdrop hidden";
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      document.body.appendChild(modal);
    }
    const sizeTxt = sizeStr ? ` (${escapeHtml(sizeStr)})` : "";
    const title = exists ? "El mundo ya existe" : "Restaurar respaldo";
    const msg = exists
      ? `Ya existe la carpeta <strong>saves/${escapeHtml(folderName)}/</strong>. &iquest;C&oacute;mo deseas restaurar <strong>${escapeHtml(zipName)}</strong>${sizeTxt}?`
      : `Se extraer&aacute; <strong>${escapeHtml(zipName)}</strong>${sizeTxt} dentro de <strong>saves/${escapeHtml(folderName)}/</strong>.`;

    modal.innerHTML = `
      <div class="kw-modal-card">
        <h3 class="kw-modal-title">${title}</h3>
        <p class="kw-modal-msg">${msg}</p>
        <div class="kw-modal-actions">
          <button type="button" class="btn-ghost-sm" data-act="cancel">Cancelar</button>
          ${
            exists
              ? `<button type="button" class="kw-btn-danger-xs" data-act="overwrite" style="padding:7px 12px;font-size:12.5px">Reemplazar actual</button>
                 <button type="button" class="btn-primary-sm" data-act="copy">Restaurar como copia</button>`
              : `<button type="button" class="btn-primary-sm" data-act="restore">Restaurar</button>`
          }
        </div>
      </div>
    `;
    modal.classList.remove("hidden");

    const cleanup = (val) => {
      modal.classList.add("hidden");
      document.removeEventListener("keydown", onKey);
      modal.onclick = null;
      resolve(val);
    };
    const onKey = (e) => {
      if (e.key === "Escape") cleanup(null);
    };
    document.addEventListener("keydown", onKey);
    modal.onclick = (e) => {
      if (e.target === modal) cleanup(null);
    };
    modal.querySelectorAll("[data-act]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const act = btn.dataset.act;
        cleanup(act === "cancel" ? null : act);
      });
    });
  });
}

function _kwShowTempError(errorText, worldFolder = "", keepNotice = true) {
  _kwClearBackupNotice();
  _kwState.backupInfo = {
    status: "error",
    op: "backup",
    keepNotice,
    source: _kwState.source,
    profile_id: _kwState.profileId,
    world_folder: worldFolder,
    error: errorText,
  };
  _kwRenderBackupUI();
  _kwScheduleBackupNoticeClear(6000);
}

async function _kwPromptRestoreBackup(zipName) {
  if (!zipName || _kwOpPending) return;
  if (_kwState.backupInfo && _kwState.backupInfo.status === "running") return;
  if (!state.api || typeof state.api.inspect_world_backup !== "function") return;

  _kwOpPending = true;
  _kwRenderBackupUI();
  let insp = null;
  try {
    insp = await state.api.inspect_world_backup(_kwState.source, _kwState.profileId, zipName);
  } catch (_err) {
    _kwOpPending = false;
    _kwShowTempError("No se pudo inspeccionar el respaldo .zip.", "", true);
    return;
  }
  _kwOpPending = false;
  _kwRenderBackupUI();

  if (!insp || !insp.ok) {
    _kwShowTempError((insp && insp.error) || "Respaldo no v\u00e1lido.", "", true);
    if (insp && insp.not_found) _kwLoadAllBackups();
    return;
  }

  const choice = await _kwRestoreDialog({
    zipName: insp.zip_name || zipName,
    folderName: insp.suggested_folder || "Mundo restaurado",
    sizeStr: insp.total_str || "",
    exists: Boolean(insp.exists),
  });
  if (!choice) return;

  _kwOpPending = true;
  _kwClearBackupNotice();
  _kwRenderBackupUI();
  try {
    const res = await state.api.start_world_restore(_kwState.source, _kwState.profileId, zipName, choice);
    _kwOpPending = false;
    if (!res || !res.ok) {
      _kwShowTempError((res && res.error) || "No se pudo iniciar la restauraci\u00f3n.", "", true);
      if (res && res.not_found) _kwLoadAllBackups();
      return;
    }
    _kwState.backupInfo = res.state || {
      status: "running",
      op: "restore",
      source: _kwState.source,
      profile_id: _kwState.profileId,
      world_folder: insp.suggested_folder,
      zip_name: zipName,
      percent: 0,
    };
    _kwRenderBackupUI();
    _kwStartBackupPolling();
  } catch (_err) {
    _kwOpPending = false;
    _kwShowTempError("Error iniciando la restauraci\u00f3n.", "", true);
  }
}

async function _kwPromptDeleteBackup(zipName) {
  if (!zipName || _kwOpPending) return;
  if (!state.api || typeof state.api.delete_world_backup !== "function") return;
  const ok = await _kwConfirmDialog({
    title: "Eliminar respaldo",
    message: `\u00bfEliminar permanentemente ${zipName} de backups/? Esta acci\u00f3n no se puede deshacer.`,
    confirmText: "Eliminar",
  });
  if (!ok) return;

  const res = await state.api.delete_world_backup(_kwState.source, _kwState.profileId, zipName);
  if (!res || !res.ok) {
    _kwShowTempError((res && res.error) || "No se pudo eliminar el respaldo.", "", true);
    if (res && res.not_found) _kwLoadAllBackups();
    return;
  }
  if (typeof _kwLoadAllBackups === "function") await _kwLoadAllBackups();
  if (_kwState.selectedWorld && typeof _kwSelectWorld === "function") {
    _kwSelectWorld(_kwState.selectedWorld, true);
  }
}

function _kwRenderBackupsTabStatus() {
  const runBtn = document.getElementById("kw-backups-run-btn");
  const sel = document.getElementById("kw-backup-world-select");
  const slot = document.getElementById("kw-backups-progress-slot");
  const worlds = (_kwState.data && _kwState.data.worlds) || [];
  const b = _kwState.backupInfo;
  const isRunning = Boolean(b && b.status === "running");
  const isRestore = Boolean(b && b.op === "restore");
  const lockUI = isRunning || _kwOpPending;

  if (runBtn) {
    runBtn.disabled = !worlds.length || lockUI;
    runBtn.textContent = isRunning && !isRestore ? "Respaldando..." : "Respaldar ahora";
  }
  if (sel) sel.disabled = !worlds.length || lockUI;
  document.querySelectorAll(".kw-bkp-act-restore, .kw-bkp-act-del").forEach((btn) => {
    btn.disabled = lockUI;
  });
  if (!slot) return;

  if (!b) {
    slot.innerHTML = "";
    return;
  }
  if (b.status === "running") {
    const verb = isRestore ? "Restaurando" : "Respaldando";
    const targetLbl = b.world_name || b.world_folder || "mundo";
    slot.innerHTML = `
      <div style="padding:10px 12px;border-radius:10px;background:rgba(124,92,255,0.12);border:1px solid rgba(124,92,255,0.35)">
        <div class="kw-backup-msg">
          <span>${verb} <strong>${escapeHtml(targetLbl)}</strong> (${escapeHtml(b.done_str || "0 B")} / ${escapeHtml(b.total_str || "0 B")}) &middot; ${b.percent || 0}%</span>
          <button id="kw-allbkp-cancel-btn" class="btn-ghost-xs" type="button">Cancelar</button>
        </div>
        <div class="kw-progress-bar"><div class="kw-progress-fill" style="width:${b.percent || 0}%"></div></div>
      </div>`;
    const cb = slot.querySelector("#kw-allbkp-cancel-btn");
    if (cb) cb.addEventListener("click", () => state.api.cancel_world_backup());
  } else if (b.status === "done") {
    const msg = isRestore
      ? `Mundo restaurado: ${escapeHtml(b.world_folder || "")} (desde ${escapeHtml(b.zip_name || "")})`
      : `Respaldo guardado: ${escapeHtml(b.zip_name || "")} (${escapeHtml(b.zip_size_str || "")})`;
    slot.innerHTML = `<div class="kw-backup-ok" style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:0"><span>${msg}</span><button id="kw-allbkp-dismiss-btn" class="btn-ghost-xs" type="button" title="Cerrar aviso">&times;</button></div>`;
    const db = slot.querySelector("#kw-allbkp-dismiss-btn");
    if (db) db.addEventListener("click", () => { _kwClearBackupNotice(); _kwRenderBackupUI(); });
  } else if (b.status === "error" || b.status === "cancelled") {
    slot.innerHTML = `<div class="kw-backup-err" style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:0"><span>${escapeHtml(b.error || "No se pudo completar la operaci\u00f3n.")}</span><button id="kw-allbkp-dismiss-btn" class="btn-ghost-xs" type="button" title="Cerrar aviso">&times;</button></div>`;
    const db = slot.querySelector("#kw-allbkp-dismiss-btn");
    if (db) db.addEventListener("click", () => { _kwClearBackupNotice(); _kwRenderBackupUI(); });
  } else {
    slot.innerHTML = "";
  }
}

async function _kwLoadAllBackups() {
  const reqSeq = ++_kwBkpReqSeq;
  const listEl = document.getElementById("kw-backups-all-list");
  const dirLbl = document.getElementById("kw-backups-dir-label");
  const sel = document.getElementById("kw-backup-world-select");
  const cntEl = document.getElementById("kw-cnt-backups");
  if (!listEl || !state.api || typeof state.api.list_all_backups !== "function") return;

  const worlds = (_kwState.data && _kwState.data.worlds) || [];
  if (sel) {
    const prevSel = sel.value;
    sel.innerHTML = worlds.length
      ? worlds.map((w) => `<option value="${escapeHtml(w.folder)}">${escapeHtml(w.name || w.folder)} (${escapeHtml(w.folder)})</option>`).join("")
      : `<option value="">Sin mundos en saves/</option>`;
    if (prevSel && worlds.some((w) => w.folder === prevSel)) {
      sel.value = prevSel;
    } else if (_kwState.selectedWorld && worlds.some((w) => w.folder === _kwState.selectedWorld)) {
      sel.value = _kwState.selectedWorld;
    }
  }
  _kwRenderBackupsTabStatus();

  const srcKey = `${_kwState.source}|${_kwState.profileId}`;
  if (srcKey !== _kwBkpLastKey || !listEl.children.length) {
    listEl.innerHTML = `<div class="kw-empty-list">Cargando respaldos...</div>`;
  }
  const res = await state.api.list_all_backups(_kwState.source, _kwState.profileId);
  if (reqSeq !== _kwBkpReqSeq) return;
  if (!res || !res.ok) {
    listEl.innerHTML = `<div class="kw-empty-list">${escapeHtml((res && res.error) || "No se pudieron leer los respaldos.")}</div>`;
    return;
  }
  _kwBkpLastKey = srcKey;
  if (dirLbl) dirLbl.textContent = res.backups_dir || "";
  if (cntEl) cntEl.textContent = String(res.count || 0);

  const items = res.items || [];
  if (!items.length) {
    listEl.innerHTML = `<div class="kw-empty-list">No hay respaldos .zip en <code>backups/</code> todav&iacute;a. Selecciona un mundo arriba y pulsa <strong>Respaldar ahora</strong>.</div>`;
    return;
  }
  const b = _kwState.backupInfo;
  const lockUI = Boolean((b && b.status === "running") || _kwOpPending);
  listEl.innerHTML = items
    .map(
      (it) => `
      <div class="kw-backups-row">
        <div class="kw-backups-row-main">
          <div class="kw-dp-name" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</div>
        </div>
        <div class="kw-backups-row-right">
          <div class="kw-backups-meta">${escapeHtml(it.created_str || "\u2014")} &middot; ${escapeHtml(it.size_str || "0 B")}</div>
          <div class="kw-backups-btns">
            <button type="button" class="kw-btn-accent-xs kw-bkp-act-restore" data-zip="${escapeHtml(it.name)}" ${lockUI ? "disabled" : ""}>Restaurar</button>
            <button type="button" class="kw-btn-danger-xs kw-bkp-act-del" data-zip="${escapeHtml(it.name)}" ${lockUI ? "disabled" : ""}>Eliminar</button>
          </div>
        </div>
      </div>`
    )
    .join("");

  listEl.querySelectorAll(".kw-bkp-act-restore").forEach((btn) => {
    btn.addEventListener("click", () => _kwPromptRestoreBackup(btn.dataset.zip || ""));
  });
  listEl.querySelectorAll(".kw-bkp-act-del").forEach((btn) => {
    btn.addEventListener("click", () => _kwPromptDeleteBackup(btn.dataset.zip || ""));
  });
}

function _kwRenderBackupUI() {
  const b = _kwState.backupInfo;
  const isRunning = Boolean(b && b.status === "running");
  const isRestore = Boolean(b && b.op === "restore");
  const lockUI = isRunning || _kwOpPending;
  const matchesSelected = Boolean(
    b &&
    b.world_folder === _kwState.selectedWorld &&
    b.source === _kwState.source &&
    (b.profile_id || "") === (_kwState.profileId || "")
  );

  const banner = document.getElementById("kw-global-backup-banner");
  if (banner) {
    const showGlobalErr = Boolean(b && b.status === "error" && b.keepNotice && _kwState.tab !== "backups");
    if (isRunning && ((!matchesSelected && _kwState.tab !== "backups") || (_kwState.tab !== "worlds" && _kwState.tab !== "backups"))) {
      const verb = isRestore ? "Restaurando" : "Respaldando";
      banner.classList.remove("hidden");
      banner.innerHTML = `
        <div class="kw-backup-msg">
          <span>${verb} <strong>${escapeHtml(b.world_name || b.world_folder)}</strong> (${escapeHtml(b.done_str || "0 B")} / ${escapeHtml(b.total_str || "0 B")}) &middot; ${b.percent || 0}%</span>
          <button id="kw-g-bkp-cancel" class="btn-ghost-xs" type="button">Cancelar</button>
        </div>
        <div class="kw-progress-bar"><div class="kw-progress-fill" style="width:${b.percent || 0}%"></div></div>
      `;
      const cb = banner.querySelector("#kw-g-bkp-cancel");
      if (cb) cb.addEventListener("click", () => state.api.cancel_world_backup());
    } else if (showGlobalErr) {
      banner.classList.remove("hidden");
      banner.innerHTML = `
        <div class="kw-backup-err" style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:0">
          <span>${escapeHtml(b.error || "La lista se actualiz\u00f3.")}</span>
          <button id="kw-g-bkp-dismiss" class="btn-ghost-xs" type="button" title="Cerrar aviso">&times;</button>
        </div>`;
      const gb = banner.querySelector("#kw-g-bkp-dismiss");
      if (gb) gb.addEventListener("click", () => { _kwClearBackupNotice(); _kwRenderBackupUI(); });
    } else {
      banner.classList.add("hidden");
    }
  }

  if (typeof _kwRenderBackupsTabStatus === "function") _kwRenderBackupsTabStatus();

  const slot = document.getElementById("kw-backup-slot");
  const res = _kwState.selectedDetail;
  if (!slot || !res) return;

  const bkpItems = Array.isArray(res.backups) ? res.backups : [];
  const listHtml = bkpItems.length
    ? `<div class="kw-backup-list">${bkpItems
        .map(
          (it) => `<div class="kw-backup-item">
            <span class="kw-backup-item-name" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</span>
            <div class="kw-backup-item-right">
              <span class="kw-backup-item-size">${escapeHtml(it.size_str)}</span>
              <button type="button" class="kw-btn-accent-xs kw-bkp-act-restore" data-zip="${escapeHtml(it.name)}" ${lockUI ? "disabled" : ""} title="Restaurar respaldo">Restaurar</button>
              <button type="button" class="kw-btn-danger-xs kw-bkp-x kw-bkp-act-del" data-zip="${escapeHtml(it.name)}" ${lockUI ? "disabled" : ""} title="Eliminar respaldo">&times;</button>
            </div>
          </div>`
        )
        .join("")}</div>`
    : `<div style="font-size:11.5px;color:var(--text-dim,#9aa0b4)">Sin respaldos .zip para este mundo todav&iacute;a.</div>`;

  let statusHtml = "";
  if (isRunning && matchesSelected) {
    statusHtml = `
      <div class="kw-progress-bar"><div class="kw-progress-fill" style="width:${b.percent || 0}%"></div></div>
      <div class="kw-backup-msg">
        <span>${escapeHtml(b.done_str || "0 B")} / ${escapeHtml(b.total_str || "0 B")} (${b.done_files || 0}/${b.total_files || 0} archivos) &middot; ${b.percent || 0}%</span>
        <button id="kw-bkp-cancel-btn" class="btn-ghost-xs" type="button">Cancelar</button>
      </div>
    `;
  } else if (matchesSelected && b.status === "done") {
    const doneMsg = isRestore
      ? `Mundo restaurado: ${escapeHtml(b.world_folder || "")}`
      : `Respaldo guardado: ${escapeHtml(b.zip_name || "")} (${escapeHtml(b.zip_size_str || "")})`;
    statusHtml = `<div class="kw-backup-ok" style="display:flex;align-items:center;justify-content:space-between;gap:8px"><span>${doneMsg}</span><button id="kw-bkp-dismiss-btn" class="btn-ghost-xs" type="button" title="Cerrar aviso">&times;</button></div>`;
  } else if (matchesSelected && (b.status === "error" || b.status === "cancelled")) {
    statusHtml = `<div class="kw-backup-err" style="display:flex;align-items:center;justify-content:space-between;gap:8px"><span>${escapeHtml(b.error || "No se pudo completar la operaci\u00f3n.")}</span><button id="kw-bkp-dismiss-btn" class="btn-ghost-xs" type="button" title="Cerrar aviso">&times;</button></div>`;
  }

  slot.innerHTML = `
    <div class="kw-backup-head">
      <div class="kw-stat-label">Respaldos (${res.backups_count || 0})</div>
      <div style="display:flex;gap:6px">
        <button id="kw-bkp-open-btn" class="btn-ghost-xs kw-open-btn" type="button">${_kwFolderSvg(12)}<span>backups/</span></button>
        <button id="kw-bkp-start-btn" class="btn-primary-sm kw-open-btn" type="button" ${lockUI ? "disabled" : ""}>${_kwArchiveSvg(13)}<span>${isRunning && matchesSelected ? (isRestore ? "Restaurando..." : "Respaldando...") : "Respaldar (.zip)"}</span></button>
      </div>
    </div>
    ${statusHtml}
    ${listHtml}
  `;

  const ob = slot.querySelector("#kw-bkp-open-btn");
  if (ob) ob.addEventListener("click", () => state.api.open_content_folder(_kwState.source, _kwState.profileId, "backups", ""));
  const sb = slot.querySelector("#kw-bkp-start-btn");
  if (sb && !lockUI) sb.addEventListener("click", () => _kwStartBackup(res.folder));
  const cb = slot.querySelector("#kw-bkp-cancel-btn");
  if (cb) cb.addEventListener("click", () => state.api.cancel_world_backup());
  const db = slot.querySelector("#kw-bkp-dismiss-btn");
  if (db) {
    db.addEventListener("click", () => {
      _kwClearBackupNotice();
      _kwRenderBackupUI();
    });
  }
  slot.querySelectorAll(".kw-bkp-act-restore").forEach((btn) => {
    btn.addEventListener("click", () => _kwPromptRestoreBackup(btn.dataset.zip || ""));
  });
  slot.querySelectorAll(".kw-bkp-act-del").forEach((btn) => {
    btn.addEventListener("click", () => _kwPromptDeleteBackup(btn.dataset.zip || ""));
  });
}

function _kwStartBackupPolling() {
  if (_kwState.backupPollTimer) return;
  _kwState.backupPollTimer = setInterval(async () => {
    if (!state.api || typeof state.api.poll_world_backup !== "function") return;
    try {
      const info = await state.api.poll_world_backup();
      if (!info) return;
      const prevStatus = _kwState.backupInfo ? _kwState.backupInfo.status : "idle";
      _kwState.backupInfo = info;
      _kwRenderBackupUI();

      if (info.status !== "running") {
        clearInterval(_kwState.backupPollTimer);
        _kwState.backupPollTimer = null;
        if (info.status === "done" || info.status === "cancelled") {
          _kwScheduleBackupNoticeClear(info.status === "done" ? 7000 : 4000);
        }
        if (prevStatus === "running" && info.status === "done") {
          if (typeof _kwLoadAllBackups === "function") _kwLoadAllBackups();
          if (info.op === "restore") {
            if (typeof _kwLoadOverview === "function") _kwLoadOverview();
          }
          if (info.world_folder === _kwState.selectedWorld) {
            _kwSelectWorld(info.world_folder, true);
          }
        }
      }
    } catch (_err) {}
  }, 250);
}

async function _kwStartBackup(folderName) {
  if (_kwOpPending || !folderName) return;
  if (_kwState.backupInfo && _kwState.backupInfo.status === "running") return;
  if (!state.api || typeof state.api.start_world_backup !== "function") return;

  _kwOpPending = true;
  _kwClearBackupNotice();
  _kwRenderBackupUI();

  let res = null;
  try {
    res = await state.api.start_world_backup(_kwState.source, _kwState.profileId, folderName);
  } catch (_err) {
    _kwOpPending = false;
    _kwShowTempError("Error iniciando el respaldo.", folderName, true);
    return;
  }
  _kwOpPending = false;

  if (!res || !res.ok) {
    const errMsg = (res && res.error) || "No se pudo iniciar el respaldo.";
    const missing = Boolean((res && res.not_found) || errMsg.includes("No se encontr"));
    _kwShowTempError(
      missing ? "La carpeta del mundo ya no existe en disco; se actualiz\u00f3 la lista." : errMsg,
      folderName,
      missing
    );
    if (missing && typeof _kwLoadOverview === "function") {
      _kwLoadOverview();
    }
    return;
  }
  _kwState.backupInfo = res.state || {
    status: "running",
    op: "backup",
    source: _kwState.source,
    profile_id: _kwState.profileId,
    world_folder: folderName,
    percent: 0,
  };
  _kwRenderBackupUI();
  _kwStartBackupPolling();
}

function _kwRenderWorldDetail(res) {
  _kwState.selectedDetail = res;
  const detailEl = document.getElementById("kw-world-detail");
  if (!detailEl || !res) return;

  const iconHtml = res.icon_data_url
    ? `<img class="kw-detail-icon" src="${res.icon_data_url}" alt="Icono" />`
    : `<div class="kw-detail-icon">${_kwPlaceholderIconSvg(32)}</div>`;
  const badges = [];
  if (res.version_name) badges.push(`<span class="kw-badge">${escapeHtml(res.version_name)}</span>`);
  if (res.game_mode) badges.push(`<span class="kw-badge">${escapeHtml(res.game_mode)}</span>`);

  const dpItems = Array.isArray(res.datapacks_items) ? res.datapacks_items : [];
  const dpCountLabel = _kwDpLabel(res.datapacks_enabled_count, res.datapacks_count);
  const dpRowsHtml = dpItems.length
    ? `<div class="kw-dp-list-rows">${dpItems
        .map(
          (d) => `
        <div class="kw-dp-row ${d.enabled ? "" : "is-disabled"}" data-dp-file="${escapeHtml(d.filename)}">
          <div class="kw-dp-info">
            <div class="kw-dp-name" title="${escapeHtml(d.filename)}">${escapeHtml(d.display_name || d.filename)}</div>
            <div class="kw-dp-meta">${escapeHtml(d.is_dir ? "Carpeta" : "ZIP")} &middot; ${escapeHtml(d.size_str || "0 B")} &middot; ${d.enabled ? "Activo" : "Desactivado"}</div>
          </div>
          <div class="kw-dp-actions">
            <label class="kw-mini-switch" title="${d.enabled ? "Desactivar datapack" : "Activar datapack"}">
              <input type="checkbox" class="kw-dp-toggle" data-dp-file="${escapeHtml(d.filename)}" ${d.enabled ? "checked" : ""} />
              <span class="kw-mini-track"></span>
            </label>
            <button class="kw-dp-del-btn" type="button" data-dp-file="${escapeHtml(d.filename)}" data-dp-label="${escapeHtml(d.display_name || d.filename)}" title="Eliminar datapack">${_kwTrashSvg(13)}</button>
          </div>
        </div>`
        )
        .join("")}</div>`
    : `<div style="font-size:12px;color:var(--text-dim,#9aa0b4);margin-top:6px">Sin datapacks instalados</div>`;

  detailEl.innerHTML = `
    <div class="kw-detail-top">
      ${iconHtml}
      <div style="min-width:0;flex:1">
        <h3 class="kw-detail-title">${escapeHtml(res.name || res.folder)}</h3>
        <div class="kw-detail-folder">${escapeHtml(res.folder)}</div>
        ${badges.length ? `<div class="kw-badges">${badges.join("")}</div>` : ""}
      </div>
    </div>
    <div class="kw-stats-grid">
      <div class="kw-stat-box">
        <div class="kw-stat-label">Fecha de creaci&oacute;n</div>
        <div class="kw-stat-val">${escapeHtml(res.created_str || "\u2014")}</div>
      </div>
      <div class="kw-stat-box">
        <div class="kw-stat-label">&Uacute;ltima vez jugado</div>
        <div class="kw-stat-val">${escapeHtml(res.last_played_str || "\u2014")}</div>
      </div>
      <div class="kw-stat-box">
        <div class="kw-stat-label">Tiempo jugado</div>
        <div class="kw-stat-val">${escapeHtml(res.play_time_str || "\u2014")}</div>
      </div>
      <div class="kw-stat-box">
        <div class="kw-stat-label">Peso del mundo</div>
        <div class="kw-stat-val">${escapeHtml(res.size_str || "\u2014")}</div>
      </div>
    </div>
    <div id="kw-backup-slot" class="kw-backup-box"></div>
    <div class="kw-dp-box">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
        <div class="kw-stat-label">${escapeHtml(dpCountLabel)}</div>
        <button id="kw-det-open-dp" class="btn-ghost-xs kw-open-btn" type="button">${_kwFolderSvg(12)}<span>datapacks/</span></button>
      </div>
      <div id="kw-dp-err" class="kw-backup-err" style="display:none"></div>
      ${dpRowsHtml}
    </div>
    <div class="kw-detail-actions">
      <button id="kw-det-open-world" class="btn-ghost-sm kw-open-btn" type="button">${_kwFolderSvg(14)}<span>Abrir carpeta del mundo</span></button>
    </div>
  `;

  _kwRenderBackupUI();

  const bw = detailEl.querySelector("#kw-det-open-world");
  if (bw) bw.addEventListener("click", () => state.api.open_content_folder(_kwState.source, _kwState.profileId, "world", res.folder));
  const bd = detailEl.querySelector("#kw-det-open-dp");
  if (bd) bd.addEventListener("click", () => state.api.open_content_folder(_kwState.source, _kwState.profileId, "datapacks", res.folder));

  const dpErrEl = detailEl.querySelector("#kw-dp-err");
  const showDpErr = (msg) => {
    if (!dpErrEl) return;
    dpErrEl.textContent = msg;
    dpErrEl.style.display = msg ? "block" : "none";
  };

  detailEl.querySelectorAll(".kw-dp-toggle").forEach((inp) => {
    inp.addEventListener("change", async (e) => {
      const fn = inp.dataset.dpFile;
      const want = Boolean(e.target.checked);
      inp.disabled = true;
      showDpErr("");
      try {
        const r = await state.api.toggle_datapack(_kwState.source, _kwState.profileId, res.folder, fn, want);
        if (!r || !r.ok) {
          inp.checked = !want;
          inp.disabled = false;
          showDpErr((r && r.error) || "No se pudo cambiar el estado del datapack.");
          return;
        }
        if (r.detail && r.detail.ok) {
          _kwSyncCardDatapackCount(res.folder, r.detail.datapacks_enabled_count, r.detail.datapacks_count);
          _kwRenderWorldDetail(r.detail);
        }
      } catch (_err) {
        inp.checked = !want;
        inp.disabled = false;
        showDpErr("Error comunicando con Python.");
      }
    });
  });

  detailEl.querySelectorAll(".kw-dp-del-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fn = btn.dataset.dpFile;
      const lbl = btn.dataset.dpLabel || fn;
      const ok = await _kwConfirmDialog({
        title: "Eliminar datapack",
        message: `\u00bfEliminar permanentemente "${lbl}" de datapacks/? Esta acci\u00f3n no env\u00eda el archivo a la papelera.`,
        confirmText: "Eliminar",
      });
      if (!ok) return;
      btn.disabled = true;
      showDpErr("");
      try {
        const r = await state.api.delete_datapack(_kwState.source, _kwState.profileId, res.folder, fn);
        if (!r || !r.ok) {
          btn.disabled = false;
          showDpErr((r && r.error) || "No se pudo eliminar el datapack.");
          return;
        }
        if (r.detail && r.detail.ok) {
          _kwSyncCardDatapackCount(res.folder, r.detail.datapacks_enabled_count, r.detail.datapacks_count);
          _kwRenderWorldDetail(r.detail);
        }
      } catch (_err) {
        btn.disabled = false;
        showDpErr("Error eliminando el datapack.");
      }
    });
  });
}

async function _kwSelectWorld(folderName, silent = false) {
  if (!silent && _kwState.backupInfo && _kwState.backupInfo.status !== "running" && !_kwState.backupInfo.keepNotice && _kwState.backupInfo.world_folder !== folderName) {
    _kwClearBackupNotice();
  }
  _kwState.selectedWorld = folderName;
  document.querySelectorAll(".kw-world-card").forEach((c) => {
    c.classList.toggle("selected", c.dataset.folder === folderName);
  });
  const detailEl = document.getElementById("kw-world-detail");
  if (!detailEl) return;
  if (!silent) {
    detailEl.innerHTML = `<div class="kw-empty-detail">Leyendo informaci&oacute;n de ${escapeHtml(folderName)}...</div>`;
  }
  try {
    const res = await state.api.get_world_detail(_kwState.source, _kwState.profileId, folderName);
    if (_kwState.selectedWorld !== folderName) return;
    if (!res || !res.ok) {
      const errMsg = (res && res.error) || "No se pudo leer el mundo.";
      const missing = Boolean((res && res.not_found) || errMsg.includes("No se encontr"));
      if (missing) {
        _kwShowTempError("La carpeta del mundo ya no existe en disco; se actualiz\u00f3 la lista.", folderName, true);
        if (typeof _kwLoadOverview === "function") _kwLoadOverview();
        return;
      }
      detailEl.innerHTML = `<div class="kw-empty-detail">${escapeHtml(errMsg)}</div>`;
      return;
    }
    _kwSyncCardDatapackCount(folderName, res.datapacks_enabled_count, res.datapacks_count);
    _kwRenderWorldDetail(res);
  } catch (_err) {
    if (!silent) detailEl.innerHTML = `<div class="kw-empty-detail">Error leyendo los datos del mundo.</div>`;
  }
}

let _kwReqSeq = 0;
async function _kwLoadOverview(forcedSource = "") {
  const reqSeq = ++_kwReqSeq;
  if (forcedSource === "minecraft" || forcedSource === "koda") {
    _kwState.source = forcedSource;
  }
  if (!state.api || typeof state.api.list_content_overview !== "function") return;
  const dirEl = document.getElementById("kw-dir-label");
  if (dirEl) dirEl.textContent = "Cargando...";
  try {
    const res = await state.api.list_content_overview(_kwState.source, _kwState.profileId);
    if (reqSeq !== _kwReqSeq) return;
    if (!res || !res.ok) {
      if (dirEl) dirEl.textContent = (res && res.error) || "Error leyendo carpeta.";
      return;
    }
    _kwState.data = res;
    _kwPopulateProfileSelect(res.sources);
    if (dirEl) dirEl.textContent = res.game_dir || "";

    const worlds = res.worlds || [];
    const shaders = res.shaders || [];
    const rps = res.resourcepacks || [];
    if (_kwState.backupInfo && _kwState.backupInfo.status !== "running" && !_kwState.backupInfo.keepNotice) {
      if (!worlds.some((w) => w.folder === _kwState.backupInfo.world_folder)) {
        _kwClearBackupNotice();
      }
    }

    const cw = document.getElementById("kw-cnt-worlds");
    const cs = document.getElementById("kw-cnt-shaders");
    const cr = document.getElementById("kw-cnt-rp");
    if (cw) cw.textContent = String(worlds.length);
    if (cs) cs.textContent = String(shaders.length);
    if (cr) cr.textContent = String(rps.length);
    if (typeof _kwLoadAllBackups === "function") _kwLoadAllBackups();

    const listEl = document.getElementById("kw-worlds-list");
    const detailEl = document.getElementById("kw-world-detail");
    if (listEl) {
      listEl.innerHTML = "";
      if (!worlds.length) {
        listEl.innerHTML = `<div class="kw-empty-list">No hay mundos en <code>saves/</code> todav&iacute;a.</div>`;
        if (detailEl) detailEl.innerHTML = `<div class="kw-empty-detail">Crea un mundo en el juego o abre la carpeta <code>saves/</code> para pegar uno.</div>`;
        _kwState.selectedWorld = "";
        _kwState.selectedDetail = null;
      } else {
        worlds.forEach((w) => {
          const card = document.createElement("div");
          card.className = "kw-world-card" + (w.folder === _kwState.selectedWorld ? " selected" : "");
          card.dataset.folder = w.folder;

          const iconHtml = w.icon_data_url
            ? `<img class="kw-world-icon" src="${w.icon_data_url}" alt="" />`
            : `<div class="kw-world-icon">${_kwPlaceholderIconSvg(22)}</div>`;
          const subBits = [w.folder];
          if (w.last_played_str && w.last_played_str !== "\u2014") subBits.push(w.last_played_str);
          if (w.version_name) subBits.push(w.version_name);
          const dpLbl = _kwDpLabel(w.datapacks_enabled_count, w.datapacks_count);

          card.innerHTML = `
            ${iconHtml}
            <div class="kw-world-meta">
              <div class="kw-world-name">${escapeHtml(w.name || w.folder)}</div>
              <div class="kw-world-sub">${escapeHtml(subBits.join(" \u00b7 "))}</div>
            </div>
            <div class="kw-world-actions">
              <button class="kw-dp-btn" type="button" title="Abrir carpeta datapacks/">${_kwFolderSvg(13)}<span>${escapeHtml(dpLbl)}</span></button>
              <button class="btn-ghost-xs" type="button" title="Abrir carpeta del mundo">${_kwFolderSvg(13)}</button>
            </div>
          `;
          const [dpBtn, wBtn] = card.querySelectorAll("button");
          dpBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            state.api.open_content_folder(_kwState.source, _kwState.profileId, "datapacks", w.folder);
          });
          wBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            state.api.open_content_folder(_kwState.source, _kwState.profileId, "world", w.folder);
          });
          card.addEventListener("click", () => _kwSelectWorld(w.folder));
          listEl.appendChild(card);
        });

        const keep = worlds.some((w) => w.folder === _kwState.selectedWorld)
          ? _kwState.selectedWorld
          : worlds[0].folder;
        _kwSelectWorld(keep);
      }
    }

    _kwRenderPacksList("kw-shaders-list", shaders, "No hay shaders en shaderpacks/. Usa el bot\u00f3n de arriba para abrir la carpeta.");
    _kwRenderPacksList("kw-rp-list", rps, "No hay paquetes de recursos en resourcepacks/. Usa el bot\u00f3n de arriba para abrir la carpeta.");

    if (typeof state.api.poll_world_backup === "function") {
      try {
        const bi = await state.api.poll_world_backup();
        if (bi && bi.status === "running") {
          _kwState.backupInfo = bi;
          _kwStartBackupPolling();
        }
      } catch (_err) {}
    }
  } catch (_err) {
    if (dirEl) dirEl.textContent = "Error al cargar Mundos y Packs.";
  }
}

function _kwHideWorldsView() {
  const navW = document.getElementById("nav-worlds");
  const viewW = document.getElementById("view-worlds");
  if (navW) navW.classList.remove("active");
  if (viewW) viewW.classList.remove("active");
}

function _kwShowWorldsView() {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  const navW = document.getElementById("nav-worlds");
  const viewW = document.getElementById("view-worlds");
  if (navW) navW.classList.add("active");
  if (viewW) viewW.classList.add("active");
  state.activeView = "worlds";
  if (typeof getEffectiveSource === "function") _kwState.source = getEffectiveSource();
  if (typeof renderSidebarInstanceCascade === "function") renderSidebarInstanceCascade(false);
  _kwClearBackupNotice();
  if (!_kwState.inited) {
    _kwState.inited = true;
    const prefSrc = (state.boot && state.boot.settings && state.boot.settings.profile_source) || "minecraft";
    _kwState.source = prefSrc === "koda" ? "koda" : "minecraft";
    _kwUpdateSrcButtons();
  }
  _kwLoadOverview();
  if (typeof scheduleSkinClearance === "function") scheduleSkinClearance();
}

function _kodaInitWorldsAndOldVersions() {
  const navW = document.getElementById("nav-worlds");
  if (!navW || navW.dataset.kwBound === "1") return;
  navW.dataset.kwBound = "1";

  navW.addEventListener("click", _kwShowWorldsView);
  ["nav-home", "nav-modpacks", "nav-settings"].forEach((id) => {
    const b = document.getElementById(id);
    if (b) b.addEventListener("click", _kwHideWorldsView);
  });
  ["nav-back-btn", "nav-fwd-btn"].forEach((id) => {
    const b = document.getElementById(id);
    if (b) {
      b.addEventListener("click", () => {
        setTimeout(() => {
          const otherActive = Array.from(document.querySelectorAll(".view.active")).some((v) => v.id !== "view-worlds");
          if (otherActive) _kwHideWorldsView();
        }, 0);
      });
    }
  });

  const mcBtn = document.getElementById("kw-src-mc");
  const kdBtn = document.getElementById("kw-src-koda");
  if (mcBtn) {
    mcBtn.addEventListener("click", async () => {
      _kwClearBackupNotice();
      _kwState.source = "minecraft";
      if (state.api && typeof state.api.set_profile_source === "function") {
        const sr = await state.api.set_profile_source("minecraft");
        if (sr && sr.ok) {
          state.boot = sr.state;
          if (typeof renderSourceToggle === "function") renderSourceToggle();
        }
      }
      _kwState.profileId = "";
      _kwState.selectedWorld = "";
      _kwState.selectedDetail = null;
      _kwUpdateSrcButtons();
      _kwLoadOverview();
    });
  }
  if (kdBtn) {
    kdBtn.addEventListener("click", async () => {
      _kwClearBackupNotice();
      _kwState.source = "koda";
      if (state.api && typeof state.api.set_profile_source === "function") {
        const sr = await state.api.set_profile_source("koda");
        if (sr && sr.ok) {
          state.boot = sr.state;
          if (typeof renderSourceToggle === "function") renderSourceToggle();
        }
      }
      _kwState.profileId = "";
      _kwState.selectedWorld = "";
      _kwState.selectedDetail = null;
      _kwUpdateSrcButtons();
      _kwLoadOverview();
    });
  }

  const sel = document.getElementById("kw-profile-select");
  if (sel) {
    sel.addEventListener("change", () => {
      _kwClearBackupNotice();
      _kwState.profileId = sel.value;
      _kwState.selectedWorld = "";
      _kwState.selectedDetail = null;
      _kwLoadOverview();
    });
  }
  const refBtn = document.getElementById("kw-refresh-btn");
  if (refBtn) {
    refBtn.addEventListener("click", () => {
      _kwClearBackupNotice();
      _kwLoadOverview();
    });
  }

  const tabW = document.getElementById("kw-tab-worlds");
  const tabS = document.getElementById("kw-tab-shaders");
  const tabR = document.getElementById("kw-tab-resourcepacks");
  if (tabW) tabW.addEventListener("click", () => { _kwSetTab("worlds"); _kwRenderBackupUI(); });
  if (tabS) tabS.addEventListener("click", () => { _kwSetTab("shaders"); _kwRenderBackupUI(); });
  if (tabR) tabR.addEventListener("click", () => { _kwSetTab("resourcepacks"); _kwRenderBackupUI(); });
  const tabB = document.getElementById("kw-tab-backups");
  if (tabB) tabB.addEventListener("click", () => { _kwSetTab("backups"); _kwRenderBackupUI(); });
  const bkpOpenBtn = document.getElementById("kw-backups-open-btn");
  if (bkpOpenBtn) bkpOpenBtn.addEventListener("click", () => state.api.open_content_folder(_kwState.source, _kwState.profileId, "backups", ""));
  const bkpRunBtn = document.getElementById("kw-backups-run-btn");
  if (bkpRunBtn) {
    bkpRunBtn.addEventListener("click", async () => {
      const sel = document.getElementById("kw-backup-world-select");
      const folder = sel ? sel.value : _kwState.selectedWorld;
      if (!folder) return;
      await _kwStartBackup(folder);
      _kwStartBackupPolling();
    });
  }

  const openAct = document.getElementById("kw-open-active-folder");
  if (openAct) {
    openAct.addEventListener("click", () => {
      const kind = _kwState.tab === "worlds" ? "saves" : (_kwState.tab === "backups" ? "backups" : _kwState.tab);
      state.api.open_content_folder(_kwState.source, _kwState.profileId, kind, "");
    });
  }
  const openSh = document.getElementById("kw-open-shaders-btn");
  if (openSh) openSh.addEventListener("click", () => state.api.open_content_folder(_kwState.source, _kwState.profileId, "shaders", ""));
  const openRp = document.getElementById("kw-open-rp-btn");
  if (openRp) openRp.addEventListener("click", () => state.api.open_content_folder(_kwState.source, _kwState.profileId, "resourcepacks", ""));

  const oldChk = document.getElementById("old-versions-check");
  if (oldChk && oldChk.dataset.kwBound !== "1") {
    oldChk.dataset.kwBound = "1";
    oldChk.addEventListener("change", async (e) => {
      if (!state.api || typeof state.api.update_settings !== "function") return;
      const res = await state.api.update_settings({ show_old_versions: Boolean(e.target.checked) });
      if (res && res.state) state.boot = res.state;
      else if (state.boot && state.boot.settings) state.boot.settings.show_old_versions = Boolean(e.target.checked);
    });
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", _kodaInitWorldsAndOldVersions);
} else {
  _kodaInitWorldsAndOldVersions();
}

async function _kwCheckExternalChangesOnFocus() {
  const vw = document.getElementById("view-worlds");
  if (!vw || !vw.classList.contains("active") || _kwFocusBusy || _kwOpPending) return;
  if (_kwState.backupInfo && _kwState.backupInfo.status === "running") return;
  if (!state.api || typeof state.api.list_content_overview !== "function") return;
  const now = Date.now();
  if (now - _kwLastFocusCheck < 2000) return;
  _kwLastFocusCheck = now;
  _kwFocusBusy = true;
  try {
    const res = await state.api.list_content_overview(_kwState.source, _kwState.profileId);
    if (!res || !res.ok || !vw.classList.contains("active")) return;
    const prevWorlds = ((_kwState.data && _kwState.data.worlds) || []).map((w) => w.folder).sort().join("\n");
    const nextWorlds = (res.worlds || []).map((w) => w.folder).sort().join("\n");
    const prevSh = ((_kwState.data && _kwState.data.shaders) || []).length;
    const prevRp = ((_kwState.data && _kwState.data.resourcepacks) || []).length;
    const changed =
      prevWorlds !== nextWorlds ||
      prevSh !== (res.shaders || []).length ||
      prevRp !== (res.resourcepacks || []).length;
    if (changed && typeof _kwLoadOverview === "function") {
      await _kwLoadOverview();
    } else if (_kwState.tab === "backups" && typeof _kwLoadAllBackups === "function") {
      await _kwLoadAllBackups();
    }
  } catch (_err) {
  } finally {
    _kwFocusBusy = false;
  }
}

window.addEventListener("focus", () => {
  _kwCheckExternalChangesOnFocus();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) _kwCheckExternalChangesOnFocus();
});

/* === Acceso rapido Jugar + Favorito + Ultimos 3 usados === */
const _qpState = {
  armed: { minecraft: "", koda: "" },
  menuOpen: false,
  lastSig: "",
  lastSrc: "",
};

function _qpStarSvg(size = 13, filled = false) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="${filled ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><polygon points="12 2.5 14.95 8.48 21.55 9.44 16.77 14.09 17.9 20.66 12 17.56 6.1 20.66 7.23 14.09 2.45 9.44 9.05 8.48 12 2.5"/></svg>`;
}

function _qpCaretSvg() {
  return '<svg viewBox="0 0 20 20" width="13" height="13" fill="currentColor"><path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 0 1 1.06.02L10 11.08l3.71-3.85a.75.75 0 1 1 1.08 1.04l-4.25 4.4a.75.75 0 0 1-1.08 0l-4.25-4.4a.75.75 0 0 1 .02-1.06z" clip-rule="evenodd"/></svg>';
}

function _qpNormSource(src) {
  return String(src || "").toLowerCase() === "minecraft" ? "minecraft" : "koda";
}

function _qpGetFavId(src) {
  const s = _qpNormSource(src);
  const favs = state.boot && state.boot.settings && state.boot.settings.favorite_profiles;
  return favs && typeof favs[s] === "string" ? favs[s] : "";
}

function _qpGetRecentIds(src) {
  const s = _qpNormSource(src);
  const rec = state.boot && state.boot.settings && state.boot.settings.recent_profiles;
  return rec && Array.isArray(rec[s]) ? rec[s].filter((x) => typeof x === "string" && x) : [];
}

function _qpCollectItems(src) {
  const b = state.boot;
  if (!b) return [];
  const s = _qpNormSource(src);
  if (s === "minecraft") {
    const profs = (b.mc && b.mc.profiles) || [];
    return profs.map((p) => {
      const isBad = p.status === "missing_version" || p.status === "missing_parent";
      const isMod = p.status === "ready_modded";
      const meta = isMod
        ? `Fabric \u00b7 ${p.inherits_from || ""}`
        : p.status === "ready_vanilla" || p.status === "downloadable"
          ? `Vanilla \u00b7 ${p.version_id || ""}`
          : p.status === "dynamic"
            ? "Versi\u00f3n din\u00e1mica"
            : (p.notes || "No disponible");
      return {
        id: String(p.raw_id || ""),
        name: String(p.name || p.raw_id || "Perfil"),
        meta: String(meta),
        bad: isBad,
        badReason: String(p.notes || "Versi\u00f3n no disponible"),
      };
    });
  }
  const profs = b.koda_profiles || [];
  return profs.map((p) => {
    const ldr = typeof getKodaLoaderInfo === "function" ? getKodaLoaderInfo(p.id) : { loader: "vanilla" };
    const isFabric = ldr && ldr.loader === "fabric";
    const meta = isFabric
      ? `Fabric \u00b7 ${p.version || ""}`
      : `Vanilla \u00b7 ${p.version || "Aislada"}`;
    return {
      id: String(p.id || ""),
      name: String(p.name || p.id || "Instancia"),
      meta: String(meta),
      bad: false,
      badReason: "",
    };
  });
}

function _qpResolveViewData(src) {
  const s = _qpNormSource(src);
  const items = _qpCollectItems(s);
  if (!items.length) return null;
  const byId = new Map(items.map((it) => [it.id, it]));

  const favId = _qpGetFavId(s);
  const recentIds = _qpGetRecentIds(s).filter((id) => byId.has(id));
  const activeProf =
    s === "minecraft"
      ? (typeof getSelectedMcProfile === "function" ? getSelectedMcProfile() : null)
      : (state.boot && state.boot.selected_koda_profile) || null;
  const activeId = activeProf ? String(s === "minecraft" ? activeProf.raw_id || "" : activeProf.id || "") : "";

  let armedId = _qpState.armed[s] || "";
  if (!byId.has(armedId)) {
    armedId = "";
    _qpState.armed[s] = "";
  }

  let targetId = "";
  if (armedId) targetId = armedId;
  else if (favId && byId.has(favId)) targetId = favId;
  else if (recentIds.length) targetId = recentIds[0];
  else if (activeId && byId.has(activeId)) targetId = activeId;
  else targetId = items[0].id;

  const target = byId.get(targetId) || items[0];

  const ddIds = [];
  const pushUnique = (id) => {
    if (id && byId.has(id) && !ddIds.includes(id) && ddIds.length < 3) ddIds.push(id);
  };
  recentIds.forEach(pushUnique);
  const hasRecents = ddIds.length > 0;
  pushUnique(favId);
  pushUnique(target.id);
  pushUnique(activeId);
  items.forEach((it) => pushUnique(it.id));

  return {
    source: s,
    target,
    isFav: Boolean(favId && target.id === favId),
    favId: byId.has(favId) ? favId : "",
    ddItems: ddIds.map((id) => byId.get(id)),
    ddLabel: hasRecents ? "\u00daltimos 3 usados" : "Perfiles r\u00e1pidos",
    totalCount: items.length,
  };
}

function _qpCloseMenu() {
  _qpState.menuOpen = false;
  const menu = document.getElementById("qp-dd-menu");
  const btn = document.getElementById("qp-dd-btn");
  if (menu) menu.classList.add("hidden");
  if (btn) {
    btn.classList.remove("is-open");
    btn.setAttribute("aria-expanded", "false");
  }
}

async function toggleFavoriteProfile(source, profileId) {
  if (!state.api || typeof state.api.set_favorite_profile !== "function") return;
  const s = _qpNormSource(source);
  const pid = String(profileId || "").trim();
  const nextId = _qpGetFavId(s) === pid ? "" : pid;
  try {
    const res = await state.api.set_favorite_profile(s, nextId);
    if (!res || !res.ok) return;
    _qpState.armed[s] = nextId;
    state.boot = res.state;
    if (typeof renderAll === "function") renderAll();
    else renderQuickPlay();
  } catch (_err) {}
}

function renderQuickPlay() {
  const card = document.getElementById("quick-play-card");
  if (!card) return;
  const activeAcct = state.boot && state.boot.active_account;
  const SKIN_WIDE_MIN_WIDTH = 1520;
  const canShowHere = state.activeView === "home" || window.innerWidth >= SKIN_WIDE_MIN_WIDTH;
  if (!activeAcct || !canShowHere) {
    card.classList.add("hidden");
    _qpCloseMenu();
    return;
  }

  const src = typeof getEffectiveSource === "function" ? _qpNormSource(getEffectiveSource()) : "minecraft";
  const data = _qpResolveViewData(src);
  if (!data) {
    card.classList.add("hidden");
    _qpCloseMenu();
    _qpState.lastSig = "";
    return;
  }

  if (_qpState.lastSrc && _qpState.lastSrc !== src) {
    _qpState.menuOpen = false;
  }
  _qpState.lastSrc = src;

  card.classList.remove("hidden");
  const busy = Boolean(launchClickPending || (typeof isLaunchBusy === "function" && isLaunchBusy()));
  const lSt = (state.boot && state.boot.launch && state.boot.launch.status) || "";
  const playLabel = !busy ? "Jugar" : lSt === "running" ? "En juego" : "Iniciando...";
  const showDd = data.ddItems.length > 1;
  const sig = JSON.stringify({
    src,
    tid: data.target.id,
    tname: data.target.name,
    tmeta: data.target.meta,
    bad: data.target.bad,
    fav: data.isFav,
    favId: data.favId,
    dd: data.ddItems.map((x) => [x.id, x.name, x.meta]),
    lbl: data.ddLabel,
    busy,
    pl: playLabel,
    open: _qpState.menuOpen,
  });

  if (sig === _qpState.lastSig) return;
  _qpState.lastSig = sig;

  const metaCls = data.target.bad ? "qp-prof-meta err" : "qp-prof-meta";
  const playTitle = data.target.bad
    ? data.target.badReason
    : `Jugar ${data.target.name} (${src === "minecraft" ? ".minecraft" : "KodaLauncher"})`;

  card.innerHTML = `
    <div class="qp-head">
      <div class="qp-name-row">
        <button id="qp-fav-btn" type="button" class="qp-fav-btn${data.isFav ? " is-fav" : ""}" title="${data.isFav ? "Quitar favorito" : "Fijar como favorito"}">${_qpStarSvg(13, data.isFav)}</button>
        <span class="qp-prof-name" title="${escapeHtml(data.target.name)}">${escapeHtml(data.target.name)}</span>
      </div>
      <div class="${metaCls}" title="${escapeHtml(data.target.meta)}">${escapeHtml(data.target.meta)}</div>
    </div>
    <div class="qp-actions">
      <button id="qp-play-btn" type="button" class="qp-play-btn" data-bad="${data.target.bad ? "1" : "0"}" title="${escapeHtml(playTitle)}" ${busy || data.target.bad ? "disabled" : ""}>
        ${typeof playIconSvg === "function" ? playIconSvg() : ""}
        <span id="qp-play-label">${escapeHtml(playLabel)}</span>
      </button>
      ${
        showDd
          ? `<button id="qp-dd-btn" type="button" class="qp-dd-btn${_qpState.menuOpen ? " is-open" : ""}" title="\u00daltimos 3 perfiles usados" aria-haspopup="menu" aria-expanded="${_qpState.menuOpen ? "true" : "false"}">${_qpCaretSvg()}</button>`
          : ""
      }
    </div>
    ${
      showDd
        ? `<div id="qp-dd-menu" class="qp-dd-menu${_qpState.menuOpen ? "" : " hidden"}" role="menu">
             <div class="qp-dd-label">${escapeHtml(data.ddLabel)}</div>
             ${data.ddItems
               .map((it) => {
                 const isSel = it.id === data.target.id;
                 const isF = Boolean(data.favId && it.id === data.favId);
                 return `<button type="button" class="qp-dd-item${isSel ? " is-selected" : ""}" data-pid="${escapeHtml(it.id)}" role="menuitem">
                   <div class="qp-dd-item-txt">
                     <span class="qp-dd-item-name" title="${escapeHtml(it.name)}">${escapeHtml(it.name)}</span>
                     <span class="qp-dd-item-meta">${escapeHtml(it.meta)}</span>
                   </div>
                   ${isF ? '<span class="qp-dd-star" title="Favorito">\u2605</span>' : ""}
                   ${isSel ? '<span class="qp-dd-check" title="Seleccionado">\u2713</span>' : ""}
                 </button>`;
               })
               .join("")}
           </div>`
        : ""
    }
  `;

  const favBtn = card.querySelector("#qp-fav-btn");
  if (favBtn) {
    favBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleFavoriteProfile(src, data.target.id);
    });
  }

  const playBtn = card.querySelector("#qp-play-btn");
  if (playBtn) {
    playBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      _qpCloseMenu();
      launchProfileDirect(src, data.target.id);
    });
  }

  const ddBtn = card.querySelector("#qp-dd-btn");
  const ddMenu = card.querySelector("#qp-dd-menu");
  if (ddBtn && ddMenu) {
    ddBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      _qpState.menuOpen = !_qpState.menuOpen;
      ddMenu.classList.toggle("hidden", !_qpState.menuOpen);
      ddBtn.classList.toggle("is-open", _qpState.menuOpen);
      ddBtn.setAttribute("aria-expanded", _qpState.menuOpen ? "true" : "false");
    });
    ddMenu.addEventListener("click", (e) => e.stopPropagation());
    ddMenu.querySelectorAll(".qp-dd-item").forEach((itemBtn) => {
      itemBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const pid = itemBtn.dataset.pid || "";
        _qpState.armed[src] = pid;
        _qpState.menuOpen = false;
        _qpState.lastSig = "";
        renderQuickPlay();
      });
    });
  }
}

document.addEventListener("click", (e) => {
  if (!_qpState.menuOpen) return;
  const card = document.getElementById("quick-play-card");
  if (!card || !card.contains(e.target)) {
    _qpCloseMenu();
    _qpState.lastSig = "";
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && _qpState.menuOpen) {
    _qpCloseMenu();
    _qpState.lastSig = "";
  }
});

let _qpResizeTimer = null;
window.addEventListener("resize", () => {
  if (_qpResizeTimer) clearTimeout(_qpResizeTimer);
  _qpResizeTimer = setTimeout(() => {
    renderQuickPlay();
  }, 120);
});


function _kodaBindLanguageButtons() {
  ["auto", "en", "es"].forEach((code) => {
    const btn = $(`lang-${code}`);
    if (!btn || btn.dataset.i18nBound === "1") return;
    btn.dataset.i18nBound = "1";
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      state.preferredLanguage = code;
      if (state.boot && state.boot.settings) state.boot.settings.language = code;
      applyI18n();
      try {
        const res = await state.api.update_settings({ language: code });
        if (res && res.ok && res.state) {
          state.boot = res.state;
          if (!state.boot.settings) state.boot.settings = {};
          if (!state.boot.settings.language) state.boot.settings.language = code;
        }
      } catch (_err) {}
      renderAll();
      applyI18n();
    });
  });
}
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", _kodaBindLanguageButtons);
} else {
  _kodaBindLanguageButtons();
}

Object.assign(I18N.en, {
  koda_instances: "KodaLauncher Instances",
  no_koda_instances: "You don't have any KodaLauncher instances yet.",
  create_profile: "+ Create profile",
  create_first_instance: "+ Create first instance",
  settings_heading: "Settings",
  perf_display: "Performance & display",
  perf_display_desc: "Applied globally to all profiles (.minecraft and KodaLauncher).",
  ram_label: "Memory (RAM)",
  res_label: "Resolution (1.13+)",
  ms_accounts: "Microsoft Accounts",
  ms_oauth_desc: "Official sign-in via OAuth 2.0 Device Code.",
  add_account: "Add account",
  no_ms_accounts: "No Microsoft accounts connected yet.",
  account_active: "Active",
  account_use: "Use",
  account_remove: "Remove",
  manage_accounts: "Manage accounts...",
  ms_login_title: "Sign in with Microsoft",
  ms_enter_code: "Enter this code at",
  copy_code: "Copy code",
  open_browser: "Open browser",
  cancel: "Cancel",
  // System
  sys_and_java: "System & Java",
  no_std_mc: "Standard .minecraft folder not found.",
  open_mc_folder: "Open .minecraft",
  detected_javas: "Detected Java runtimes",
  // Launcher
  accent_color_label: "Accent color",
  custom_color_btn: "Custom",
  head_3d_label: "3D Head",
  head_3d_desc: "Interactive avatar below the account selector.",
  size_label: "Size",
  reset_btn: "Reset",
  catalog_label: "Catalog",
  catalog_desc: "Show snapshots and preview versions in KodaLauncher.",
  old_versions_label: "Old versions (Beta / Alpha)",
  old_versions_desc: "Show historical versions (old_beta and old_alpha) when creating or editing .minecraft profiles.",
  modrinth_appdata_label: "Modrinth in .minecraft (AppData)",
  modrinth_appdata_desc: "Disabled by default to protect your external profiles. Enable at your own risk.",
  // Worlds & Backups
  worlds_heading: "Worlds & Packs",
  refresh: "Refresh",
  backups: "Backups",
  backups_zip: "Backups (.zip)",
  backup_zip_btn: "Back up (.zip)",
  backup_now_btn: "Back up now",
  restore_btn: "Restore",
  delete_btn: "Delete",
  open_saves_folder: "Open saves folder",
  open_backups_folder: "Open backups folder",
  open_world_folder: "Open world folder",
  no_worlds_yet: "No worlds in saves/ yet.",
  create_world_hint: "Create a world in-game or open the saves/ folder to paste one.",
  no_datapacks: "No datapacks installed",
  rp_drop_hint: "Drag your .zip texture packs or folders here.",
  world_exists_title: "World already exists",
  replace_current_btn: "Replace current",
  restore_as_copy_btn: "Restore as copy",
  created_date: "Created",
  last_played: "Last played",
  time_played: "Time played",
  world_size: "World size",
  gm_survival: "Survival",
  gm_creative: "Creative",
  gm_spectator: "Spectator",
  // Home (.minecraft empty)
  mc_profiles_heading: ".minecraft Profiles",
  rescan: "Rescan",
  mc_empty_desc: "You can create a clean .minecraft folder with the basic structure (versions/, saves/, resourcepacks/, and launcher_profiles.json) or rescan if you just moved it.",
  create_mc_folder: "Create .minecraft folder",
  open_appdata: "Open AppData",
  // Modpacks
  browse_modpacks: "Browse Modpacks",
  browse_modpacks_desc: "Discover Modrinth modpacks by version, loader, and category.",
  search_btn: "Search",
  mc_version_label: "Minecraft version",
  sort_by_label: "Sort by",
  filter_all_f: "All",
  sort_most_downloaded: "Most downloaded",
  cat_adventure: "Adventure",
  cat_challenging: "Challenging",
  cat_combat: "Combat",
  cat_lightweight: "Lightweight",
  cat_magic: "Magic",
  cat_multiplayer: "Multiplayer",
  cat_optimization: "Optimization",
  cat_quests: "Quests",
  cat_technology: "Technology",
  // Instance view
  back_to_home: "Back to Home",
  back_to_home_arrow: "\u2190 Back to Home",
  play_btn: "Play",
  play_btn_arrow: "\u25b6 Play",
  edit_btn: "Edit",
  folder_btn: "Folder",
  content_tab: "Content",
  browse_modrinth: "Browse Modrinth",
  open_folder: "Open folder",
  col_name: "Name",
  col_version_status: "Version / status",
  col_category: "Category",
  instance_no_files_prefix: "This instance doesn't have any files in",
  modrinth_locked_title: "Modrinth locked in .minecraft",
  modrinth_locked_desc: "For security reasons, Modrinth content cannot be managed in AppData's .minecraft. Enable the option in Settings or use an isolated KodaLauncher instance.",
  switch_to_koda: "Switch to KodaLauncher",
  go_to_settings: "Go to Settings",
  // Create instance modal
  create_koda_instance_title: "Create KodaLauncher instance",
  profile_name_label: "Profile name",
  load_catalog_btn: "Load catalog",
  custom_ram_label: "Custom RAM",
  create_btn: "Create",
  // Home (.minecraft profiles & Quick Play)
  mc_shared_warn: "If you use multiple modded profiles in the same .minecraft folder, conflicts may occur when switching versions.",
  latest_snapshot: "Latest Snapshot",
  latest_release: "Latest Release",
  official_dynamic_ver: "Official dynamic version",
  quick_profiles: "Quick profiles",
  quick_profiles_upper: "QUICK PROFILES",
});

Object.assign(I18N.es, {
  koda_instances: "Instancias KodaLauncher",
  no_koda_instances: "A\u00fan no tienes instancias propias en KodaLauncher.",
  create_profile: "+ Crear perfil",
  create_first_instance: "+ Crear primera instancia",
  settings_heading: "Configuraci\u00f3n",
  perf_display: "Rendimiento y pantalla",
  perf_display_desc: "Se aplica globalmente a todos los perfiles (.minecraft y KodaLauncher).",
  ram_label: "Memoria RAM",
  res_label: "Resoluci\u00f3n (1.13+)",
  ms_accounts: "Cuentas Microsoft",
  ms_oauth_desc: "Inicio de sesi\u00f3n oficial v\u00eda OAuth 2.0 Device Code.",
  add_account: "Agregar cuenta",
  no_ms_accounts: "No hay cuentas Microsoft conectadas todav\u00eda.",
  account_active: "Activa",
  account_use: "Usar",
  account_remove: "Quitar",
  manage_accounts: "Administrar cuentas...",
  ms_login_title: "Iniciar sesi\u00f3n con Microsoft",
  ms_enter_code: "Ingresa este c\u00f3digo en",
  copy_code: "Copiar c\u00f3digo",
  open_browser: "Abrir navegador",
  cancel: "Cancelar",
  // System
  sys_and_java: "Sistema y Java",
  no_std_mc: "No se encontr\u00f3 carpeta .minecraft est\u00e1ndar.",
  open_mc_folder: "Abrir .minecraft",
  detected_javas: "Runtimes Java detectados",
  // Launcher
  accent_color_label: "Color de acento",
  custom_color_btn: "Libre",
  head_3d_label: "Cabeza 3D",
  head_3d_desc: "Avatar interactivo debajo del selector de cuenta.",
  size_label: "Tama\u00f1o",
  reset_btn: "Restablecer",
  catalog_label: "Cat\u00e1logo",
  catalog_desc: "Mostrar snapshots y versiones de prueba en KodaLauncher.",
  old_versions_label: "Versiones antiguas (Beta / Alpha)",
  old_versions_desc: "Muestra versiones hist\u00f3ricas (old_beta y old_alpha) al crear o editar perfiles de .minecraft.",
  modrinth_appdata_label: "Modrinth en .minecraft (AppData)",
  modrinth_appdata_desc: "Desactivado por defecto para proteger tus perfiles externos. Solo act\u00edvalo bajo tu responsabilidad.",
  // Worlds & Backups
  worlds_heading: "Mundos y Packs",
  refresh: "Actualizar",
  backups: "Respaldos",
  backups_zip: "Respaldos (.zip)",
  backup_zip_btn: "Respaldar (.zip)",
  backup_now_btn: "Respaldar ahora",
  restore_btn: "Restaurar",
  delete_btn: "Eliminar",
  open_saves_folder: "Abrir carpeta saves",
  open_backups_folder: "Abrir carpeta backups",
  open_world_folder: "Abrir carpeta del mundo",
  no_worlds_yet: "No hay mundos en saves/ todav\u00eda.",
  create_world_hint: "Crea un mundo en el juego o abre la carpeta saves/ para pegar uno.",
  no_datapacks: "Sin datapacks instalados",
  rp_drop_hint: "Arrastra tus paquetes de texturas .zip o carpetas aqu\u00ed.",
  world_exists_title: "El mundo ya existe",
  replace_current_btn: "Reemplazar actual",
  restore_as_copy_btn: "Restaurar como copia",
  created_date: "Fecha de creaci\u00f3n",
  last_played: "\u00daltima vez jugado",
  time_played: "Tiempo jugado",
  world_size: "Peso del mundo",
  gm_survival: "Supervivencia",
  gm_creative: "Creativo",
  gm_spectator: "Espectador",
  // Home (.minecraft empty)
  mc_profiles_heading: "Perfiles de .minecraft",
  rescan: "Re-escanear",
  mc_empty_desc: "Puedes crear una carpeta .minecraft limpia con la estructura b\u00e1sica (versions/, saves/, resourcepacks/ y launcher_profiles.json) o re-escanear si acabas de moverla.",
  create_mc_folder: "Crear carpeta .minecraft",
  open_appdata: "Abrir AppData",
  // Modpacks
  browse_modpacks: "Explorar Modpacks",
  browse_modpacks_desc: "Descubre modpacks de Modrinth por versi\u00f3n, loader y categor\u00eda.",
  search_btn: "Buscar",
  mc_version_label: "Versi\u00f3n de Minecraft",
  sort_by_label: "Ordenar por",
  filter_all_f: "Todas",
  sort_most_downloaded: "M\u00e1s descargados",
  cat_adventure: "Aventura",
  cat_challenging: "Desafiante",
  cat_combat: "Combate",
  cat_lightweight: "Ligero",
  cat_magic: "Magia",
  cat_multiplayer: "Multijugador",
  cat_optimization: "Optimizaci\u00f3n",
  cat_quests: "Misiones",
  cat_technology: "Tecnolog\u00eda",
  // Instance view
  back_to_home: "Volver a Inicio",
  back_to_home_arrow: "\u2190 Volver a Inicio",
  play_btn: "Jugar",
  play_btn_arrow: "\u25b6 Jugar",
  edit_btn: "Editar",
  folder_btn: "Carpeta",
  content_tab: "Contenido",
  browse_modrinth: "Explorar Modrinth",
  open_folder: "Abrir carpeta",
  col_name: "Nombre",
  col_version_status: "Versi\u00f3n / estado",
  col_category: "Categor\u00eda",
  instance_no_files_prefix: "Esta instancia a\u00fan no tiene archivos en",
  modrinth_locked_title: "Modrinth bloqueado en .minecraft",
  modrinth_locked_desc: "Por razones de seguridad no es posible gestionar contenido de Modrinth en .minecraft de AppData. Activa la opci\u00f3n en Configuraci\u00f3n o usa una instancia aislada de KodaLauncher.",
  switch_to_koda: "Cambiar a KodaLauncher",
  go_to_settings: "Ir a Configuraci\u00f3n",
  // Create instance modal
  create_koda_instance_title: "Crear instancia KodaLauncher",
  profile_name_label: "Nombre del perfil",
  load_catalog_btn: "Cargar cat\u00e1logo",
  custom_ram_label: "RAM personalizada",
  create_btn: "Crear",
  // Home (.minecraft profiles & Quick Play)
  mc_shared_warn: "Si usas varios perfiles con mods en la misma carpeta .minecraft pueden ocurrir conflictos al cambiar de versi\u00f3n.",
  latest_snapshot: "\u00daltima Snapshot",
  latest_release: "\u00daltima versi\u00f3n (Release)",
  official_dynamic_ver: "Versi\u00f3n din\u00e1mica oficial",
  quick_profiles: "Perfiles r\u00e1pidos",
  quick_profiles_upper: "PERFILES R\u00c1PIDOS",
});

const _kodaExtraEsToEn = {
  "Todos": "All",
  "Personalizado": "Custom",
  "Descubre modpacks de Modrinth por versi\u00f3n, loader y categor\u00eda": "Discover Modrinth modpacks by version, loader, and category",
  "Sin respaldos todav\u00eda.": "No backups yet.",
  "Sin backups todav\u00eda.": "No backups yet.",
  "Sin datapacks instalados.": "No datapacks installed.",
  "Respaldar": "Back up",
  "Refrescar": "Refresh",
  "NOMBRE": "NAME",
  "VERSI\u00d3N": "VERSION",
  "Versi\u00f3n": "Version",
  "VERSI\u00d3N / ESTADO": "VERSION / STATUS",
  "Versi\u00f3n / Estado": "Version / Status",
  "CATEGOR\u00cdA": "CATEGORY",
  "Esta instancia a\u00fan no tiene archivos en mods/.": "This instance doesn't have any files in mods/.",
  "Mostrar snapshots y versiones de prueba en listas nuevas.": "Show snapshots and preview versions in new lists.",
  "Muestra versiones hist\u00f3ricas Beta y Alpha al crear o editar perfiles de .minecraft.": "Show historical Beta and Alpha versions when creating or editing .minecraft profiles.",
  "Ya existe la carpeta": "Folder already exists:",
  ". \u00bfC\u00f3mo deseas restaurar": ". How would you like to restore",
  "Administrar cuentas": "Manage accounts",
  "Listo para conectar la b\u00fasqueda e instalaci\u00f3n de": "Ready to connect search and installation for",
  "desde Modrinth para esta instancia (con selector de mundo).": "from Modrinth for this instance (with world selector).",
  "desde Modrinth para esta instancia.": "from Modrinth for this instance.",
  "desde Modrinth para esta instancia": "from Modrinth for this instance",
  "solo lectura": "read-only",
  "Fijar como favorito en Jugar r\u00e1pido": "Pin as favorite in Quick Play",
  "Fijar como favorito": "Pin as favorite",
  "Quitar favorito": "Unpin favorite",
  "Quitar de favoritos en Jugar r\u00e1pido": "Unpin from Quick Play favorites",
  "Quitar favorito de Jugar r\u00e1pido": "Unpin favorite from Quick Play",
  "Buscando instalaciones de Java...": "Searching for Java installations...",
  "Por defecto": "Default",
  "Eliminar respaldo": "Delete backup",
  "Eliminar datapack": "Delete datapack",
  "Desactivar datapack": "Disable datapack",
  "Activar datapack": "Enable datapack",
};

const _kodaExtraEnToEs = {
  "VERSION": "VERSI\u00d3N",
  "Version": "Versi\u00f3n",
  "Ready to connect search and installation for": "Listo para conectar la b\u00fasqueda e instalaci\u00f3n de",
  "from Modrinth for this instance (with world selector).": "desde Modrinth para esta instancia (con selector de mundo).",
  "from Modrinth for this instance.": "desde Modrinth para esta instancia.",
  "from Modrinth for this instance": "desde Modrinth para esta instancia",
  "read-only": "solo lectura",
  "Pin as favorite in Quick Play": "Fijar como favorito en Jugar r\u00e1pido",
  "Pin as favorite": "Fijar como favorito",
  "Unpin favorite": "Quitar favorito",
  "Unpin from Quick Play favorites": "Quitar de favoritos en Jugar r\u00e1pido",
  "Unpin favorite from Quick Play": "Quitar favorito de Jugar r\u00e1pido",
  "Searching for Java installations...": "Buscando instalaciones de Java...",
  "Default": "Por defecto",
  "Delete backup": "Eliminar respaldo",
  "Delete datapack": "Eliminar datapack",
  "Disable datapack": "Desactivar datapack",
  "Enable datapack": "Activar datapack",
};

const _kodaColorEsToEn = {
  "Violeta": "Violet",
  "Morado": "Purple",
  "P\u00farpura": "Purple",
  "Lavanda": "Lavender",
  "Azul": "Blue",
  "Celeste": "Sky blue",
  "A\u00f1il": "Indigo",
  "\u00cdndigo": "Indigo",
  "Verde": "Green",
  "Esmeralda": "Emerald",
  "Lima": "Lime",
  "Menta": "Mint",
  "Cian": "Cyan",
  "Turquesa": "Teal",
  "Aguamarina": "Aqua",
  "Rosa": "Pink",
  "Rosado": "Pink",
  "Fucsia": "Fuchsia",
  "Magenta": "Magenta",
  "Naranja": "Orange",
  "\u00c1mbar": "Amber",
  "Coral": "Coral",
  "Dorado": "Gold",
  "Rojo": "Red",
  "Carmes\u00ed": "Crimson",
  "Amarillo": "Yellow",
  "Gris": "Gray",
  "Blanco": "White",
  "Negro": "Black",
};

const _kodaOrigTextMap = window._kodaOrigTextMap || new WeakMap();
const _kodaOrigPhMap = window._kodaOrigPhMap || new WeakMap();
const _kodaOrigTitleMap = window._kodaOrigTitleMap || new WeakMap();
window._kodaOrigTextMap = _kodaOrigTextMap;
window._kodaOrigPhMap = _kodaOrigPhMap;
window._kodaOrigTitleMap = _kodaOrigTitleMap;

function _kodaTranslateDomTexts() {
  if (typeof state === "undefined" || typeof I18N === "undefined" || typeof resolveLanguage !== "function") return;
  if (!document.body) return;

  const pref = typeof getLanguagePref === "function"
    ? getLanguagePref()
    : ((state.boot && state.boot.settings && state.boot.settings.language) || "auto");
  const lang = resolveLanguage(pref);
  const fromDict = lang === "en" ? I18N.es : I18N.en;
  const toDict = lang === "en" ? I18N.en : I18N.es;

  const rev = Object.create(null);
  Object.keys(fromDict).forEach((k) => {
    const src = fromDict[k];
    const dst = toDict[k];
    if (src && dst && src !== dst) {
      rev[src] = dst;
    }
  });
  const extraMap = lang === "en" ? _kodaExtraEsToEn : _kodaExtraEnToEs;
  Object.keys(extraMap).forEach((src) => {
    const dst = extraMap[src];
    if (src !== dst && !rev[src]) rev[src] = dst;
  });

  const acctName = $("acct-name");
  if (acctName && !(state.boot && state.boot.active_account)) {
    if (acctName.textContent !== toDict.sign_in) {
      acctName.textContent = toDict.sign_in;
    }
  }

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const parent = node.parentElement;
    if (parent && (parent.tagName === "SCRIPT" || parent.tagName === "STYLE")) continue;

    const raw = node.nodeValue;
    if (!raw) continue;
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const norm = trimmed.replace(/\s+/g, " ");

    let target = null;
    const rec = _kodaOrigTextMap.get(node);
    if (rec && lang === "es" && rec.en === norm) {
      target = rec.es;
    } else if (rec && lang === "en" && rec.es === norm) {
      target = rec.en;
    } else if (rev[norm]) {
      target = rev[norm];
    } else if (lang === "en") {
      if (norm.startsWith("Ingresa este c\u00f3digo en ")) {
        target = `Enter this code at ${norm.slice("Ingresa este c\u00f3digo en ".length)}`;
      } else {
        const mFound = norm.match(/^([\d.,]+)\s+modpacks encontrados\s*\u00b7\s*P\u00e1gina\s+(\d+)\s+de\s+(\d+)$/i);
        const mStats = norm.match(/^(.+?)\s+descargas\s*\u00b7\s*(.+?)\s+seguidores$/i);
        const mResCount = norm.match(/^Respaldos\s*\((\d+)\)$/i);
        const mInstalledPacks = norm.match(/^(Resource Packs|Shaders|Datapacks|Mods)\s+instalados\s*\(([^)]+)\)$/i);
        const mOpenFolder = norm.match(/^Abrir\s+(?:la\s+)?carpeta\s+(?:de\s+)?(.+)$/i);
        const mInstalled = norm.match(/^(.+?)\s*\(Instalad[ao]\)$/i);
        const mStable = norm.match(/^(.+?)\s*\(estable\)$/i);
        const mVers = norm.match(/^(\d+)\s+versi[o\u00f3]n(?:es)?$/i);
        const mLoaderVer = norm.match(/^Versi\u00f3n de\s+(.+?)\s+Loader$/i);
        const mCompat = norm.match(/^Solo versiones compatibles con\s+(.+?)\s*\((\d+)\s+en esta lista\)\.?$/i);
        const mGlobalRam = norm.match(/^Usa la RAM global\s*\((.+?)\)$/i);
        const mBrowseDot = norm.match(/^Explorar Modrinth\s*\u00b7\s*(.+)$/i);
        const mMcSummary = norm.match(/^(\d+)\s+perfil(?:es)?\s+en\s+\.minecraft\s*\((\d+)\s+listo(?:s)?\)\s*\u00b7\s*solo lectura$/i);
        const mReadyModrinth = norm.match(/^Listo para conectar la b\u00fasqueda e instalaci\u00f3n de\s+(.+?)\s+desde Modrinth para esta instancia(\s*\(con selector de mundo\))?\.?$/i);
        const mDelPerm = norm.match(/^\u00bf?Eliminar permanentemente\s+(.+?)\s+de\s+([^?]+)\?\s*Esta acci[\u00f3o]n no se puede deshacer\.?$/i);
        const mBackupSaved = norm.match(/^Respaldo guardado:\s*(.+)$/i);
        if (mFound) {
          target = `${mFound[1]} modpacks found \u00b7 Page ${mFound[2]} of ${mFound[3]}`;
        } else if (mStats) {
          target = `${mStats[1]} downloads \u00b7 ${mStats[2]} followers`;
        } else if (mResCount) {
          target = `Backups (${mResCount[1]})`;
        } else if (mInstalledPacks) {
          target = `Installed ${mInstalledPacks[1]} (${mInstalledPacks[2]})`;
        } else if (mOpenFolder) {
          const rest = mOpenFolder[1].trim();
          target = /^del mundo$/i.test(rest) ? "Open world folder" : `Open ${rest} folder`;
        } else if (mInstalled) {
          target = `${mInstalled[1]} (Installed)`;
        } else if (mStable) {
          target = `${mStable[1]} (stable)`;
        } else if (mVers) {
          target = `${mVers[1]} ${mVers[1] === "1" ? "version" : "versions"}`;
        } else if (mLoaderVer) {
          target = `${mLoaderVer[1]} Loader version`;
        } else if (mCompat) {
          target = `Only versions compatible with ${mCompat[1]} (${mCompat[2]} in this list).`;
        } else if (mGlobalRam) {
          target = `Uses global RAM (${mGlobalRam[1]})`;
        } else if (mBrowseDot) {
          target = `Browse Modrinth \u00b7 ${mBrowseDot[1]}`;
        } else if (mMcSummary) {
          target = `${mMcSummary[1]} ${mMcSummary[1] === "1" ? "profile" : "profiles"} in .minecraft (${mMcSummary[2]} ready) \u00b7 read-only`;
        } else if (mDelPerm) {
          target = `Permanently delete ${mDelPerm[1]} from ${mDelPerm[2]}? This action cannot be undone.`;
        } else if (mBackupSaved) {
          target = `Backup saved: ${mBackupSaved[1]}`;
        } else if (mReadyModrinth) {
          target = `Ready to connect search and installation for ${mReadyModrinth[1]} from Modrinth for this instance${mReadyModrinth[2] ? " (with world selector)" : ""}.`;
        } else if (parent && parent.classList && parent.classList.contains("mp-card-author") && /^por\s+/i.test(norm)) {
          const rest = norm.replace(/^por\s+/i, "");
          target = `by ${rest === "Desconocido" ? "Unknown" : rest}`;
        }
      }
    } else if (lang === "es") {
      if (norm.startsWith("Enter this code at ")) {
        target = `Ingresa este c\u00f3digo en ${norm.slice("Enter this code at ".length)}`;
      } else {
        const mFoundEn = norm.match(/^([\d.,]+)\s+modpacks found\s*\u00b7\s*Page\s+(\d+)\s+of\s+(\d+)$/i);
        const mStatsEn = norm.match(/^(.+?)\s+downloads\s*\u00b7\s*(.+?)\s+followers$/i);
        const mResCountEn = norm.match(/^Backups\s*\((\d+)\)$/i);
        const mInstalledPacksEn = norm.match(/^Installed\s+(Resource Packs|Shaders|Datapacks|Mods)\s*\(([^)]+)\)$/i);
        const mOpenFolderEn = norm.match(/^Open\s+(.+?)\s+folder$/i);
        const mInstalledEn = norm.match(/^(.+?)\s*\(Installed\)$/i);
        const mStableEn = norm.match(/^(.+?)\s*\(stable\)$/i);
        const mVersEn = norm.match(/^(\d+)\s+versions?$/i);
        const mLoaderVerEn = norm.match(/^(.+?)\s+Loader version$/i);
        const mCompatEn = norm.match(/^Only versions compatible with\s+(.+?)\s*\((\d+)\s+in this list\)\.?$/i);
        const mGlobalRamEn = norm.match(/^Uses global RAM\s*\((.+?)\)$/i);
        const mBrowseDotEn = norm.match(/^Browse Modrinth\s*\u00b7\s*(.+)$/i);
        const mMcSummaryEn = norm.match(/^(\d+)\s+profiles?\s+in\s+\.minecraft\s*\((\d+)\s+ready\)\s*\u00b7\s*read-only$/i);
        const mReadyModrinthEn = norm.match(/^Ready to connect search and installation for\s+(.+?)\s+from Modrinth for this instance(\s*\(with world selector\))?\.?$/i);
        const mDelPermEn = norm.match(/^Permanently delete\s+(.+?)\s+from\s+([^?]+)\?\s*This action cannot be undone\.?$/i);
        const mBackupSavedEn = norm.match(/^Backup saved:\s*(.+)$/i);
        if (mFoundEn) {
          target = `${mFoundEn[1]} modpacks encontrados \u00b7 P\u00e1gina ${mFoundEn[2]} de ${mFoundEn[3]}`;
        } else if (mStatsEn) {
          target = `${mStatsEn[1]} descargas \u00b7 ${mStatsEn[2]} seguidores`;
        } else if (mResCountEn) {
          target = `Respaldos (${mResCountEn[1]})`;
        } else if (mInstalledPacksEn) {
          target = `${mInstalledPacksEn[1]} instalados (${mInstalledPacksEn[2]})`;
        } else if (mOpenFolderEn) {
          const rest = mOpenFolderEn[1].trim();
          target = /^world$/i.test(rest) ? "Abrir carpeta del mundo" : `Abrir carpeta ${rest}`;
        } else if (mInstalledEn) {
          target = `${mInstalledEn[1]} (Instalada)`;
        } else if (mStableEn) {
          target = `${mStableEn[1]} (estable)`;
        } else if (mVersEn) {
          target = `${mVersEn[1]} ${mVersEn[1] === "1" ? "versi\u00f3n" : "versiones"}`;
        } else if (mLoaderVerEn) {
          target = `Versi\u00f3n de ${mLoaderVerEn[1]} Loader`;
        } else if (mCompatEn) {
          target = `Solo versiones compatibles con ${mCompatEn[1]} (${mCompatEn[2]} en esta lista).`;
        } else if (mGlobalRamEn) {
          target = `Usa la RAM global (${mGlobalRamEn[1]})`;
        } else if (mBrowseDotEn) {
          target = `Explorar Modrinth \u00b7 ${mBrowseDotEn[1]}`;
        } else if (mMcSummaryEn) {
          target = `${mMcSummaryEn[1]} ${mMcSummaryEn[1] === "1" ? "perfil" : "perfiles"} en .minecraft (${mMcSummaryEn[2]} ${mMcSummaryEn[2] === "1" ? "listo" : "listos"}) \u00b7 solo lectura`;
        } else if (mDelPermEn) {
          target = `\u00bfEliminar permanentemente ${mDelPermEn[1]} de ${mDelPermEn[2]}? Esta acci\u00f3n no se puede deshacer.`;
        } else if (mBackupSavedEn) {
          target = `Respaldo guardado: ${mBackupSavedEn[1]}`;
        } else if (mReadyModrinthEn) {
          target = `Listo para conectar la b\u00fasqueda e instalaci\u00f3n de ${mReadyModrinthEn[1]} desde Modrinth para esta instancia${mReadyModrinthEn[2] ? " (con selector de mundo)" : ""}.`;
        } else if (parent && parent.classList && parent.classList.contains("mp-card-author") && /^by\s+/i.test(norm)) {
          const rest = norm.replace(/^by\s+/i, "");
          target = `por ${rest === "Unknown" ? "Desconocido" : rest}`;
        }
      }
    }

    if (target && target !== norm) {
      _kodaOrigTextMap.set(node, lang === "en" ? { es: norm, en: target } : { es: target, en: norm });
      const next = raw.replace(trimmed, target);
      if (next !== raw) node.nodeValue = next;
    }
  }

  document.querySelectorAll("input[placeholder], textarea[placeholder]").forEach((el) => {
    const ph = el.getAttribute("placeholder");
    if (!ph) return;
    const rec = _kodaOrigPhMap.get(el);
    let targetPh = null;
    if (rec && lang === "es" && rec.en === ph) {
      targetPh = rec.es;
    } else if (rec && lang === "en" && rec.es === ph) {
      targetPh = rec.en;
    } else if (lang === "en") {
      const mPh = ph.match(/^Buscar modpacks\s*\(ej[.:]?\s*(.+)\)$/i);
      const mEj = ph.match(/^Ej\.?\s+(.+)$/i);
      if (mPh) targetPh = `Search modpacks (e.g., ${mPh[1]})`;
      else if (ph === "Buscar modpacks...") targetPh = "Search modpacks...";
      else if (mEj) targetPh = `e.g., ${mEj[1]}`;
    } else if (lang === "es") {
      const mPhEn = ph.match(/^Search modpacks\s*\(e\.g\.[,:]?\s*(.+)\)$/i);
      const mEgEn = ph.match(/^e\.g\.[,:]?\s+(.+)$/i);
      if (mPhEn) targetPh = `Buscar modpacks (ej: ${mPhEn[1]})`;
      else if (ph === "Search modpacks...") targetPh = "Buscar modpacks...";
      else if (mEgEn) targetPh = `Ej. ${mEgEn[1]}`;
    }
    if (targetPh && targetPh !== ph) {
      _kodaOrigPhMap.set(el, lang === "en" ? { es: ph, en: targetPh } : { es: targetPh, en: ph });
      el.setAttribute("placeholder", targetPh);
    }
  });

  document.querySelectorAll("[title]").forEach((el) => {
    const ttl = el.getAttribute("title");
    if (!ttl) return;
    const norm = ttl.trim().replace(/\s+/g, " ");
    const rec = _kodaOrigTitleMap.get(el);
    let targetTtl = null;
    if (rec && lang === "es" && rec.en === norm) {
      targetTtl = rec.es;
    } else if (rec && lang === "en" && rec.es === norm) {
      targetTtl = rec.en;
    } else if (rev[norm]) {
      targetTtl = rev[norm];
    } else if (lang === "en" && _kodaColorEsToEn[norm]) {
      targetTtl = _kodaColorEsToEn[norm];
    }
    if (targetTtl && targetTtl !== norm) {
      _kodaOrigTitleMap.set(el, lang === "en" ? { es: norm, en: targetTtl } : { es: targetTtl, en: norm });
      el.setAttribute("title", targetTtl);
    }
  });
}

const _origApplyI18n = typeof applyI18n === "function" ? applyI18n : null;
applyI18n = function () {
  const obs = window._kodaI18nObserver;
  if (obs) obs.disconnect();
  try {
    if (_origApplyI18n) _origApplyI18n();
    _kodaTranslateDomTexts();
  } finally {
    if (obs && document.body) {
      obs.takeRecords();
      obs.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["title"] });
    }
  }
};

function _kodaStartI18nObserver() {
  if (window._kodaI18nObserver || !document.body) return;
  const cfg = { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["title"] };
  window._kodaI18nObserver = new MutationObserver(() => {
    if (window._kodaI18nBusy) return;
    window._kodaI18nBusy = true;
    window._kodaI18nObserver.disconnect();
    try {
      _kodaTranslateDomTexts();
    } finally {
      window._kodaI18nObserver.takeRecords();
      window._kodaI18nObserver.observe(document.body, cfg);
      window._kodaI18nBusy = false;
    }
  });
  window._kodaI18nObserver.observe(document.body, cfg);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", _kodaStartI18nObserver);
} else {
  _kodaStartI18nObserver();
}
