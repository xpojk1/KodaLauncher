const ACCENT_PRESETS = [
  { name: "\u00cdndigo", hex: "#7c5cff" },
  { name: "Azul", hex: "#3b82f6" },
  { name: "Verde", hex: "#22c55e" },
  { name: "Cian", hex: "#06b6d4" },
  { name: "Rosa", hex: "#ec4899" },
  { name: "\u00c1mbar", hex: "#f59e0b" },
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
  modalAction: null,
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
  const activeOpt = options.find((o) => o.value === value) || options[0];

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
    item.className = "cselect-opt" + (opt.value === activeOpt.value ? " active" : "");
    item.textContent = opt.label;
    item.addEventListener("click", (e) => {
      e.stopPropagation();
      menu.classList.add("hidden");
      if (opt.value !== activeOpt.value) {
        onChange(opt.value);
      }
    });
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

function getEffectiveSource() {
  const b = state.boot;
  if (!b) return "koda";
  const hasMc = b.mc && b.mc.exists && b.mc.profiles.length > 0;
  if (b.settings.profile_source === "minecraft" && hasMc) return "minecraft";
  return "koda";
}

function getSelectedMcProfile() {
  const profs = (state.boot && state.boot.mc && state.boot.mc.profiles) || [];
  if (!profs.length) return null;
  const targetId = state.boot.settings.last_mc_profile_id;
  return profs.find((p) => p.raw_id === targetId) || profs[0];
}

function setView(view) {
  state.activeView = view;
  $("nav-home").classList.toggle("active", view === "home");
  $("nav-installations").classList.toggle("active", view === "installations");
  $("nav-settings").classList.toggle("active", view === "settings");
  $("view-home").classList.toggle("active", view === "home");
  $("view-installations").classList.toggle("active", view === "installations");
  $("view-settings").classList.toggle("active", view === "settings");
  if (view === "settings" && $("java-details").open) {
    loadJavas();
  }
}

function renderTopbar() {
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
    $("acct-name").textContent = active.username;
    $("acct-avatar-letter").textContent = active.username.charAt(0).toUpperCase();
    $("acct-dot").classList.remove("offline");
  } else {
    $("acct-name").textContent = "Iniciar sesi\u00f3n";
    $("acct-avatar-letter").textContent = "?";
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
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "acct-menu-item" + (isAct ? " active" : "");
      btn.innerHTML = `<span class="tiny-dot"></span><span>${escapeHtml(acc.username)}</span>`;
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

function renderHome() {
  const b = state.boot;
  const src = getEffectiveSource();
  const pickerWrap = $("hero-picker-wrap");
  const kodaExtras = $("hero-koda-extras");
  const badge = $("hero-badge");
  badge.className = "badge";

  if (src === "minecraft") {
    kodaExtras.classList.add("hidden");
    const prof = getSelectedMcProfile();
    if (!prof) {
      $("hero-icon").innerHTML = cubeSvg(44, "vanilla");
      badge.textContent = ".minecraft";
      $("hero-title").textContent = "Sin perfiles";
      $("hero-sub").textContent = "Re-escanea desde Configuraci\u00f3n";
      pickerWrap.innerHTML = "";
      return;
    }

    const isModded = prof.status === "ready_modded";
    $("hero-icon").innerHTML = cubeSvg(44, isModded ? "modded" : "vanilla");
    if (isModded) {
      badge.textContent = `Fabric \u00b7 ${prof.inherits_from}`;
      badge.classList.add("ok");
      $("hero-sub").textContent = `Modloader en ${prof.inherits_from}`;
    } else if (prof.status === "ready_vanilla") {
      badge.textContent = `Vanilla \u00b7 ${prof.version_id}`;
      badge.classList.add("ok");
      $("hero-sub").textContent = "Listo para jugar";
    } else if (prof.status === "dynamic") {
      badge.textContent = "Din\u00e1mico";
      $("hero-sub").textContent = "\u00daltima versi\u00f3n oficial";
    } else {
      badge.textContent = "Falta archivo";
      badge.classList.add("warn");
      $("hero-sub").textContent = prof.notes;
    }
    $("hero-title").textContent = prof.name;

    const opts = b.mc.profiles.map((p) => {
      let tag = "";
      if (p.status === "ready_modded") tag = ` \u00b7 Fabric (${p.inherits_from})`;
      else if (p.status === "ready_vanilla") tag = ` \u00b7 Vanilla (${p.version_id})`;
      else if (p.status === "dynamic") tag = " \u00b7 Din\u00e1mico";
      else tag = " \u00b7 Falta versi\u00f3n";
      return { value: p.raw_id, label: p.name + tag };
    });

    renderCustomSelect(pickerWrap, {
      options: opts,
      value: prof.raw_id,
      onChange: async (rawId) => {
        const res = await state.api.select_mc_profile(rawId);
        if (res && res.ok) {
          state.boot = res.state;
          renderAll();
        }
      },
    });
  } else {
    kodaExtras.classList.remove("hidden");
    const kp = b.selected_koda_profile;
    const vid = b.active_koda_version || "26.4";
    $("hero-icon").innerHTML = cubeSvg(44, "vanilla");
    badge.textContent = "KodaLauncher";
    badge.classList.add("ok");
    $("hero-title").textContent = kp ? kp.name : "Instancia Koda";
    $("hero-sub").textContent = `Versi\u00f3n ${vid}`;

    const installed = b.installed_koda_versions || [];
    const instSet = new Set(installed);
    const opts = installed.map((v) => ({ value: v, label: `${v} (Instalada)` }));
    (b.manifest_versions || []).forEach((m) => {
      if (!m.id || instSet.has(m.id)) return;
      if (m.type === "release" || (b.settings.show_snapshots && m.type === "snapshot")) {
        opts.push({
          value: m.id,
          label: m.type === "snapshot" ? `${m.id} (snapshot)` : m.id,
        });
      }
    });
    if (!opts.length) opts.push({ value: vid, label: vid });

    renderCustomSelect(pickerWrap, {
      options: opts,
      value: vid,
      onChange: async (newVid) => {
        const res = await state.api.set_koda_version(newVid);
        if (res && res.ok) {
          state.boot = res.state;
          renderAll();
        }
      },
    });
  }

  renderLaunchState(b.launch);
}

function renderLaunchState(launch) {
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
  const b = state.boot;
  const src = getEffectiveSource();
  const actions = $("inst-actions");
  const list = $("inst-list");
  actions.innerHTML = "";
  list.innerHTML = "";

  if (src === "minecraft") {
    $("inst-title").textContent = "Perfiles de .minecraft";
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
      list.innerHTML = `<div class="empty-note">No se detectaron perfiles en .minecraft.</div>`;
      return;
    }

    profs.forEach((p) => {
      const isAct = activeProf && activeProf.raw_id === p.raw_id;
      const isBad = p.status === "missing_version" || p.status === "missing_parent";
      const isMod = p.status === "ready_modded";

      const card = document.createElement("div");
      card.className = "inst-card" + (isAct ? " active" : "");

      const meta = isMod
        ? `Fabric \u00b7 Base ${p.inherits_from}`
        : p.status === "ready_vanilla"
          ? `Vanilla \u00b7 ${p.version_id}`
          : p.status === "dynamic"
            ? "Versi\u00f3n din\u00e1mica oficial"
            : p.notes;

      card.innerHTML = `
        <div class="inst-icon">${cubeSvg(30, isMod ? "modded" : "vanilla")}</div>
        <div class="inst-info">
          <div class="inst-name">${escapeHtml(p.name)}</div>
          <div class="inst-meta${isBad ? " err" : ""}">${escapeHtml(meta)}</div>
        </div>
        <div class="inst-actions"></div>
      `;

      const actWrap = card.querySelector(".inst-actions");
      if (isAct) {
        const pill = document.createElement("span");
        pill.className = "pill-active";
        pill.textContent = "Activo";
        actWrap.appendChild(pill);
      } else {
        const selBtn = document.createElement("button");
        selBtn.type = "button";
        selBtn.className = "btn-primary-sm";
        selBtn.textContent = "Seleccionar";
        selBtn.addEventListener("click", async () => {
          const res = await state.api.select_mc_profile(p.raw_id);
          if (res && res.ok) {
            state.boot = res.state;
            renderAll();
          }
        });
        actWrap.appendChild(selBtn);
      }

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn-ghost-xs";
      openBtn.textContent = "Carpeta";
      openBtn.addEventListener("click", () => state.api.open_folder("mc_profile", p.raw_id));
      actWrap.appendChild(openBtn);

      list.appendChild(card);
    });
  } else {
    $("inst-title").textContent = "Instancias KodaLauncher";
    const createBtn = document.createElement("button");
    createBtn.type = "button";
    createBtn.className = "btn-primary-sm";
    createBtn.textContent = "+ Crear perfil";
    createBtn.addEventListener("click", () => openProfileModal("create"));
    actions.appendChild(createBtn);

    const profs = b.koda_profiles || [];
    const selId = b.selected_koda_profile ? b.selected_koda_profile.id : null;
    if (!profs.length) {
      list.innerHTML = `<div class="empty-note">A\u00fan no tienes instancias propias en KodaLauncher. Crea la primera con &ldquo;+ Crear perfil&rdquo;.</div>`;
      return;
    }

    profs.forEach((p) => {
      const isAct = p.id === selId;
      const card = document.createElement("div");
      card.className = "inst-card" + (isAct ? " active" : "");
      card.innerHTML = `
        <div class="inst-icon">${cubeSvg(30, "vanilla")}</div>
        <div class="inst-info">
          <div class="inst-name">${escapeHtml(p.name)}</div>
          <div class="inst-meta">${escapeHtml(p.version ? `Versi\u00f3n ${p.version}` : "Instancia aislada")}</div>
        </div>
        <div class="inst-actions"></div>
      `;

      const actWrap = card.querySelector(".inst-actions");
      if (isAct) {
        const pill = document.createElement("span");
        pill.className = "pill-active";
        pill.textContent = "Activo";
        actWrap.appendChild(pill);
      } else {
        const selBtn = document.createElement("button");
        selBtn.type = "button";
        selBtn.className = "btn-primary-sm";
        selBtn.textContent = "Seleccionar";
        selBtn.addEventListener("click", async () => {
          const res = await state.api.select_koda_profile(p.id);
          if (res && res.ok) {
            state.boot = res.state;
            renderAll();
          }
        });
        actWrap.appendChild(selBtn);
      }

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn-ghost-xs";
      openBtn.textContent = "Carpeta";
      openBtn.addEventListener("click", () => state.api.open_folder("koda_profile", p.id));
      actWrap.appendChild(openBtn);

      const renBtn = document.createElement("button");
      renBtn.type = "button";
      renBtn.className = "btn-ghost-xs";
      renBtn.textContent = "Editar";
      renBtn.addEventListener("click", () => openProfileModal("rename", p));
      actWrap.appendChild(renBtn);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-xs";
      delBtn.textContent = "Eliminar";
      delBtn.addEventListener("click", () => openProfileModal("delete", p));
      actWrap.appendChild(delBtn);

      list.appendChild(card);
    });
  }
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
    accWrap.innerHTML = `<div class="empty-note" style="padding:14px">No hay cuentas Microsoft conectadas todav&iacute;a.</div>`;
  } else {
    accounts.forEach((acc) => {
      const isAct = active && active.uuid === acc.uuid;
      const row = document.createElement("div");
      row.className = "acct-row";
      row.innerHTML = `
        <div class="acct-row-left">
          <span class="acct-avatar" style="width:30px;height:30px;font-size:12px">
            ${escapeHtml(acc.username.charAt(0).toUpperCase())}
            ${isAct ? '<span class="acct-dot"></span>' : ""}
          </span>
          <div>
            <div class="acct-row-name">${escapeHtml(acc.username)}</div>
            <div class="acct-row-uuid">${escapeHtml(acc.uuid)}</div>
          </div>
        </div>
        <div class="hdr-actions"></div>
      `;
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

  applyTheme(s.theme_mode, s.accent_color);
}

function renderAll() {
  if (!state.boot) return;
  renderTopbar();
  renderHome();
  renderInstallations();
  renderSettings();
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

/* Modal perfiles KodaLauncher */
function openProfileModal(mode, profile = null) {
  state.modalAction = { mode, profile };
  $("pm-error").classList.add("hidden");
  $("pm-error").textContent = "";

  if (mode === "create") {
    $("pm-title").textContent = "Crear perfil";
    $("pm-body").classList.add("hidden");
    $("pm-input-wrap").classList.remove("hidden");
    $("pm-input").value = "";
    $("pm-confirm-btn").textContent = "Crear";
  } else if (mode === "rename") {
    $("pm-title").textContent = "Renombrar perfil";
    $("pm-body").classList.add("hidden");
    $("pm-input-wrap").classList.remove("hidden");
    $("pm-input").value = profile.name || "";
    $("pm-confirm-btn").textContent = "Guardar";
  } else if (mode === "delete") {
    $("pm-title").textContent = "Eliminar perfil";
    $("pm-body").textContent = `\u00bfEliminar "${profile.name}" de KodaLauncher? Esta acci\u00f3n no se puede deshacer.`;
    $("pm-body").classList.remove("hidden");
    $("pm-input-wrap").classList.add("hidden");
    $("pm-confirm-btn").textContent = "Eliminar";
  }

  $("modal-profile").classList.remove("hidden");
  if (mode !== "delete") setTimeout(() => $("pm-input").focus(), 40);
}

async function confirmProfileModal() {
  const act = state.modalAction;
  if (!act) return;
  let res;
  if (act.mode === "create") {
    res = await state.api.create_koda_profile($("pm-input").value);
  } else if (act.mode === "rename") {
    res = await state.api.rename_koda_profile(act.profile.id, $("pm-input").value);
  } else if (act.mode === "delete") {
    res = await state.api.delete_koda_profile(act.profile.id);
  }
  if (res && res.ok) {
    state.boot = res.state;
    $("modal-profile").classList.add("hidden");
    state.modalAction = null;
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
      renderAll();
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
  $("nav-installations").addEventListener("click", () => setView("installations"));
  $("nav-settings").addEventListener("click", () => setView("settings"));

  $("source-mc").addEventListener("click", async () => {
    const res = await state.api.set_profile_source("minecraft");
    if (res && res.ok) {
      state.boot = res.state;
      renderAll();
    }
  });
  $("source-koda").addEventListener("click", async () => {
    const res = await state.api.set_profile_source("koda");
    if (res && res.ok) {
      state.boot = res.state;
      renderAll();
    }
  });

  $("acct-trigger").addEventListener("click", (e) => {
    e.stopPropagation();
    const menu = $("acct-menu");
    const wasHidden = menu.classList.contains("hidden");
    closeAllMenus(wasHidden ? menu : null);
    menu.classList.toggle("hidden", !wasHidden);
  });
  $("acct-manage-btn").addEventListener("click", () => {
    $("acct-menu").classList.add("hidden");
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