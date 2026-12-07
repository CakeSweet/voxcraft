(() => {
  const REPO = "CakeSweet/voxcraft";
  const DEFAULT_VERSION = "2.5.14";

  const PRESET_GROUPS = [
    {
      title: { pt: "Limpeza, Estúdio & Modulação", en: "Clean, Studio & Modulation", es: "Estudio y Modulación" },
      items: [
        { name: "Normal", tag: "EQ · HPF · Comp" },
        { name: "Locutor / Podcast (Estúdio)", tag: "Broadcast EQ" },
        { name: "Voz Anônima (Entrevista)", tag: "-4 st · Freq Shift" },
        { name: "Coro Épico (Chorus + Reverb)", tag: "Chorus · Reverb" },
        { name: "Auto-Wah / Funk (Wahwah)", tag: "Auto-Wah · Chorus" },
        { name: "Flanger Metálico (Jato)", tag: "Flanger · 68% Fdbk" },
        { name: "Catedral / Deus Épico", tag: "-2 st · 95% Room" },
        { name: "Caverna / Eco Épico", tag: "330 ms Echo · Hall" },
      ],
    },
    {
      title: { pt: "Personagens & Criaturas", en: "Characters & Creatures", es: "Personajes y Criaturas" },
      items: [
        { name: "Voz Grossa / Demônio", tag: "-5.5 st · Drive" },
        { name: "Monstro Abissal / Gigante", tag: "-8.0 st · Hall" },
        { name: "Voz Fina / Esquilo", tag: "+6.5 st" },
        { name: "Duende / Goblin Travesso", tag: "+5.0 st · Tremolo" },
        { name: "Capacete / Darth Vader", tag: "-3.5 st · Echo" },
        { name: "Alienígena (Freq Shifter)", tag: "-2 st · +145 Hz" },
        { name: "Tremolo Assombrado (Terror)", tag: "-2.5 st · 8.5 Hz" },
        { name: "Sussurro Fantasma (Vocoder)", tag: "Noise · 6-Stg Phaser" },
      ],
    },
    {
      title: { pt: "Sci-Fi, Rádio & Synth", en: "Sci-Fi, Radio & Synth", es: "Sci-Fi, Radio y Synth" },
      items: [
        { name: "Robô / Ciborgue", tag: "Ring Mod · 16 ms" },
        { name: "Vocoder Synth (Daft)", tag: "Chord Vocoder" },
        { name: "Phaser Espacial (Sci-Fi)", tag: "8-Stage Phaser" },
        { name: "Voz Subaquática (Tremolo + Wah)", tag: "LPF · Tremolo · Wah" },
        { name: "Megafone / Estádio", tag: "550–3200 Hz · Echo" },
        { name: "Rádio Militar / Walkie-Talkie", tag: "Bandpass · 10-bit" },
        { name: "Rádio AM Retrô (8-Bit Lo-Fi)", tag: "7-bit · Downsample" },
        { name: "Astronauta (Rádio Espacial)", tag: "Chorus · 12-bit" },
      ],
    },
  ];

  const PIPELINE_STAGES = [
    {
      title: {
        pt: "Entrada e limpeza espectral em blocos Float32",
        en: "Input capture & spectral cleanup in Float32 blocks",
        es: "Captura de entrada y limpieza espectral en bloques Float32",
      },
      desc: {
        pt: "Supressão espectral adaptativa em Python, Noise Gate em Python e resampling automático entre dispositivos de entrada e saída.",
        en: "Adaptive Python spectral noise suppression, Python noise gate, and automatic sample-rate resampling between input and output devices.",
        es: "Supresión espectral adaptativa en Python, puerta de ruido en Python y resampling automático entre dispositivos.",
      },
      modules: "NumPy · SciPy · Float32 · 256 / 512 / 1024 frames",
    },
    {
      title: {
        pt: "Controle de dinâmica e curva tonal",
        en: "Dynamics control & tonal shaping",
        es: "Control dinámico y ecualización",
      },
      desc: {
        pt: "Compressor RMS para controle de picos e equalizador paramétrico de 5 bandas com filtros passa-alta (HPF) e passa-baixa (LPF).",
        en: "RMS compressor for consistent levels paired with a 5-band equalizer featuring HPF and LPF filters.",
        es: "Compresor RMS para controlar picos junto al ecualizador de 5 bandas con filtros HPF y LPF.",
      },
      modules: "Compressor RMS · 5-Band EQ · HPF / LPF",
    },
    {
      title: {
        pt: "Síntese e deslocamento espectral",
        en: "Pitch & spectral synthesis",
        es: "Síntesis y desplazamiento espectral",
      },
      desc: {
        pt: "Pitch Shifter para alterar altura semitons, Frequency Shifter linear em Hz e Vocoder com portadoras Saw, Chord, Quadrada e Sussurro.",
        en: "Semitone Pitch Shifter, linear Hz Frequency Shifter, and multi-carrier Vocoder (Saw, Chord, Square, Noise).",
        es: "Pitch Shifter por semitonos, Frequency Shifter en Hz y Vocoder con múltiples portadoras.",
      },
      modules: "Pitch Shifter · Frequency Shifter · Vocoder",
    },
    {
      title: {
        pt: "Modulação, saturação e ambiência",
        en: "Modulation, saturation & room space",
        es: "Modulación, saturación y ambiente",
      },
      desc: {
        pt: "Chorus, Flanger, Phaser de múltiplos estágios, Auto-Wah, Ring Modulator, distorção Lo-Fi/Drive, eco com feedback e reverb.",
        en: "Chorus, Flanger, multi-stage Phaser, Auto-Wah, Ring Modulator, distortion/bitcrush, feedback echo, and reverb.",
        es: "Chorus, Flanger, Phaser multietapa, Auto-Wah, Ring Modulator, distorsión, eco y reverberación.",
      },
      modules: "Chorus · Flanger · Phaser · Auto-Wah · Ring Mod · Echo · Reverb",
    },
    {
      title: {
        pt: "Roteamento direto e atalho global F9",
        en: "Direct virtual routing & F9 global bypass",
        es: "Enrutamiento virtual y atajo global F9",
      },
      desc: {
        pt: "Envio contínuo para CABLE Output no Windows ou microfone virtual no Linux, alternável com F9 no modo Alternar ou Segurar.",
        en: "Continuous routing to CABLE Output on Windows or virtual mic on Linux, toggleable via F9 in Toggle or Hold mode.",
        es: "Envío directo a CABLE Output en Windows o micrófono virtual en Linux, alternable con F9.",
      },
      modules: "CABLE Output · voxcraft-output · F9 Toggle / Hold",
    },
  ];

  const COPY = {
    pt: {
      skip_content: "Pular para o conteúdo",
      nav_pipeline: "Cadeia DSP",
      nav_presets: "Presets",
      nav_download: "Download",
      nav_cta: "Baixar Agora",
      hero_os: "Windows & Linux (.deb / .rpm)",
      hero_license: "Open Source",
      hero_title: "Modulação de voz em tempo real com processamento DSP nativo.",
      hero_subtitle:
        "Transforme seu microfone no Discord, OBS ou jogos sem mensalidades, sem nuvem e com controle completo sobre Pitch, Vocoder, Equalizador de 5 bandas e dinâmica de estúdio.",
      hero_primary_cta: "Baixar VoxCraft Studio",
      hero_secondary_cta: "Explorar Cadeia DSP",
      spec_latency_label: "Bloco mínimo",
      spec_presets_label: "Presets nativos",
      spec_presets_val: "24 vozes + custom",
      spec_privacy_label: "Execução",
      spec_privacy_val: "100% local / offline",
      hero_caption: "WASAPI, DirectSound & PipeWire / ALSA",
      pipe_kicker: "01. Arquitetura de Áudio",
      pipe_title: "Projetado para voz limpa, baixa latência e controle total no desktop.",
      stage_1_label: "Captação & Supressão",
      stage_2_label: "Dinâmica & EQ",
      stage_3_label: "Tom & Vocoder",
      stage_4_label: "Modulação & Espaço",
      stage_5_label: "Saída Virtual",
      feat_1_title: "Cadeia DSP em tempo real sem dependências na nuvem",
      feat_1_desc:
        "Processamento em blocos com NumPy, SciPy, supressão espectral adaptativa em Python e Noise Gate em Python, compressor RMS, Pitch Shifter, Frequency Shifter, Vocoder, equalizador de 5 bandas com filtros HPF/LPF, Chorus/Flanger, Phaser, Auto-Wah, Ring Modulator, distorção, eco e reverb.",
      feat_1_meta: "Resampling automático entre dispositivos",
      feat_2_title: "Atalho Global Instantâneo",
      feat_2_desc:
        "Alterne entre voz com efeitos e Voz Original com F9 por padrão, no modo Alternar ou Segurar. Funciona na bandeja quando registrado como global. No Wayland, o registro depende do portal do ambiente gráfico.",
      feat_3_title: "Roteamento para Discord, OBS e Jogos",
      feat_3_desc:
        "No Discord, OBS ou jogo, selecione CABLE Output no Windows. No Linux, selecione o microfone virtual criado pelo VoxCraft: CABLE Output (voxcraft-output na v2.3.4).",
      presets_kicker: "02. Biblioteca Nativa",
      presets_title: "24 presets prontos de fábrica e vozes personalizadas ilimitadas.",
      bank_all: "Todos (24)",
      bank_0: "Estúdio & Modulação",
      bank_1: "Personagens",
      bank_2: "Sci-Fi & Rádio",
      dl_kicker: "03. Instalação e Releases",
      dl_title: "Baixe a versão mais recente para o seu sistema.",
      dl_lead:
        "Cada release no GitHub publica instaladores versionados para Windows e pacotes nativos .deb e .rpm para distribuições Linux.",
      tab_source: "Código-Fonte",
      dl_all_releases: "Histórico de Releases",
      copy_cmd: "Copiar",
      copied_cmd: "Copiado",
      footer_note: "Modulador de voz desktop nativo em Python",
    },
    en: {
      skip_content: "Skip to content",
      nav_pipeline: "DSP Chain",
      nav_presets: "Presets",
      nav_download: "Download",
      nav_cta: "Download Now",
      hero_os: "Windows & Linux (.deb / .rpm)",
      hero_license: "Open Source",
      hero_title: "Real-time voice modulation powered by a native DSP engine.",
      hero_subtitle:
        "Shape your microphone for Discord, OBS, and games without subscriptions or cloud delays. Full control over Pitch, Vocoder, 5-Band EQ, dynamics, and studio spaces.",
      hero_primary_cta: "Download VoxCraft Studio",
      hero_secondary_cta: "Explore DSP Chain",
      spec_latency_label: "Minimum buffer",
      spec_presets_label: "Factory presets",
      spec_presets_val: "24 voices + custom",
      spec_privacy_label: "Processing",
      spec_privacy_val: "100% local / offline",
      hero_caption: "WASAPI, DirectSound & PipeWire / ALSA",
      pipe_kicker: "01. Audio Architecture",
      pipe_title: "Engineered for clean voice routing, low latency, and desktop reliability.",
      stage_1_label: "Capture & Denoise",
      stage_2_label: "Dynamics & EQ",
      stage_3_label: "Pitch & Vocoder",
      stage_4_label: "Modulation & Space",
      stage_5_label: "Virtual Output",
      feat_1_title: "Real-time DSP chain with zero cloud dependencies",
      feat_1_desc:
        "Block processing with NumPy and SciPy, adaptive Python spectral noise suppression and a Python noise gate, RMS compressor, pitch shifter, frequency shifter, vocoder, 5-band EQ with HPF/LPF, chorus/flanger, phaser, auto-wah, ring modulator, distortion, echo, and reverb.",
      feat_1_meta: "Automatic sample-rate resampling",
      feat_2_title: "Instant Global Hotkey",
      feat_2_desc:
        "Switch between processed and original voice with F9 by default, in Toggle or Hold mode. The shortcut works from the tray when registered globally. On Wayland, registration depends on the desktop portal.",
      feat_3_title: "Routing for Discord, OBS & Games",
      feat_3_desc:
        "In Discord, OBS, or your game, select CABLE Output on Windows. On Linux, select the virtual microphone created by VoxCraft: CABLE Output (voxcraft-output in v2.3.4).",
      presets_kicker: "02. Built-in Library",
      presets_title: "24 factory voice presets plus unlimited custom profiles.",
      bank_all: "All (24)",
      bank_0: "Studio & Modulation",
      bank_1: "Characters",
      bank_2: "Sci-Fi & Radio",
      dl_kicker: "03. Releases & Installation",
      dl_title: "Get the latest build for your operating system.",
      dl_lead:
        "Every GitHub release ships versioned Windows installers alongside native .deb and .rpm packages for Linux.",
      tab_source: "Source Code",
      dl_all_releases: "Release History",
      copy_cmd: "Copy",
      copied_cmd: "Copied",
      footer_note: "Native Python desktop voice modulator",
    },
    es: {
      skip_content: "Saltar al contenido",
      nav_pipeline: "Cadena DSP",
      nav_presets: "Presets",
      nav_download: "Descargar",
      nav_cta: "Descargar",
      hero_os: "Windows y Linux (.deb / .rpm)",
      hero_license: "Código Abierto",
      hero_title: "Modulación de voz en tiempo real con motor DSP nativo.",
      hero_subtitle:
        "Transforma tu micrófono en Discord, OBS o juegos sin suscripciones ni nube, con control total sobre Pitch, Vocoder, Ecualizador de 5 bandas y dinámica de estudio.",
      hero_primary_cta: "Descargar VoxCraft Studio",
      hero_secondary_cta: "Explorar Cadena DSP",
      spec_latency_label: "Bloque mínimo",
      spec_presets_label: "Presets incluidos",
      spec_presets_val: "24 voces + custom",
      spec_privacy_label: "Ejecución",
      spec_privacy_val: "100% local / offline",
      hero_caption: "WASAPI, DirectSound y PipeWire / ALSA",
      pipe_kicker: "01. Arquitectura de Audio",
      pipe_title: "Diseñado para voz limpia, baja latencia y estabilidad de escritorio.",
      stage_1_label: "Captura y Limpieza",
      stage_2_label: "Dinámica y EQ",
      stage_3_label: "Tono y Vocoder",
      stage_4_label: "Modulación y Espacio",
      stage_5_label: "Salida Virtual",
      feat_1_title: "Cadena DSP en tiempo real sin nube",
      feat_1_desc:
        "Procesamiento por bloques con NumPy y SciPy, supresión espectral adaptativa y puerta de ruido en Python, compresor RMS, Pitch Shifter, Frequency Shifter, vocoder, ecualizador de 5 bandas con HPF/LPF, Chorus/Flanger, Phaser, Auto-Wah, Ring Modulator, distorsión, eco y reverberación.",
      feat_1_meta: "Resampling automático entre dispositivos",
      feat_2_title: "Atajo Global Instantáneo",
      feat_2_desc:
        "Alterna entre voz con efectos y voz original con F9 de forma predeterminada, en modo Alternar o Mantener. El atajo funciona desde la bandeja si está registrado como global. En Wayland, el registro depende del portal del escritorio.",
      feat_3_title: "Listo para Discord, OBS y Juegos",
      feat_3_desc:
        "En Discord, OBS o tu juego, selecciona CABLE Output en Windows. En Linux, selecciona el micrófono virtual creado por VoxCraft: CABLE Output (voxcraft-output en v2.3.4).",
      presets_kicker: "02. Biblioteca Nativa",
      presets_title: "24 presets integrados y voces personalizadas ilimitadas.",
      bank_all: "Todos (24)",
      bank_0: "Estudio y Modulación",
      bank_1: "Personajes",
      bank_2: "Sci-Fi y Radio",
      dl_kicker: "03. Instalación y Releases",
      dl_title: "Descarga la versión más reciente para tu sistema.",
      dl_lead:
        "Cada release publica instaladores versionados para Windows y paquetes nativos .deb y .rpm para Linux.",
      tab_source: "Código Fuente",
      dl_all_releases: "Historial de Releases",
      copy_cmd: "Copiar",
      copied_cmd: "Copiado",
      footer_note: "Modulador de voz de escritorio nativo en Python",
    },
  };

  const state = {
    lang: "pt",
    theme: "oled",
    platform: "windows",
    stage: 0,
    bank: "all",
    version: DEFAULT_VERSION,
    tag: `v${DEFAULT_VERSION}`,
    assets: {},
  };

  try {
    const savedTheme = localStorage.getItem("voxcraft_pages_theme");
    const savedLang = localStorage.getItem("voxcraft_pages_lang");
    if (savedTheme && ["oled", "light"].includes(savedTheme)) state.theme = savedTheme;
    if (savedLang && ["pt", "en", "es"].includes(savedLang)) state.lang = savedLang;
  } catch {
    // Ignora caso storage esteja restrito
  }

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function t(key) {
    return (COPY[state.lang] && COPY[state.lang][key]) || COPY.pt[key] || key;
  }

  let copyTimer = null;

  function applyTheme(theme) {
    const resolvedTheme = ["oled", "light"].includes(theme) ? theme : "oled";
    state.theme = resolvedTheme;
    document.documentElement.setAttribute("data-theme", resolvedTheme);
    $$("[data-theme-choice]").forEach((btn) => {
      const active = btn.dataset.themeChoice === resolvedTheme;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    try {
      localStorage.setItem("voxcraft_pages_theme", resolvedTheme);
    } catch {}
  }

  function applyLanguage(lang) {
    state.lang = lang;
    document.documentElement.lang = lang === "pt" ? "pt-BR" : lang;
    $$("[data-lang-choice]").forEach((btn) => {
      const active = btn.dataset.langChoice === lang;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    $$("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = t(k);
    });
    renderPipelineStage();
    renderPresetShowcase();
    renderDownloadCard();
    try {
      localStorage.setItem("voxcraft_pages_lang", lang);
    } catch {}
  }

  function renderPipelineStage() {
    const stage = PIPELINE_STAGES[state.stage] || PIPELINE_STAGES[0];
    const titleEl = $("#signalDetailTitle");
    const descEl = $("#signalDetailDesc");
    const modEl = $("#signalDetailModules");
    if (titleEl) titleEl.textContent = stage.title[state.lang] || stage.title.pt;
    if (descEl) descEl.textContent = stage.desc[state.lang] || stage.desc.pt;
    if (modEl) modEl.textContent = stage.modules;
  }

  function renderPresetShowcase() {
    const grid = $("#presetShowcaseGrid");
    if (!grid) return;
    grid.innerHTML = "";
    const filterIdx = state.bank === "all" ? null : Number(state.bank);
    const groups = filterIdx === null ? PRESET_GROUPS : [PRESET_GROUPS[filterIdx]].filter(Boolean);
    grid.classList.toggle("is-single", groups.length === 1);

    let runningIndex = filterIdx === null ? 1 : filterIdx * 8 + 1;
    groups.forEach((group) => {
      const col = document.createElement("article");
      col.className = "preset-bank-col";
      const h3 = document.createElement("h3");
      h3.textContent = group.title[state.lang] || group.title.pt;
      const ul = document.createElement("ul");
      ul.className = "preset-items";

      group.items.forEach((it) => {
        const li = document.createElement("li");
        const left = document.createElement("span");
        left.className = "preset-item-name";
        const num = document.createElement("span");
        num.className = "preset-num mono tabular";
        num.textContent = String(runningIndex).padStart(2, "0");
        runningIndex += 1;

        const nameSpan = document.createElement("span");
        nameSpan.textContent = it.name;
        left.append(num, nameSpan);

        const tag = document.createElement("span");
        tag.className = "preset-tag mono tabular";
        tag.textContent = it.tag;
        li.append(left, tag);
        ul.appendChild(li);
      });

      col.append(h3, ul);
      grid.appendChild(col);
    });
  }

  function resolveAssetUrl(prefix, fallbackName) {
    const found = state.assets[prefix];
    if (found && found.url) return found;
    return {
      name: fallbackName,
      url: `https://github.com/${REPO}/releases/latest/download/${fallbackName}`,
    };
  }

  function renderDownloadCard() {
    const v = state.version;
    const tag = state.tag;
    const plat = state.platform;

    const headingEl = $("#dlHeading");
    const metaEl = $("#dlMetaLine");
    const descEl = $("#dlDescription");
    const actionsEl = $("#dlActionButtons");
    const cmdCodeEl = $("#dlCmdCode");
    const copyBtn = $("#dlCopyBtn");

    if (copyTimer) {
      clearTimeout(copyTimer);
      copyTimer = null;
    }
    copyBtn.textContent = t("copy_cmd");
    actionsEl.innerHTML = "";

    const debAsset = resolveAssetUrl("deb", `voxcraft-studio_${v}_amd64.deb`);
    const rpmAsset = resolveAssetUrl("rpm", `voxcraft-studio-${v}-1.x86_64.rpm`);

    const specs = {
      windows: {
        title: {
          pt: "Instalador Windows",
          en: "Windows Installer",
          es: "Instalador Windows",
        },
        meta: {
          pt: `${tag} · Windows 10 / 11 (x64)`,
          en: `${tag} · Windows 10 / 11 (x64)`,
          es: `${tag} · Windows 10 / 11 (x64)`,
        },
        desc: {
          pt: "Execute o instalador. Se o VB-Audio Virtual Cable não estiver presente, o instalador o baixa e pede autorização de administrador. No Discord, selecione CABLE Output como microfone.",
          en: "Run the installer. If VB-Audio Virtual Cable is missing, the installer downloads it and asks for administrator approval. In Discord, select CABLE Output as your microphone.",
          es: "Ejecuta el instalador. Si falta VB-Audio Virtual Cable, el instalador lo descarga y solicita autorización de administrador. En Discord, selecciona CABLE Output como micrófono.",
        },
        buttons: [
          {
            primary: true,
            label: {
              pt: `Baixar Setup v${v} (.exe)`,
              en: `Download Setup v${v} (.exe)`,
              es: `Descargar Setup v${v} (.exe)`,
            },
            asset: resolveAssetUrl("VoxCraftStudio_Setup", `VoxCraftStudio_Setup_v${v}.exe`),
          },
        ],
      },
      deb: {
        title: {
          pt: "Pacote Linux Debian / Ubuntu (.deb)",
          en: "Debian / Ubuntu Linux Package (.deb)",
          es: "Paquete Linux Debian / Ubuntu (.deb)",
        },
        meta: {
          pt: `${tag} · amd64 · libportaudio2`,
          en: `${tag} · amd64 · libportaudio2`,
          es: `${tag} · amd64 · libportaudio2`,
        },
        desc: {
          pt: "Empacotado com atalho no menu de aplicativos e ícone nativo para GNOME, KDE e XFCE.",
          en: "Packaged with desktop launcher entry and native icon for GNOME, KDE, and XFCE.",
          es: "Empaquetado con acceso directo en el menú de aplicaciones e icono nativo para GNOME, KDE y XFCE.",
        },
        buttons: [
          {
            primary: true,
            label: {
              pt: `Baixar ${debAsset.name}`,
              en: `Download ${debAsset.name}`,
              es: `Descargar ${debAsset.name}`,
            },
            asset: debAsset,
          },
        ],
        cmd: `sudo apt install ./${debAsset.name}`,
      },
      rpm: {
        title: {
          pt: "Pacote Linux Fedora / RHEL (.rpm)",
          en: "Fedora / RHEL Package (.rpm)",
          es: "Paquete Linux Fedora / RHEL (.rpm)",
        },
        meta: {
          pt: `${tag} · x86_64 · portaudio`,
          en: `${tag} · x86_64 · portaudio`,
          es: `${tag} · x86_64 · portaudio`,
        },
        desc: {
          pt: "Pacote desktop com core de áudio incluso, pronto para instalar via DNF com suporte a PipeWire/PulseAudio.",
          en: "Desktop package with the audio core included, ready to install with DNF on PipeWire or PulseAudio setups.",
          es: "Compilado de forma nativa para instalar con DNF sobre PipeWire o PulseAudio.",
        },
        buttons: [
          {
            primary: true,
            label: {
              pt: `Baixar ${rpmAsset.name}`,
              en: `Download ${rpmAsset.name}`,
              es: `Descargar ${rpmAsset.name}`,
            },
            asset: rpmAsset,
          },
        ],
        cmd: `sudo dnf install ./${rpmAsset.name}`,
      },
      source: {
        title: {
          pt: "Executar pelo código-fonte",
          en: "Run from Source",
          es: "Ejecutar desde el código fuente",
        },
        meta: {
          pt: `${tag} · Python · Node.js · Rust / Tauri`,
          en: `${tag} · Python · Node.js · Rust / Tauri`,
          es: `${tag} · Python · Node.js · Rust / Tauri`,
        },
        desc: {
          pt: "Clone o repositório oficial, instale os pré-requisitos do Tauri e use os scripts de desenvolvimento.",
          en: "Clone the official repository, install the Tauri prerequisites, and use the development scripts.",
          es: "Clona el repositorio oficial, instala los requisitos de Tauri y usa los scripts de desarrollo.",
        },
        buttons: [
          {
            primary: true,
            label: {
              pt: "Abrir Repositório no GitHub",
              en: "Open GitHub Repository",
              es: "Abrir Repositorio en GitHub",
            },
            asset: { url: `https://github.com/${REPO}` },
          },
        ],
        cmd: `git clone https://github.com/${REPO}.git && cd voxcraft && python scripts/install.py && python scripts/dev.py`,
      },
    };

    const cfg = specs[plat] || specs.windows;
    headingEl.textContent = cfg.title[state.lang] || cfg.title.pt;
    metaEl.textContent = cfg.meta[state.lang] || cfg.meta.pt;
    descEl.textContent = cfg.desc[state.lang] || cfg.desc.pt;
    $("#dlCmdWrap").hidden = !cfg.cmd;
    cmdCodeEl.textContent = cfg.cmd ?? "";

    cfg.buttons.forEach((b) => {
      const a = document.createElement("a");
      a.href = b.asset.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.className = b.primary ? "btn btn-primary" : "btn btn-secondary";
      a.textContent = b.label[state.lang] || b.label.pt;
      actionsEl.appendChild(a);
    });
  }

  async function syncLatestRelease() {
    try {
      const res = await fetch(`https://api.github.com/repos/${REPO}/releases/latest`, {
        headers: { Accept: "application/vnd.github+json" },
      });
      if (!res.ok) return;
      const data = await res.json();
      if (!data || !data.tag_name) return;
      const tag = String(data.tag_name).trim();
      const ver = tag.replace(/^v/i, "");
      const mapped = {};
      (data.assets || []).forEach((asset) => {
        const name = String(asset.name || "");
        const url = String(asset.browser_download_url || "");
        if (!url) return;
        if (name.includes("Setup") && name.endsWith(".exe")) mapped.VoxCraftStudio_Setup = { name, url };
        else if (name.endsWith(".deb")) mapped.deb = { name, url };
        else if (name.endsWith(".rpm")) mapped.rpm = { name, url };
      });
      state.tag = tag;
      state.version = ver;
      state.assets = mapped;
      const verEl = $("#releaseVersionText");
      if (verEl) verEl.textContent = tag;
      const relLink = $("#dlReleaseTagLink");
      if (relLink && data.html_url) relLink.href = data.html_url;
      renderDownloadCard();
    } catch {
      // Mantém a versão padrão caso a API esteja indisponível.
    }
  }

  function initEvents() {
    const mobileBtn = $("#mobileMenuBtn");
    const mobileDrawer = $("#mobileDrawer");
    if (mobileBtn && mobileDrawer) {
      mobileBtn.addEventListener("click", () => {
        const open = mobileDrawer.hidden;
        mobileDrawer.hidden = !open;
        mobileBtn.setAttribute("aria-expanded", open ? "true" : "false");
      });
      mobileDrawer.querySelectorAll("a").forEach((a) => {
        a.addEventListener("click", () => {
          mobileDrawer.hidden = true;
          mobileBtn.setAttribute("aria-expanded", "false");
        });
      });
    }

    $$(".stage-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.stage = Number(btn.dataset.stage) || 0;
        $$(".stage-btn").forEach((el) => {
          const active = el === btn;
          el.classList.toggle("active", active);
          el.setAttribute("aria-selected", active ? "true" : "false");
        });
        renderPipelineStage();
      });
    });

    $$(".bank-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.bank = btn.dataset.bank || "all";
        $$(".bank-tab").forEach((el) => {
          const active = el === btn;
          el.classList.toggle("active", active);
          el.setAttribute("aria-selected", active ? "true" : "false");
        });
        renderPresetShowcase();
      });
    });

    $$("[data-theme-choice]").forEach((btn) => {
      btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice));
    });

    $$("[data-lang-choice]").forEach((btn) => {
      btn.addEventListener("click", () => applyLanguage(btn.dataset.langChoice));
    });

    $$(".plat-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.platform = tab.dataset.platform;
        $$(".plat-tab").forEach((tEl) => {
          const active = tEl === tab;
          tEl.classList.toggle("active", active);
          tEl.setAttribute("aria-selected", active ? "true" : "false");
        });
        renderDownloadCard();
      });
    });

    $("#dlCopyBtn").addEventListener("click", async () => {
      const text = $("#dlCmdCode").textContent || "";
      let copied = false;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          copied = true;
        }
      } catch {
        copied = false;
      }
      if (!copied) {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        try {
          copied = document.execCommand("copy");
        } catch {
          copied = false;
        }
        document.body.removeChild(ta);
      }
      if (copied) {
        if (copyTimer) clearTimeout(copyTimer);
        $("#dlCopyBtn").textContent = t("copied_cmd");
        copyTimer = setTimeout(() => {
          $("#dlCopyBtn").textContent = t("copy_cmd");
          copyTimer = null;
        }, 1600);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initEvents();
    applyTheme(state.theme);
    applyLanguage(state.lang);
    syncLatestRelease();
  });
})();
