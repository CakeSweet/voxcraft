import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { setupHotkeyFeedback } from "./hotkey-feedback.js";
import {
    HOTKEY_MODIFIER_ORDER,
    eventHotkeyKey,
    formatHotkey,
    hotkeyModifiersFromEvent,
    hotkeyParts,
    isBrowserNavigationMouseButton,
    isMouseHotkey,
    matchesHotkeyEvent,
    modifierKeyFromEvent,
    mouseButtonTokenFromEvent,
    normalizeHotkey,
    normalizeHotkeyKey,
    normalizeOptionalHotkey,
} from "./hotkey-logic.js";
import {
    beginHotkeyPress,
    clampPttDelayMs,
    completeHotkeyRelease,
    createPttState,
    mergePresetAppliedParams,
    planHotkeyRelease,
} from "./ptt-logic.js";
import { setupCustomScrollbars } from "./scrollbar.js";
import {
    THEMES,
    THEME_GROUPS,
    getThemeMeta,
    resolveThemeId,
} from "./themes.js";
import { setupUpdater } from "./updates.js";
import { setupWindowControls } from "./window-controls.js";

const TEXT = {
    pt: {
        cancel: "Cancelar", notice: "Aviso",
        preset: "Preset", current_config: "Configuração atual", save: "Salvar", delete: "Excluir",
        settings: "Configurações", update: "Atualizar", original_voice: "Voz Original",
        audio_section: "Áudio", microphone: "Microfone",
        output: "Destino da voz filtrada", status_label: "Status", monitor_voice: "Escutar minha voz",
        latency: "Latência", lat_ultra: "Ultra (256)", lat_low: "Baixa (512)", lat_stable: "Estável (1024)",
        refresh_devices: "Atualizar Dispositivos",
        loading_devices: "Listando dispositivos…", stopped: "Parado", hotkey_section: "Atalho", enable_hotkey: "Ativar atalho",
        define_key: "Definir atalho",
        hotkey_local_only: "Atalho global indisponível. Funciona apenas com a janela focada.",
        hold_key: "Segurar tecla", ptt_release_delay: "Perdurar eco (PTT)",
        levels_section: "Níveis", input_lbl: "Entrada", output_lbl: "Saída",
        dynamics_section: "Dinâmica & Ganho", input_gain: "Ganho de Entrada",
        noise_suppression: "Supressão de Ruído",
        noise_suppression_level: "Intensidade da Supressão",
        echo_cancellation: "Cancelamento de Eco",
        echo_cancellation_level: "Intensidade do Cancelamento de Eco",
        suppression_level_0: "Leve", suppression_level_1: "Moderada",
        suppression_level_2: "Forte", suppression_level_3: "Máxima",
        gate_thresh: "Limite do Noise Gate",
        output_gate_thresh: "Noise Gate Reverso (Corte de Pico)",
        compressor: "Compressor", comp_thresh: "Limite Compressor", output_vol: "Volume de Saída",
        tab_pitch: "Tom & Vocoder", tab_eq: "Equalizador", tab_mod: "Modulação", tab_fx: "Robô & Distorção",
        tab_space: "Eco & Reverb", tab_mixer: "Mixer", pitch_shift: "Alterar Tom (Pitch)", semitones: "Semitons",
        fine_tune: "Ajuste Fino", mix: "Mistura", freq_shift: "Frequency Shifter", shift_hz: "Deslocamento",
        vocoder: "Vocoder", carrier: "Portadora", base_freq: "Frequência Base", smoothness: "Suavidade",
        equalizer: "Equalizador", reset_eq: "Zerar EQ", eq_flat: "EQ Desativado (Flat)", hpf: "Passa-Altas (HPF)",
        lpf: "Passa-Baixas (LPF)", frequency: "Frequência", eq_b1: "Grave\n120 Hz", eq_b2: "Méd-Grave\n400 Hz",
        eq_b3: "Presença\n1.2 kHz", eq_b4: "Brilho\n3.5 kHz", eq_b5: "Agudo\n7.5 kHz",
        phaser: "Phaser", wah: "Wah-Wah", stages: "Estágios", lfo_speed: "Velocidade LFO", depth: "Profundidade",
        feedback: "Feedback", lfo_freq: "Frequência LFO", resonance: "Ressonância (Q)",
        chorus_flanger: "Chorus & Flanger", base_delay: "Atraso Base", modulation: "Modulação",
        waveform: "Forma de Onda", intensity: "Intensidade", tremolo: "Tremolo",
        ring_mod: "Ring Modulator (Robô)", ring_mod_short: "Ring Modulator", carrier_freq: "Frequência Portadora",
        dist_bit: "Distorção & Bitcrusher", drive_sat: "Drive / Saturação", resolution: "Resolução",
        downsample: "Downsample", echo_delay: "Eco / Delay", delay: "Atraso", echo_vol: "Volume do Eco",
        reverb: "Reverb", room_size: "Tamanho da Sala", damping: "Abafamento", effects_chain: "Cadeia de Efeitos",
        reset_effects: "Resetar Efeitos", wave_sine: "Senoide", wave_tri: "Triangular", wave_sq: "Quadrada",
        wave_saw: "Dente de Serra", wave_chord: "Acorde", wave_whisper: "Sussurro (Ruído)",
        settings_title: "Configurações", appearance_section: "Aparência", theme_label: "Tema",
        theme_group_dark: "Escuros", theme_group_light: "Claros", theme_group_contrast: "Alto Contraste",
        theme_oled: "Dark Puro (OLED)", theme_graphite: "Estúdio Grafite",
        theme_midnight: "Meia-Noite Índigo", theme_emerald: "Floresta Noturna",
        theme_crimson: "Carmesim Pro", theme_synthwave: "Neon Synth",
        theme_terminal: "Terminal Fósforo", theme_nordic: "Nórdico Gelo",
        theme_light: "Claro (Light)", theme_paper: "Papel Quente",
        theme_mint: "Menta Studio", theme_lavender: "Lavanda Névoa",
        theme_high_contrast_dark: "Contraste Escuro", theme_high_contrast_light: "Contraste Claro",
        language_label: "Idioma", close: "Fechar",
        system_section: "Sistema", startup_label: "Iniciar com o sistema",
        startup_label_windows: "Iniciar com o Windows",
        startup_err: "Não foi possível alterar a inicialização com o sistema",
        minimize_window: "Minimizar", maximize_window: "Maximizar", restore_window: "Restaurar",
        close_window: "Fechar para a bandeja",
        upd_header: "Atualização do VoxCraft Studio", upd_check_btn: "Verificar",
        no_devices: "Nenhum dispositivo encontrado", audio_starting: "Iniciando áudio…", audio_started: "Áudio ativo",
        devices_refreshed: "Dispositivos atualizados.", core_unavailable: "Core Python indisponível",
        core_starting: "Preparando o motor de áudio…",
        browser_mode: "Abra pelo Tauri para controlar o core Python.", save_preset_prompt: "Nome para este preset:",
        delete_preset_confirm: "Excluir o preset personalizado “{name}”?", preset_saved: "Preset salvo.",
        preset_deleted: "Preset excluído.", only_custom_delete: "Somente presets personalizados podem ser excluídos.",
        audio_error: "Erro ao iniciar o áudio", key_capture: "Pressione a combinação… (Esc cancela)",
        reset_confirm: "Restaurar todos os efeitos para o preset Normal?", current_audio: "Configuração atual",
        start_required_devices: "Selecione uma entrada de áudio.",
        no_virtual_output: "Nenhum destino virtual detectado",
        virtual_output_required: "O destino virtual da voz filtrada não está disponível. O áudio não pode ser iniciado.",
        configure_virtual_output: "Configurar microfone virtual",
        virtual_output_setup_failed: "Não foi possível configurar a rota de áudio virtual automaticamente.",
        virtual_microphone_setup_failed: "O microfone virtual CABLE Output não está disponível. O áudio não pode ser iniciado.",
        tab_soundpad: "Soundpad",
        soundpad_add: "Enviar áudio",
        soundpad_stop_all: "Parar tudo",
        soundpad_search: "Buscar efeito sonoro…",
        soundpad_volume: "Volume do Soundpad",
        soundpad_monitor: "Ouvir efeitos",
        soundpad_set_shortcut: "Definir tecla",
        soundpad_clear_shortcut: "Remover atalho",
        soundpad_play: "Reproduzir",
        soundpad_stop: "Parar",
        soundpad_rename: "Renomear",
        soundpad_rename_prompt: "Novo nome para este efeito sonoro:",
        soundpad_trim: "Cortar",
        soundpad_delete: "Excluir",
        soundpad_delete_confirm: "Excluir o efeito sonoro “{name}”?",
        soundpad_empty_title: "Sua biblioteca de Soundpad está vazia",
        soundpad_empty_hint: "Envie arquivos MP3, WAV, OGG, FLAC ou M4A, ou arraste-os aqui. Configure uma tecla ou combinação como Alt+1 ou Ctrl+2 para reproduzir.",
        soundpad_no_results: "Nenhum efeito corresponde à busca.",
        soundpad_trim_title: "Cortar efeito sonoro",
        soundpad_trim_selection: "Seleção",
        soundpad_trim_start: "Início",
        soundpad_trim_end: "Fim",
        soundpad_preview: "Prévia",
        soundpad_preview_stop: "Parar prévia",
        soundpad_trim_save: "Aplicar corte",
        soundpad_decode_error: "Não foi possível decodificar o arquivo “{name}”.",
        soundpad_too_long: "“{name}” excede o limite de 3 minutos.",
        soundpad_hotkey_conflict: "Este atalho já está em uso em Voz Original.",
        soundpad_shortcut_unavailable: "Atalhos sem suporte global funcionam com a janela focada.",
        soundpad_uploading: "Processando áudio…",
    },
    en: {
        cancel: "Cancel", notice: "Notice",
        preset: "Preset", current_config: "Current configuration", save: "Save", delete: "Delete",
        settings: "Settings", update: "Update", original_voice: "Original Voice",
        audio_section: "Audio", microphone: "Microphone",
        output: "Filtered voice destination", status_label: "Status", monitor_voice: "Hear my voice",
        latency: "Latency", lat_ultra: "Ultra (256)", lat_low: "Low (512)", lat_stable: "Stable (1024)",
        refresh_devices: "Refresh Devices",
        loading_devices: "Listing devices…", stopped: "Stopped", hotkey_section: "Hotkey", enable_hotkey: "Enable hotkey",
        define_key: "Set shortcut",
        hotkey_local_only: "Global shortcut unavailable. It only works while the window is focused.",
        hold_key: "Hold key", ptt_release_delay: "Echo linger (PTT)",
        levels_section: "Levels", input_lbl: "Input", output_lbl: "Output",
        dynamics_section: "Dynamics & Gain", input_gain: "Input Gain",
        noise_suppression: "Noise Suppression",
        noise_suppression_level: "Suppression strength",
        echo_cancellation: "Echo Cancellation",
        echo_cancellation_level: "Echo cancellation strength",
        suppression_level_0: "Light", suppression_level_1: "Moderate",
        suppression_level_2: "Strong", suppression_level_3: "Maximum",
        gate_thresh: "Noise Gate threshold",
        output_gate_thresh: "Reverse Noise Gate (Peak Cutoff)",
        compressor: "Compressor", comp_thresh: "Compressor Threshold", output_vol: "Output Volume",
        tab_pitch: "Pitch & Vocoder", tab_eq: "Equalizer", tab_mod: "Modulation", tab_fx: "Robot & Distortion",
        tab_space: "Echo & Reverb", tab_mixer: "Mixer", pitch_shift: "Pitch Shifter", semitones: "Semitones",
        fine_tune: "Fine Tune", mix: "Mix", freq_shift: "Frequency Shifter", shift_hz: "Shift",
        vocoder: "Vocoder", carrier: "Carrier", base_freq: "Base Frequency", smoothness: "Smoothness",
        equalizer: "Equalizer", reset_eq: "Reset EQ", eq_flat: "EQ Disabled (Flat)", hpf: "High-Pass (HPF)",
        lpf: "Low-Pass (LPF)", frequency: "Frequency", eq_b1: "Bass\n120 Hz", eq_b2: "Low-Mid\n400 Hz",
        eq_b3: "Presence\n1.2 kHz", eq_b4: "Brilliance\n3.5 kHz", eq_b5: "Treble\n7.5 kHz",
        phaser: "Phaser", wah: "Wah-Wah", stages: "Stages", lfo_speed: "LFO Speed", depth: "Depth",
        feedback: "Feedback", lfo_freq: "LFO Frequency", resonance: "Resonance (Q)",
        chorus_flanger: "Chorus & Flanger", base_delay: "Base Delay", modulation: "Modulation",
        waveform: "Waveform", intensity: "Intensity", tremolo: "Tremolo",
        ring_mod: "Ring Modulator (Robot)", ring_mod_short: "Ring Modulator", carrier_freq: "Carrier Frequency",
        dist_bit: "Distortion & Bitcrusher", drive_sat: "Drive / Saturation", resolution: "Resolution",
        downsample: "Downsample", echo_delay: "Echo / Delay", delay: "Delay", echo_vol: "Echo Level",
        reverb: "Reverb", room_size: "Room Size", damping: "Damping", effects_chain: "Effects Chain",
        reset_effects: "Reset Effects", wave_sine: "Sine", wave_tri: "Triangle", wave_sq: "Square",
        wave_saw: "Sawtooth", wave_chord: "Chord", wave_whisper: "Whisper (Noise)",
        settings_title: "Settings", appearance_section: "Appearance", theme_label: "Theme",
        theme_group_dark: "Dark", theme_group_light: "Light", theme_group_contrast: "High Contrast",
        theme_oled: "Pure Dark (OLED)", theme_graphite: "Graphite Studio",
        theme_midnight: "Midnight Indigo", theme_emerald: "Night Forest",
        theme_crimson: "Crimson Pro", theme_synthwave: "Neon Synth",
        theme_terminal: "Phosphor Terminal", theme_nordic: "Nordic Frost",
        theme_light: "Light", theme_paper: "Warm Paper",
        theme_mint: "Mint Studio", theme_lavender: "Lavender Mist",
        theme_high_contrast_dark: "High Contrast Dark", theme_high_contrast_light: "High Contrast Light",
        language_label: "Language", close: "Close",
        system_section: "System", startup_label: "Start with system",
        startup_label_windows: "Start with Windows",
        startup_err: "Could not change startup setting",
        minimize_window: "Minimize", maximize_window: "Maximize", restore_window: "Restore",
        close_window: "Close to tray",
        upd_header: "VoxCraft Studio Update", upd_check_btn: "Check",
        no_devices: "No devices found", audio_starting: "Starting audio…", audio_started: "Audio active",
        devices_refreshed: "Devices updated.", core_unavailable: "Python core unavailable",
        core_starting: "Preparing the audio engine…",
        browser_mode: "Open the Tauri app to control the Python core.", save_preset_prompt: "Name this preset:",
        delete_preset_confirm: "Delete custom preset “{name}”?", preset_saved: "Preset saved.",
        preset_deleted: "Preset deleted.", only_custom_delete: "Only custom presets can be deleted.",
        audio_error: "Audio start error", key_capture: "Press a shortcut… (Esc cancels)",
        reset_confirm: "Reset all effects to the Normal preset?", current_audio: "Current configuration",
        start_required_devices: "Select an input device.",
        no_virtual_output: "No virtual output detected",
        virtual_output_required: "The virtual destination for processed voice is unavailable. Audio cannot start.",
        configure_virtual_output: "Configure virtual microphone",
        virtual_output_setup_failed: "Could not configure the virtual audio route automatically.",
        virtual_microphone_setup_failed: "The CABLE Output virtual microphone is unavailable. Audio cannot start.",
        tab_soundpad: "Soundpad",
        soundpad_add: "Add audio",
        soundpad_stop_all: "Stop all",
        soundpad_search: "Search sound effect…",
        soundpad_volume: "Soundpad Volume",
        soundpad_monitor: "Hear effects",
        soundpad_set_shortcut: "Set shortcut",
        soundpad_clear_shortcut: "Clear shortcut",
        soundpad_play: "Play",
        soundpad_stop: "Stop",
        soundpad_rename: "Rename",
        soundpad_rename_prompt: "New name for this sound effect:",
        soundpad_trim: "Trim",
        soundpad_delete: "Delete",
        soundpad_delete_confirm: "Delete sound effect “{name}”?",
        soundpad_empty_title: "Your Soundpad library is empty",
        soundpad_empty_hint: "Upload MP3, WAV, OGG, FLAC, or M4A files, or drag them here. Assign any single key or combo like Alt+1 or Ctrl+2 to trigger playback.",
        soundpad_no_results: "No sound effects match your search.",
        soundpad_trim_title: "Trim sound effect",
        soundpad_trim_selection: "Selection",
        soundpad_trim_start: "Start",
        soundpad_trim_end: "End",
        soundpad_preview: "Preview",
        soundpad_preview_stop: "Stop preview",
        soundpad_trim_save: "Apply trim",
        soundpad_decode_error: "Could not decode “{name}”.",
        soundpad_too_long: "“{name}” exceeds the 3-minute limit.",
        soundpad_hotkey_conflict: "This shortcut is already used by Original Voice.",
        soundpad_shortcut_unavailable: "Shortcuts without global support work while the window is focused.",
        soundpad_uploading: "Processing audio…",
    },
    es: {
        cancel: "Cancelar", notice: "Aviso",
        preset: "Preset", current_config: "Configuración actual", save: "Guardar", delete: "Eliminar",
        settings: "Configuración", update: "Actualizar", original_voice: "Voz Original",
        audio_section: "Audio", microphone: "Micrófono",
        output: "Destino de la voz filtrada", status_label: "Estado", monitor_voice: "Escuchar mi voz",
        latency: "Latencia", lat_ultra: "Ultra (256)", lat_low: "Baja (512)", lat_stable: "Estable (1024)",
        refresh_devices: "Actualizar Dispositivos",
        loading_devices: "Listando dispositivos…", stopped: "Detenido", hotkey_section: "Atajo", enable_hotkey: "Activar atajo",
        define_key: "Asignar atajo",
        hotkey_local_only: "Atajo global no disponible. Solo funciona con la ventana enfocada.",
        hold_key: "Mantener tecla", ptt_release_delay: "Eco al soltar (PTT)",
        levels_section: "Niveles", input_lbl: "Entrada", output_lbl: "Salida",
        dynamics_section: "Dinámica y Ganancia", input_gain: "Ganancia de Entrada",
        noise_suppression: "Supresión de Ruido",
        noise_suppression_level: "Intensidad de supresión",
        echo_cancellation: "Cancelación de Eco",
        echo_cancellation_level: "Intensidad de cancelación de eco",
        suppression_level_0: "Leve", suppression_level_1: "Moderada",
        suppression_level_2: "Fuerte", suppression_level_3: "Máxima",
        gate_thresh: "Umbral del Noise Gate",
        output_gate_thresh: "Noise Gate Inverso (Corte de Pico)",
        compressor: "Compresor", comp_thresh: "Umbral del Compresor", output_vol: "Volumen de Salida",
        tab_pitch: "Tono y Vocoder", tab_eq: "Ecualizador", tab_mod: "Modulación", tab_fx: "Robot y Distorsión",
        tab_space: "Eco y Reverb", tab_mixer: "Mezclador", pitch_shift: "Cambiar Tono (Pitch)", semitones: "Semitonos",
        fine_tune: "Ajuste Fino", mix: "Mezcla", freq_shift: "Frequency Shifter", shift_hz: "Desplazamiento",
        vocoder: "Vocoder", carrier: "Portadora", base_freq: "Frecuencia Base", smoothness: "Suavidad",
        equalizer: "Ecualizador", reset_eq: "Reiniciar EQ", eq_flat: "EQ Desactivado (Plano)", hpf: "Pasa-Altos (HPF)",
        lpf: "Pasa-Bajos (LPF)", frequency: "Frecuencia", eq_b1: "Graves\n120 Hz", eq_b2: "Med-Graves\n400 Hz",
        eq_b3: "Presencia\n1.2 kHz", eq_b4: "Brillo\n3.5 kHz", eq_b5: "Agudos\n7.5 kHz",
        phaser: "Phaser", wah: "Wah-Wah", stages: "Etapas", lfo_speed: "Velocidad LFO", depth: "Profundidad",
        feedback: "Feedback", lfo_freq: "Frecuencia LFO", resonance: "Resonancia (Q)",
        chorus_flanger: "Chorus y Flanger", base_delay: "Retardo Base", modulation: "Modulación",
        waveform: "Forma de Onda", intensity: "Intensidad", tremolo: "Tremolo",
        ring_mod: "Ring Modulator (Robot)", ring_mod_short: "Ring Modulator", carrier_freq: "Frecuencia Portadora",
        dist_bit: "Distorsión y Bitcrusher", drive_sat: "Drive / Saturación", resolution: "Resolución",
        downsample: "Downsample", echo_delay: "Eco / Delay", delay: "Retardo", echo_vol: "Volumen del Eco",
        reverb: "Reverb", room_size: "Tamaño de Sala", damping: "Amortiguación", effects_chain: "Cadena de Efectos",
        reset_effects: "Reiniciar Efectos", wave_sine: "Senoidal", wave_tri: "Triangular", wave_sq: "Cuadrada",
        wave_saw: "Diente de Sierra", wave_chord: "Acorde", wave_whisper: "Susurro (Ruido)",
        settings_title: "Configuración", appearance_section: "Apariencia", theme_label: "Tema",
        theme_group_dark: "Oscuros", theme_group_light: "Claros", theme_group_contrast: "Alto Contraste",
        theme_oled: "Dark Puro (OLED)", theme_graphite: "Estudio Grafito",
        theme_midnight: "Medianoche Índigo", theme_emerald: "Bosque Nocturno",
        theme_crimson: "Carmesí Pro", theme_synthwave: "Neon Synth",
        theme_terminal: "Terminal Fósforo", theme_nordic: "Nórdico Hielo",
        theme_light: "Claro (Light)", theme_paper: "Papel Cálido",
        theme_mint: "Menta Studio", theme_lavender: "Lavanda Niebla",
        theme_high_contrast_dark: "Contraste Oscuro", theme_high_contrast_light: "Contraste Claro",
        language_label: "Idioma", close: "Cerrar",
        system_section: "Sistema", startup_label: "Iniciar con el sistema",
        startup_label_windows: "Iniciar con Windows",
        startup_err: "No se pudo cambiar el inicio con el sistema",
        minimize_window: "Minimizar", maximize_window: "Maximizar", restore_window: "Restaurar",
        close_window: "Cerrar a la bandeja",
        upd_header: "Actualización de VoxCraft Studio", upd_check_btn: "Verificar",
        no_devices: "No se encontraron dispositivos", audio_starting: "Iniciando audio…", audio_started: "Audio activo",
        devices_refreshed: "Dispositivos actualizados.", core_unavailable: "Core Python no disponible",
        core_starting: "Preparando el motor de audio…",
        browser_mode: "Abre la aplicación Tauri para controlar el core Python.", save_preset_prompt: "Nombre para este preset:",
        delete_preset_confirm: "¿Eliminar el preset personalizado “{name}”?", preset_saved: "Preset guardado.",
        preset_deleted: "Preset eliminado.", only_custom_delete: "Solo se pueden eliminar presets personalizados.",
        audio_error: "Error al iniciar el audio", key_capture: "Pulsa la combinación… (Esc cancela)",
        reset_confirm: "¿Restablecer todos los efectos al preset Normal?", current_audio: "Configuración actual",
        start_required_devices: "Selecciona una entrada de audio.",
        no_virtual_output: "No se detectó una salida virtual",
        virtual_output_required: "El destino virtual de la voz procesada no está disponible. No se puede iniciar el audio.",
        configure_virtual_output: "Configurar micrófono virtual",
        virtual_output_setup_failed: "No se pudo configurar automáticamente la ruta de audio virtual.",
        virtual_microphone_setup_failed: "El micrófono virtual CABLE Output no está disponible. No se puede iniciar el audio.",
        tab_soundpad: "Soundpad",
        soundpad_add: "Subir audio",
        soundpad_stop_all: "Detener todo",
        soundpad_search: "Buscar efecto de sonido…",
        soundpad_volume: "Volumen del Soundpad",
        soundpad_monitor: "Escuchar efectos",
        soundpad_set_shortcut: "Asignar tecla",
        soundpad_clear_shortcut: "Quitar atajo",
        soundpad_play: "Reproducir",
        soundpad_stop: "Detener",
        soundpad_rename: "Renombrar",
        soundpad_rename_prompt: "Nuevo nombre para este efecto de sonido:",
        soundpad_trim: "Recortar",
        soundpad_delete: "Eliminar",
        soundpad_delete_confirm: "¿Eliminar el efecto de sonido “{name}”?",
        soundpad_empty_title: "Tu biblioteca de Soundpad está vacía",
        soundpad_empty_hint: "Sube archivos MP3, WAV, OGG, FLAC o M4A, o arrástralos aquí. Configura una tecla o combinación como Alt+1 o Ctrl+2 para reproducir.",
        soundpad_no_results: "Ningún efecto coincide con la búsqueda.",
        soundpad_trim_title: "Recortar efecto de sonido",
        soundpad_trim_selection: "Selección",
        soundpad_trim_start: "Inicio",
        soundpad_trim_end: "Fin",
        soundpad_preview: "Vista previa",
        soundpad_preview_stop: "Detener vista previa",
        soundpad_trim_save: "Aplicar recorte",
        soundpad_decode_error: "No se pudo decodificar “{name}”.",
        soundpad_too_long: "“{name}” supera el límite de 3 minutos.",
        soundpad_hotkey_conflict: "Este atajo ya está en uso en Voz Original.",
        soundpad_shortcut_unavailable: "Los atajos sin soporte global funcionan con la ventana enfocada.",
        soundpad_uploading: "Procesando audio…",
    },
};

const PARAMS_DEFAULT = {
    bypass: false, input_gain_db: 0, output_gain_db: 0,
    echo_cancellation_enabled: true, echo_cancellation_level: 2,
    noise_suppression_enabled: true, noise_suppression_level: 2, gate_threshold_db: -44,
    output_gate_threshold_db: 0,
    comp_enabled: true, comp_threshold_db: -18, pitch_enabled: false, pitch_semitones: 0, pitch_cents: 0,
    pitch_mix: 1, freq_shift_enabled: false, freq_shift_hz: 0, freq_shift_mix: 1, vocoder_enabled: false,
    vocoder_carrier: "Dente de Serra", vocoder_freq_hz: 110, vocoder_smooth: 0.45, vocoder_mix: 0.85,
    eq_enabled: true, eq_hpf_enabled: true, eq_hpf_hz: 80, eq_lpf_enabled: false, eq_lpf_hz: 12000,
    eq_band1_db: 0, eq_band2_db: 0, eq_band3_db: 0, eq_band4_db: 0, eq_band5_db: 0,
    chorus_enabled: false, chorus_rate_hz: 1.2, chorus_delay_ms: 14, chorus_depth_ms: 4.5,
    chorus_feedback: 0.25, chorus_mix: 0.5, phaser_enabled: false, phaser_stages: 6,
    phaser_freq_hz: 0.8, phaser_depth: 0.7, phaser_feedback: 0.45, phaser_mix: 0.6,
    wah_enabled: false, wah_freq_hz: 1.5, wah_depth: 0.75, wah_resonance: 2.8, wah_mix: 0.75,
    tremolo_enabled: false, tremolo_freq_hz: 6, tremolo_waveform: "Senoide", tremolo_depth: 0.65,
    ring_enabled: false, ring_freq_hz: 60, ring_waveform: "Senoide", ring_mix: 0.7,
    dist_enabled: false, dist_drive: 3, dist_bits: 16, dist_downsample: 1, dist_mix: 0.7,
    echo_enabled: false, echo_delay_ms: 220, echo_feedback: 0.35, echo_mix: 0.35, echo_linger_ms: 0,
    reverb_enabled: false, reverb_room: 0.6, reverb_damp: 0.45, reverb_mix: 0.3,
};

const slider = (param, label, min, max, step, unit, factor = 1, integer = false) => ({
    kind: "slider", param, label, min, max, step, unit, factor, integer,
});
const selector = (param, label, options) => ({ kind: "select", param, label, options });
const waveOptions = [
    { value: "Senoide", label: "wave_sine" },
    { value: "Triangular", label: "wave_tri" },
    { value: "Quadrada", label: "wave_sq" },
    { value: "Dente de Serra", label: "wave_saw" },
];

const GROUPS = {
    pitch: [
        {
            title: "pitch_shift", toggle: "pitch_enabled",
            controls: [
                slider("pitch_semitones", "semitones", -12, 12, 0.1, "st"),
                slider("pitch_cents", "fine_tune", -100, 100, 1, "ct"),
                slider("pitch_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
            quick: [-12, -5, -2, 0, 4, 7, 12].map((value) => ({
                label: `${value > 0 ? "+" : ""}${value} st`,
                patch: { pitch_enabled: value !== 0, pitch_semitones: value, pitch_cents: 0 },
            })),
        },
        {
            title: "freq_shift", toggle: "freq_shift_enabled",
            controls: [
                slider("freq_shift_hz", "shift_hz", -500, 500, 1, "Hz"),
                slider("freq_shift_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
            quick: [-120, -30, 0, 50, 180].map((value) => ({
                label: `${value > 0 ? "+" : ""}${value} Hz`,
                patch: { freq_shift_enabled: value !== 0, freq_shift_hz: value },
            })),
        },
        {
            title: "vocoder", toggle: "vocoder_enabled",
            controls: [
                selector("vocoder_carrier", "carrier", [
                    { value: "Dente de Serra", label: "wave_saw" },
                    { value: "Acorde", label: "wave_chord" },
                    { value: "Quadrada", label: "wave_sq" },
                    { value: "Sussurro (Ruído)", label: "wave_whisper" },
                ]),
                slider("vocoder_freq_hz", "base_freq", 55, 300, 1, "Hz"),
                slider("vocoder_smooth", "smoothness", 10, 95, 1, "%", 0.01),
                slider("vocoder_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
    ],
    modulation: [
        {
            title: "phaser", toggle: "phaser_enabled",
            controls: [
                slider("phaser_stages", "stages", 2, 12, 2, "x", 1, true),
                slider("phaser_freq_hz", "lfo_speed", 0.1, 6, 0.1, "Hz"),
                slider("phaser_depth", "depth", 0, 100, 1, "%", 0.01),
                slider("phaser_feedback", "feedback", -90, 90, 1, "%", 0.01),
                slider("phaser_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
        {
            title: "wah", titleText: "Wah-Wah", toggle: "wah_enabled",
            controls: [
                slider("wah_freq_hz", "lfo_freq", 0.2, 8, 0.1, "Hz"),
                slider("wah_depth", "depth", 0, 100, 1, "%", 0.01),
                slider("wah_resonance", "resonance", 0.5, 8, 0.1, "x"),
                slider("wah_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
        {
            title: "chorus_flanger", toggle: "chorus_enabled",
            controls: [
                slider("chorus_rate_hz", "lfo_speed", 0.1, 8, 0.1, "Hz"),
                slider("chorus_delay_ms", "base_delay", 1.5, 35, 0.5, "ms"),
                slider("chorus_depth_ms", "modulation", 0.5, 15, 0.5, "ms"),
                slider("chorus_feedback", "feedback", 0, 85, 1, "%", 0.01),
                slider("chorus_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
        {
            title: "tremolo", toggle: "tremolo_enabled",
            controls: [
                selector("tremolo_waveform", "waveform", waveOptions),
                slider("tremolo_freq_hz", "frequency", 0.5, 25, 0.5, "Hz"),
                slider("tremolo_depth", "intensity", 0, 100, 1, "%", 0.01),
            ],
        },
    ],
    fx: [
        {
            title: "ring_mod", toggle: "ring_enabled",
            controls: [
                selector("ring_waveform", "waveform", [
                    { value: "Senoide", label: "wave_sine" },
                    { value: "Quadrada", label: "wave_sq" },
                    { value: "Triangular", label: "wave_tri" },
                ]),
                slider("ring_freq_hz", "carrier_freq", 5, 400, 1, "Hz"),
                slider("ring_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
        {
            title: "dist_bit", toggle: "dist_enabled",
            controls: [
                slider("dist_drive", "drive_sat", 1, 25, 0.2, "x"),
                slider("dist_bits", "resolution", 4, 16, 1, "bits", 1, true),
                slider("dist_downsample", "downsample", 1, 16, 1, "x", 1, true),
                slider("dist_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
    ],
    space: [
        {
            title: "echo_delay", toggle: "echo_enabled", echoLingerDelay: true,
            controls: [
                slider("echo_delay_ms", "delay", 10, 700, 2, "ms"),
                slider("echo_feedback", "feedback", 0, 85, 1, "%", 0.01),
                slider("echo_mix", "echo_vol", 0, 100, 1, "%", 0.01),
            ],
        },
        {
            title: "reverb", toggle: "reverb_enabled",
            controls: [
                slider("reverb_room", "room_size", 0, 100, 1, "%", 0.01),
                slider("reverb_damp", "damping", 5, 92, 1, "%", 0.01),
                slider("reverb_mix", "mix", 0, 100, 1, "%", 0.01),
            ],
        },
    ],
};

const TAB_DEFS = [
    { id: "tab_pitch", groups: "pitch" },
    { id: "tab_eq", special: "eq" },
    { id: "tab_mod", groups: "modulation" },
    { id: "tab_fx", groups: "fx" },
    { id: "tab_space", groups: "space" },
    { id: "tab_mixer", special: "mixer" },
    { id: "tab_soundpad", special: "soundpad" },
];

const MIXER_MODULES = [
    ["echo_cancellation_enabled", "echo_cancellation"],
    ["noise_suppression_enabled", "noise_suppression"],
    ["pitch_enabled", "pitch_shift"], ["freq_shift_enabled", "freq_shift"],
    ["vocoder_enabled", "vocoder"], ["eq_enabled", "equalizer"],
    ["phaser_enabled", "phaser"], ["wah_enabled", "wah"],
    ["chorus_enabled", "chorus_flanger"], ["tremolo_enabled", "tremolo"],
    ["ring_enabled", "ring_mod_short"], ["dist_enabled", "dist_bit"],
    ["echo_enabled", "echo_delay"], ["reverb_enabled", "reverb"],
];

let language = localStorage.getItem("voxcraft-language") || "pt";
let theme = resolveThemeId(localStorage.getItem("voxcraft-theme"));
let params = { ...PARAMS_DEFAULT };
let coreConnected = false;
let audioRunning = false;
let currentTab = "tab_pitch";
let presetNames = { builtIn: [], custom: [] };
let selectedPreset = "";
let devices = { inputs: [], outputs: [] };
let routing = readStoredRouting();
let virtualOutputSetupSupported = false;
let virtualOutputSetupCanRetry = false;
let virtualMicrophoneAvailable = true;
let pendingParams = {};
let paramTimer = null;
let parameterUpdateQueue = Promise.resolve();
let audioOperationQueue = Promise.resolve();
let meterBusy = false;
let meterIntervalId = null;
let themeCanvasColors = null;
let lastWaveformSamples = [];
let waveformDirty = true;
let lastWaveformWasFlat = false;
let meterElements = null;
const lastMeterDisplay = { inputWidth: "", outputWidth: "", inputText: "", outputText: "" };
let captureHotkey = false;
let hotkey = localStorage.getItem("voxcraft-hotkey") || "F9";
let pttState = createPttState();
let hotkeyReleaseTimer = null;
let registeredHotkey = null;
let listenForGlobalHotkey = null;
let listenForSoundpadHotkey = null;
let waylandHotkeys = null;
let hotkeyGlobalError = "";
let portalHotkeyDescription = "";
let hotkeyRegistrationQueue = Promise.resolve();
let playHotkeyFeedback = () => {};
let autostartSupported = false;
let autostartBusy = false;
let showMessage;
let openModalDialog = null;
let closeModalDialog = null;

const SOUNDPAD_SAMPLE_RATE = 48000;
const SOUNDPAD_MIN_TRIM_MS = 50;
let soundpadItems = [];
let soundpadVolume = 1.0;
let soundpadMonitorEnabled = true;
let soundpadPlayingIds = new Set();
let soundpadSearchQuery = "";
let captureSoundpadId = null;
let captureSoundpadButton = null;
let soundpadLocalOnlyIds = new Set();
let soundpadPortalDescriptions = {};
let soundpadRegisteredKeySig = "";
let soundpadSettingsTimer = null;
let soundpadBusyCount = 0;
let soundpadAudioCtx = null;
let soundpadLocalSource = null;
let soundpadLocalPlayingId = null;
let soundpadLocalPlayToken = 0;
let trimOpenToken = 0;
let trimState = null;

function formatHotkeyCapture(modifiers) {
    const labels = { CTRL: "Ctrl", ALT: "Alt", SHIFT: "Shift", SUPER: "Super" };
    const prefix = HOTKEY_MODIFIER_ORDER
        .filter((modifier) => modifiers.includes(modifier))
        .map((modifier) => labels[modifier]);
    return prefix.length ? `${prefix.join("+")}+…` : t("key_capture");
}

function t(key) {
    return TEXT[language]?.[key] ?? TEXT.pt[key] ?? key;
}

function readStoredRouting() {
    try {
        return JSON.parse(localStorage.getItem("voxcraft-routing") || "{}");
    } catch {
        return {};
    }
}

function saveRouting() {
    localStorage.setItem("voxcraft-routing", JSON.stringify(routing));
}

function readStoredVoiceSettings() {
    try {
        const saved = JSON.parse(localStorage.getItem("voxcraft-voice-settings") || "null");
        return saved && typeof saved === "object" ? saved : {};
    } catch {
        return {};
    }
}

function saveVoiceSettings() {
    if (!coreConnected) return;
    try {
        localStorage.setItem("voxcraft-voice-settings", JSON.stringify({ params, selectedPreset }));
    } catch (error) {
        console.error("Não foi possível salvar os ajustes de voz:", error);
    }
}

function coreRequest(method, requestParams = {}) {
    return invoke("core_request", { method, params: requestParams });
}

function applyLanguage(nextLanguage) {
    language = TEXT[nextLanguage] ? nextLanguage : "pt";
    localStorage.setItem("voxcraft-language", language);
    document.documentElement.lang = language === "pt" ? "pt-BR" : language;
    document.querySelectorAll("[data-i18n]").forEach((element) => {
        element.textContent = t(element.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-label]").forEach((element) => {
        const label = t(element.dataset.i18nLabel);
        element.setAttribute("aria-label", label);
        element.title = label;
    });
    document.querySelectorAll("[data-label-key]").forEach((element) => {
        element.textContent = t(element.dataset.labelKey);
    });
    document.querySelectorAll("[data-option-label]").forEach((option) => {
        option.textContent = t(option.dataset.optionLabel);
    });
    document.querySelectorAll("[data-tab-label]").forEach((button) => {
        button.textContent = t(button.dataset.tabLabel);
    });
    document.querySelectorAll("[data-window-control]").forEach((button) => {
        const label = t(button.dataset.windowControl);
        button.setAttribute("aria-label", label);
    });
    document.querySelector("#language-select").value = language;
    document.querySelector("#hotkey-key").setAttribute("aria-description", t("define_key"));
    const hotkeyDelay = document.querySelector("#hotkey-delay");
    if (hotkeyDelay) hotkeyDelay.setAttribute("aria-label", t("ptt_release_delay"));
    const echoLingerDelay = document.querySelector("#echo-linger-delay");
    if (echoLingerDelay) echoLingerDelay.setAttribute("aria-label", t("ptt_release_delay"));
    renderGlobalHotkeyStatus();
    renderSoundpadView();
    drawSoundpadTrimCanvas();
    document.querySelectorAll('input[type="range"][data-param]').forEach(updateSliderValue);
    updateGateRangeDescription(document.querySelector("#gate-threshold-range"));
    updateGateRangeDescription(document.querySelector("#output-gate-threshold-range"));
}

function buildThemePicker() {
    const container = document.querySelector("#theme-picker");
    if (!container) return;
    container.replaceChildren();

    THEME_GROUPS.forEach((group) => {
        const groupThemes = THEMES.filter((entry) => entry.group === group.id);
        if (!groupThemes.length) return;

        const section = document.createElement("div");
        section.className = "theme-group";

        const heading = document.createElement("div");
        heading.className = "theme-group-label";
        heading.dataset.i18n = group.labelKey;
        heading.textContent = t(group.labelKey);

        const grid = document.createElement("div");
        grid.className = "theme-grid";

        groupThemes.forEach((entry) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "theme-option";
            button.dataset.themeOption = entry.id;
            button.setAttribute("role", "radio");
            button.setAttribute("aria-checked", String(entry.id === theme));

            const swatch = document.createElement("span");
            swatch.className = "theme-swatch";
            swatch.setAttribute("aria-hidden", "true");
            entry.swatches.forEach((hex) => {
                const chip = document.createElement("span");
                chip.style.backgroundColor = hex;
                swatch.append(chip);
            });

            const name = document.createElement("span");
            name.className = "theme-option-name";
            name.dataset.i18n = entry.labelKey;
            name.textContent = t(entry.labelKey);

            button.append(swatch, name);
            button.addEventListener("click", () => applyTheme(entry.id));
            grid.append(button);
        });

        section.append(heading, grid);
        container.append(section);
    });

    container.addEventListener("keydown", (event) => {
        const options = [...container.querySelectorAll("[data-theme-option]")];
        const currentIndex = options.indexOf(document.activeElement);
        if (currentIndex < 0 || !options.length) return;
        let nextIndex = -1;
        if (event.key === "ArrowRight" || event.key === "ArrowDown") {
            nextIndex = (currentIndex + 1) % options.length;
        } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
            nextIndex = (currentIndex - 1 + options.length) % options.length;
        }
        if (nextIndex >= 0) {
            event.preventDefault();
            const target = options[nextIndex];
            applyTheme(target.dataset.themeOption);
            target.focus();
        }
    });
}

function syncThemePickerSelection() {
    document.querySelectorAll("[data-theme-option]").forEach((button) => {
        const active = button.dataset.themeOption === theme;
        button.classList.toggle("is-active", active);
        button.setAttribute("aria-checked", String(active));
        button.tabIndex = active ? 0 : -1;
    });
}

function readThemeCanvasColors() {
    const styles = getComputedStyle(document.documentElement);
    themeCanvasColors = {
        accent: styles.getPropertyValue("--accent").trim(),
        live: styles.getPropertyValue("--live").trim(),
        grid: styles.getPropertyValue("--grid-line").trim(),
        zero: styles.getPropertyValue("--grid-zero").trim(),
        subtle: styles.getPropertyValue("--text-subtle").trim(),
        panel: styles.getPropertyValue("--canvas-bg").trim(),
    };
    return themeCanvasColors;
}

function applyTheme(nextTheme) {
    theme = resolveThemeId(nextTheme);
    const meta = getThemeMeta(theme);
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.themeMode = meta.mode;
    localStorage.setItem("voxcraft-theme", theme);
    syncThemePickerSelection();
    readThemeCanvasColors();
    waveformDirty = true;
    drawEqCurve();
    drawWaveform(lastWaveformSamples);
    drawSoundpadMiniWaves();
    drawSoundpadTrimCanvas();
}

function setAudioStatus(message, running = audioRunning, error = false) {
    const dot = document.querySelector("#audio-status-dot");
    dot.classList.toggle("is-connected", running);
    dot.classList.toggle("is-error", error);
    document.querySelector("#audio-status-text").textContent = message;
}

function updateBypassButton() {
    const button = document.querySelector("#bypass-button");
    const enabled = Boolean(params.bypass);
    button.classList.toggle("is-bypass", enabled);
    button.setAttribute("aria-pressed", String(enabled));
}

function syncToggleSliderCards() {
    document.querySelectorAll(".slider-card.has-toggle").forEach((card) => {
        const checkbox = card.querySelector('input[type="checkbox"]');
        const range = card.querySelector('input[type="range"]');
        if (!checkbox || !range) return;
        const off = !checkbox.checked;
        card.classList.toggle("is-off", off);
        range.disabled = off;
    });
}

function renderControlValues() {
    document.querySelectorAll("[data-param]").forEach((control) => {
        const key = control.dataset.param;
        const value = params[key] ?? control.dataset.default;
        if (control.type === "checkbox") {
            control.checked = value === true || value === "true";
            return;
        }
        if (control.tagName === "SELECT") {
            control.value = String(value);
            return;
        }
        const factor = Number(control.dataset.factor || 1);
        const rawUiValue = Number(value) / factor;
        const uiValue = Number.isFinite(rawUiValue)
            ? rawUiValue
            : Number(control.dataset.default || 0) / factor;
        control.value = String(Math.min(Number(control.max), Math.max(Number(control.min), uiValue)));
        if (control.id === "gate-threshold-range" || control.id === "output-gate-threshold-range") {
            updateGateRangeDescription(control);
        } else {
            updateSliderValue(control);
        }
    });
    syncToggleSliderCards();
    updateBypassButton();
    drawEqCurve();
}

function formatSliderValue(value, step, unit) {
    const text = step < 1 ? Number(value).toFixed(1) : String(Math.round(Number(value)));
    return `${text} ${unit}`;
}

function updateSliderValue(input) {
    const output = input.closest(".slider-card, .vertical-band")?.querySelector("output");
    if (!output) return;
    const value = Number(input.value);
    if (
        input.dataset.param === "noise_suppression_level"
        || input.dataset.param === "echo_cancellation_level"
    ) {
        output.textContent = t(`suppression_level_${value}`);
        return;
    }
    output.textContent =
        input.closest(".vertical-band") && input.dataset.unit === "dB"
            ? `${value >= 0 ? "+" : ""}${value.toFixed(1)} dB`
            : formatSliderValue(value, Number(input.step), input.dataset.unit || "");
}

function updateGateRangeDescription(input) {
    if (!input) return;
    const value = Number(input.value);
    const labelKey = input.id === "output-gate-threshold-range" ? "output_gate_thresh" : "gate_thresh";
    const label = t(labelKey);
    input.setAttribute("aria-label", label);
    input.setAttribute("aria-valuetext", `${value.toFixed(1)} dB`);
    input.title = `${label}: ${value.toFixed(1)} dB`;
}

function setupGateThresholdControl() {
    for (const [selector, paramKey] of [
        ["#gate-threshold-range", "gate_threshold_db"],
        ["#output-gate-threshold-range", "output_gate_threshold_db"],
    ]) {
        const input = document.querySelector(selector);
        if (!input) continue;
        input.addEventListener("input", () => {
            const value = Number(input.value);
            updateGateRangeDescription(input);
            scheduleParameterUpdate(paramKey, value);
        });
    }
}

function scheduleParameterUpdate(key, value, immediate = false) {
    params[key] = value;
    if (!coreConnected) return;
    saveVoiceSettings();
    pendingParams[key] = value;
    window.clearTimeout(paramTimer);
    if (immediate) {
        void flushParameterUpdates();
    } else {
        paramTimer = window.setTimeout(flushParameterUpdates, 90);
    }
}

function flushParameterUpdates() {
    if (!coreConnected || Object.keys(pendingParams).length === 0) return parameterUpdateQueue;
    const patch = pendingParams;
    pendingParams = {};
    // Keep press/release patches distinct and in order, even when sent back-to-back.
    parameterUpdateQueue = parameterUpdateQueue
        .then(() => coreRequest("set_params", { params: patch }))
        .catch((error) => setAudioStatus(String(error), audioRunning, true));
    return parameterUpdateQueue;
}

function createSwitch(param, labelKey, options = {}) {
    const label = document.createElement("label");
    label.className = `switch-row${options.className ? ` ${options.className}` : ""}`;

    const input = document.createElement("input");
    input.type = "checkbox";
    input.dataset.param = param;
    input.dataset.default = String(PARAMS_DEFAULT[param] ?? false);
    input.setAttribute("aria-label", t(labelKey));
    input.addEventListener("change", () => {
        if (param === "echo_enabled" && !input.checked && !pttState.hotkeyDown && hotkeyReleaseTimer !== null) {
            releaseHeldHotkey(true);
        }
        document.querySelectorAll(`input[type="checkbox"][data-param="${param}"]`).forEach((peer) => {
            if (peer !== input) peer.checked = input.checked;
        });
        syncToggleSliderCards();
        scheduleParameterUpdate(param, input.checked);
        if (param.startsWith("eq_")) drawEqCurve();
    });

    const track = document.createElement("span");
    track.className = "switch-track";
    track.setAttribute("aria-hidden", "true");
    const text = document.createElement("span");
    text.dataset.labelKey = labelKey;
    text.textContent = t(labelKey);
    label.append(input, track, text);
    return label;
}

function createToggleSlider(toggleParam, toggleLabelKey, control) {
    const wrapper = document.createElement("div");
    wrapper.className = "slider-card has-toggle";

    const head = document.createElement("div");
    head.className = "slider-head";
    const toggle = createSwitch(toggleParam, toggleLabelKey, { className: "slider-toggle" });
    const value = document.createElement("output");
    value.className = "slider-value";
    head.append(toggle, value);

    const input = document.createElement("input");
    input.type = "range";
    input.min = String(control.min);
    input.max = String(control.max);
    input.step = String(control.step);
    input.value = String(PARAMS_DEFAULT[control.param] / control.factor);
    input.dataset.param = control.param;
    input.dataset.default = String(PARAMS_DEFAULT[control.param]);
    input.dataset.factor = String(control.factor);
    input.dataset.unit = control.unit;
    input.dataset.integer = String(control.integer);
    input.setAttribute("aria-label", t(control.label));
    input.addEventListener("input", () => {
        updateSliderValue(input);
        let raw = Number(input.value);
        if (control.integer) raw = Math.round(raw);
        scheduleParameterUpdate(control.param, raw * control.factor);
    });
    wrapper.append(head, input);
    updateSliderValue(input);
    return wrapper;
}

function createSlider(control, options = {}) {
    const wrapper = document.createElement("label");
    wrapper.className = options.vertical ? "vertical-band" : "slider-card";

    const head = document.createElement("span");
    head.className = "slider-head";
    const title = document.createElement("span");
    title.className = "slider-title";
    title.dataset.labelKey = control.label;
    title.textContent = t(control.label);
    const value = document.createElement("output");
    value.className = "slider-value";
    head.append(title, value);

    const input = document.createElement("input");
    input.type = "range";
    input.min = String(control.min);
    input.max = String(control.max);
    input.step = String(control.step);
    input.value = String(PARAMS_DEFAULT[control.param] / control.factor);
    input.dataset.param = control.param;
    input.dataset.default = String(PARAMS_DEFAULT[control.param]);
    input.dataset.factor = String(control.factor);
    input.dataset.unit = control.unit;
    input.dataset.integer = String(control.integer);
    input.setAttribute("aria-label", t(control.label));
    input.addEventListener("input", () => {
        updateSliderValue(input);
        let raw = Number(input.value);
        if (control.integer) raw = Math.round(raw);
        scheduleParameterUpdate(control.param, raw * control.factor);
        if (control.param.startsWith("eq_")) drawEqCurve();
    });
    wrapper.append(head, input);
    updateSliderValue(input);
    return wrapper;
}

function createSelect(control) {
    const wrapper = document.createElement("label");
    wrapper.className = "wide-control";
    const label = document.createElement("span");
    label.className = "field-label";
    label.dataset.labelKey = control.label;
    label.textContent = t(control.label);
    const select = document.createElement("select");
    select.className = "select-input";
    select.dataset.param = control.param;
    select.dataset.default = PARAMS_DEFAULT[control.param];
    select.setAttribute("aria-label", t(control.label));
    control.options.forEach((entry) => {
        const option = document.createElement("option");
        option.value = entry.value;
        option.dataset.optionLabel = entry.label;
        option.textContent = t(entry.label);
        select.append(option);
    });
    select.addEventListener("change", () => {
        scheduleParameterUpdate(control.param, select.value);
    });
    wrapper.append(label, select);
    return wrapper;
}

function setEchoLingerDelayMs(value) {
    const clamped = clampPttDelayMs(value);
    document.querySelectorAll('input[type="range"][data-param="echo_linger_ms"]').forEach((control) => {
        control.value = String(clamped);
        updateSliderValue(control);
    });
    if (clamped === 0 && !pttState.hotkeyDown && hotkeyReleaseTimer !== null) {
        releaseHeldHotkey(true);
    }
    scheduleParameterUpdate("echo_linger_ms", clamped);
}

function createEchoLingerControl() {
    const initialValue = clampPttDelayMs(params.echo_linger_ms);
    const wrapper = document.createElement("label");
    wrapper.className = "slider-card";

    const head = document.createElement("span");
    head.className = "slider-head";

    const title = document.createElement("span");
    title.className = "slider-title";
    title.dataset.labelKey = "ptt_release_delay";
    title.textContent = t("ptt_release_delay");

    const value = document.createElement("output");
    value.id = "echo-linger-delay-value";
    value.className = "slider-value";
    value.textContent = `${initialValue} ms`;
    head.append(title, value);

    const input = document.createElement("input");
    input.id = "echo-linger-delay";
    input.type = "range";
    input.min = "0";
    input.max = "5000";
    input.step = "50";
    input.value = String(initialValue);
    input.dataset.param = "echo_linger_ms";
    input.dataset.default = "0";
    input.dataset.factor = "1";
    input.dataset.unit = "ms";
    input.setAttribute("aria-label", t("ptt_release_delay"));
    input.addEventListener("input", () => {
        setEchoLingerDelayMs(input.value);
    });

    wrapper.append(head, input);
    return wrapper;
}

function renderEffectCard(definition) {
    const card = document.createElement("section");
    card.className = "card effect-card";

    const header = document.createElement("div");
    header.className = "effect-header";
    if (definition.toggle) {
        header.append(createSwitch(definition.toggle, definition.title));
    } else {
        const title = document.createElement("h2");
        title.className = "effect-title";
        title.textContent = definition.titleText || t(definition.title);
        title.dataset.labelKey = definition.titleText ? "wah" : definition.title;
        header.append(title);
    }

    const controls = document.createElement("div");
    controls.className = "control-grid";
    definition.controls.forEach((control) => {
        controls.append(control.kind === "select" ? createSelect(control) : createSlider(control));
    });
    if (definition.echoLingerDelay) {
        controls.append(createEchoLingerControl());
    }
    card.append(header, controls);

    if (definition.quick) {
        const quickRow = document.createElement("div");
        quickRow.className = "quick-row";
        definition.quick.forEach((item) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "button quick-button";
            button.textContent = item.label;
            button.addEventListener("click", () => applyLocalPatch(item.patch));
            quickRow.append(button);
        });
        card.append(quickRow);
    }
    return card;
}

function renderEqTab(panel) {
    const top = document.createElement("section");
    top.className = "card eq-card";
    const header = document.createElement("div");
    header.className = "effect-header";
    header.append(createSwitch("eq_enabled", "equalizer"));
    const right = document.createElement("div");
    right.className = "eq-header-actions";
    const badge = document.createElement("span");
    badge.id = "eq-hpf-badge";
    badge.className = "eq-badge";
    const reset = document.createElement("button");
    reset.type = "button";
    reset.className = "button button-small";
    reset.dataset.i18n = "reset_eq";
    reset.textContent = t("reset_eq");
    reset.addEventListener("click", resetEqualizer);
    right.append(badge, reset);
    header.append(right);

    const canvas = document.createElement("canvas");
    canvas.id = "eq-canvas";
    canvas.className = "eq-canvas";
    canvas.setAttribute("aria-label", t("equalizer"));
    top.append(header, canvas);
    panel.append(top);

    const cuts = document.createElement("div");
    cuts.className = "eq-cut-grid";
    const hpf = document.createElement("section");
    hpf.className = "card cut-card";
    hpf.append(createSwitch("eq_hpf_enabled", "hpf"));
    hpf.append(createSlider(slider("eq_hpf_hz", "frequency", 20, 1000, 5, "Hz")));
    const lpf = document.createElement("section");
    lpf.className = "card cut-card";
    lpf.append(createSwitch("eq_lpf_enabled", "lpf"));
    lpf.append(createSlider(slider("eq_lpf_hz", "frequency", 1200, 18000, 100, "Hz")));
    cuts.append(hpf, lpf);
    panel.append(cuts);

    const bands = document.createElement("section");
    bands.className = "card eq-bands custom-scrollbar";
    [
        ["eq_band1_db", "eq_b1"], ["eq_band2_db", "eq_b2"], ["eq_band3_db", "eq_b3"],
        ["eq_band4_db", "eq_b4"], ["eq_band5_db", "eq_b5"],
    ].forEach(([param, label]) => {
        bands.append(createSlider(slider(param, label, -18, 18, 0.5, "dB"), { vertical: true }));
    });
    panel.append(bands);
}

function renderMixerTab(panel) {
    const title = document.createElement("h2");
    title.className = "mixer-title";
    title.dataset.i18n = "effects_chain";
    title.textContent = t("effects_chain");
    const grid = document.createElement("div");
    grid.className = "mixer-grid";
    MIXER_MODULES.forEach(([param, label], index) => {
        const card = document.createElement("section");
        card.className = "card mixer-module";
        const number = document.createElement("span");
        number.className = "mixer-number";
        number.textContent = String(index + 1).padStart(2, "0");
        const control = createSwitch(param, label);
        control.classList.add("mixer-switch");
        grid.append(card);
        card.append(number, control);
    });
    const reset = document.createElement("button");
    reset.type = "button";
    reset.className = "button button-danger reset-effects";
    reset.dataset.i18n = "reset_effects";
    reset.textContent = t("reset_effects");
    reset.addEventListener("click", async () => {
        if (!(await showMessage({
            type: "confirm", title: t("reset_effects"), message: t("reset_confirm"),
            acceptLabel: t("reset_effects"), danger: true,
        }))) return;
        await applyPreset("Normal");
    });
    panel.append(title, grid, reset);
}

function createSvgIcon(paths, size = 14) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.9");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    paths.forEach((d) => {
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        path.setAttribute("d", d);
        svg.append(path);
    });
    return svg;
}

function formatDurationMs(durationMs) {
    const seconds = Math.max(0, Number(durationMs) || 0) / 1000;
    if (seconds >= 60) {
        const mins = Math.floor(seconds / 60);
        const rem = (seconds % 60).toFixed(1).padStart(4, "0");
        return `${mins}:${rem}`;
    }
    return `${seconds.toFixed(2)} s`;
}

function drawSoundpadMiniWaveCanvas(canvas, peaks, playing) {
    if (!canvas || canvas.clientWidth < 2) return;
    const { context, width, height } = prepareCanvas(canvas);
    const colors = themeCanvasColors || readThemeCanvasColors();
    context.clearRect(0, 0, width, height);
    const bars = Array.isArray(peaks) && peaks.length ? peaks : [0.08];
    const step = width / bars.length;
    const barW = Math.max(1, step * 0.62);
    const midY = height / 2;
    context.fillStyle = playing ? colors.live : colors.accent;
    for (let i = 0; i < bars.length; i += 1) {
        const amp = Math.max(0.06, Math.min(1, Number(bars[i]) || 0));
        const barH = Math.max(2, amp * (height - 6));
        const x = i * step + (step - barW) / 2;
        context.fillRect(x, midY - barH / 2, barW, barH);
    }
}

function drawSoundpadMiniWaves() {
    if (!soundpadItems.length) return;
    const itemById = new Map(soundpadItems.map((entry) => [entry.id, entry]));
    document.querySelectorAll(".soundpad-mini-wave").forEach((canvas) => {
        const item = itemById.get(canvas.dataset.soundId);
        if (!item) return;
        drawSoundpadMiniWaveCanvas(canvas, item.peaks, soundpadPlayingIds.has(item.id));
    });
}

function getSoundpadAudioContext() {
    if (!soundpadAudioCtx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (Ctx) soundpadAudioCtx = new Ctx();
    }
    if (soundpadAudioCtx && soundpadAudioCtx.state === "suspended") {
        void soundpadAudioCtx.resume().catch(() => {});
    }
    return soundpadAudioCtx;
}

function stopLocalSoundpadPreview() {
    soundpadLocalPlayToken += 1;
    if (soundpadLocalSource) {
        try {
            soundpadLocalSource.stop();
        } catch {
            // Already stopped.
        }
        soundpadLocalSource.disconnect();
        soundpadLocalSource = null;
    }
    if (soundpadLocalPlayingId !== null) {
        soundpadPlayingIds.delete(soundpadLocalPlayingId);
        soundpadLocalPlayingId = null;
    }
}

function decodeBase64ToArrayBuffer(base64Text) {
    const binary = window.atob(base64Text);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
        bytes[i] = binary.charCodeAt(i);
    }
    return bytes.buffer;
}

function encodeFloat32ToMonoWavBase64(samples, sampleRate = SOUNDPAD_SAMPLE_RATE) {
    const length = samples.length;
    const buffer = new ArrayBuffer(44 + length * 2);
    const view = new DataView(buffer);
    const writeString = (offset, str) => {
        for (let i = 0; i < str.length; i += 1) view.setUint8(offset + i, str.charCodeAt(i));
    };
    writeString(0, "RIFF");
    view.setUint32(4, 36 + length * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, length * 2, true);
    let offset = 44;
    for (let i = 0; i < length; i += 1) {
        const clamped = Math.max(-1, Math.min(1, samples[i]));
        view.setInt16(offset, Math.round(clamped * 32767), true);
        offset += 2;
    }
    const bytes = new Uint8Array(buffer);
    const chunks = [];
    for (let i = 0; i < bytes.length; i += 8192) {
        chunks.push(String.fromCharCode(...bytes.subarray(i, i + 8192)));
    }
    return window.btoa(chunks.join(""));
}

function linearResampleFloat32(samples, srcRate, dstRate) {
    if (srcRate === dstRate || samples.length === 0) return samples;
    const outLength = Math.max(1, Math.round(samples.length * (dstRate / srcRate)));
    const output = new Float32Array(outLength);
    const scale = (samples.length - 1) / Math.max(1, outLength - 1);
    for (let i = 0; i < outLength; i += 1) {
        const pos = i * scale;
        const idx = Math.floor(pos);
        const frac = pos - idx;
        const a = samples[idx];
        const b = samples[Math.min(samples.length - 1, idx + 1)];
        output[i] = a + (b - a) * frac;
    }
    return output;
}

async function encodeFileToMonoWavBase64(file) {
    const rawBuffer = await file.arrayBuffer();
    if (!rawBuffer.byteLength) {
        throw new Error(t("soundpad_decode_error").replace("{name}", () => file.name));
    }
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) throw new Error("Web Audio indisponível");
    const decodeCtx = new Ctx();
    let decoded;
    try {
        decoded = await decodeCtx.decodeAudioData(rawBuffer.slice(0));
    } catch {
        throw new Error(t("soundpad_decode_error").replace("{name}", () => file.name));
    } finally {
        await decodeCtx.close().catch(() => {});
    }

    if (decoded.duration > 180) {
        throw new Error(t("soundpad_too_long").replace("{name}", () => file.name));
    }

    const mono = new Float32Array(decoded.length);
    const chCount = decoded.numberOfChannels;
    for (let c = 0; c < chCount; c += 1) {
        const ch = decoded.getChannelData(c);
        for (let i = 0; i < mono.length; i += 1) {
            mono[i] += ch[i] / chCount;
        }
    }

    let finalSamples = mono;
    if (decoded.sampleRate !== SOUNDPAD_SAMPLE_RATE) {
        const OfflineCtx = window.OfflineAudioContext || window.webkitOfflineAudioContext;
        if (OfflineCtx) {
            try {
                const targetLen = Math.max(1, Math.round(decoded.duration * SOUNDPAD_SAMPLE_RATE));
                const offline = new OfflineCtx(1, targetLen, SOUNDPAD_SAMPLE_RATE);
                const srcBuffer = offline.createBuffer(1, mono.length, decoded.sampleRate);
                srcBuffer.copyToChannel(mono, 0);
                const src = offline.createBufferSource();
                src.buffer = srcBuffer;
                src.connect(offline.destination);
                src.start(0);
                const rendered = await offline.startRendering();
                finalSamples = rendered.getChannelData(0);
            } catch {
                finalSamples = linearResampleFloat32(mono, decoded.sampleRate, SOUNDPAD_SAMPLE_RATE);
            }
        } else {
            finalSamples = linearResampleFloat32(mono, decoded.sampleRate, SOUNDPAD_SAMPLE_RATE);
        }
    }
    return encodeFloat32ToMonoWavBase64(finalSamples, SOUNDPAD_SAMPLE_RATE);
}

async function playLocalSoundpadClip(soundId) {
    stopLocalSoundpadPreview();
    const token = soundpadLocalPlayToken;
    try {
        const payload = await coreRequest("soundpad_get_audio", { id: soundId });
        if (token !== soundpadLocalPlayToken || audioRunning || !soundpadMonitorEnabled) return;
        const ctx = getSoundpadAudioContext();
        if (!ctx) return;
        const audioBuffer = await ctx.decodeAudioData(decodeBase64ToArrayBuffer(payload.wavBase64));
        if (token !== soundpadLocalPlayToken || audioRunning || !soundpadMonitorEnabled) return;
        const source = ctx.createBufferSource();
        source.buffer = audioBuffer;
        const gain = ctx.createGain();
        gain.gain.value = Math.max(0, Math.min(1.5, soundpadVolume));
        source.connect(gain);
        gain.connect(ctx.destination);
        soundpadLocalSource = source;
        soundpadLocalPlayingId = soundId;
        soundpadPlayingIds.add(soundId);
        updateSoundpadPlayingUI();
        source.onended = () => {
            if (soundpadLocalSource === source) {
                soundpadLocalSource = null;
                soundpadLocalPlayingId = null;
                soundpadPlayingIds.delete(soundId);
                updateSoundpadPlayingUI();
            }
        };
        source.start(0);
    } catch (error) {
        if (token === soundpadLocalPlayToken) {
            setAudioStatus(String(error), audioRunning, true);
        }
    }
}

async function triggerSoundpadClip(soundId, { stopIfPlaying = false } = {}) {
    if (!coreConnected) return;
    if (!audioRunning) {
        if (stopIfPlaying && soundpadPlayingIds.has(soundId)) {
            stopLocalSoundpadPreview();
            soundpadPlayingIds.delete(soundId);
            updateSoundpadPlayingUI();
            return;
        }
        if (soundpadMonitorEnabled) {
            void playLocalSoundpadClip(soundId);
        }
        return;
    }
    if (stopIfPlaying && soundpadPlayingIds.has(soundId)) {
        stopLocalSoundpadPreview();
        try {
            const res = await coreRequest("soundpad_stop", { id: soundId });
            soundpadPlayingIds = new Set(Array.isArray(res.playing) ? res.playing : []);
            updateSoundpadPlayingUI();
        } catch (error) {
            setAudioStatus(String(error), audioRunning, true);
        }
        return;
    }
    try {
        const res = await coreRequest("soundpad_play", { id: soundId });
        soundpadPlayingIds = new Set(Array.isArray(res.playing) ? res.playing : [soundId]);
        updateSoundpadPlayingUI();
    } catch (error) {
        setAudioStatus(String(error), audioRunning, true);
    }
}

async function stopAllSoundpadClips() {
    stopLocalSoundpadPreview();
    if (!coreConnected) {
        soundpadPlayingIds.clear();
        updateSoundpadPlayingUI();
        return;
    }
    try {
        const res = await coreRequest("soundpad_stop", {});
        soundpadPlayingIds = new Set(Array.isArray(res.playing) ? res.playing : []);
        updateSoundpadPlayingUI();
    } catch (error) {
        setAudioStatus(String(error), audioRunning, true);
    }
}

function finishSoundpadCapture() {
    if (captureSoundpadId === null) return;
    captureSoundpadId = null;
    captureSoundpadButton = null;
    renderSoundpadView();
    void configureGlobalHotkey();
}

function updateSoundpadPlayingUI() {
    document.querySelectorAll(".soundpad-card").forEach((card) => {
        const id = card.dataset.soundId;
        const playing = soundpadPlayingIds.has(id);
        card.classList.toggle("is-playing", playing);
        const btn = card.querySelector(".soundpad-play-btn");
        if (btn) {
            const label = t(playing ? "soundpad_stop" : "soundpad_play");
            btn.setAttribute("aria-label", label);
            btn.title = label;
            btn.replaceChildren(createSvgIcon(
                playing ? ["M7 7h10v10H7z"] : ["M8 5v14l11-7z"],
                14,
            ));
        }
        const wave = card.querySelector(".soundpad-mini-wave");
        const item = soundpadItems.find((entry) => entry.id === id);
        if (wave && item) drawSoundpadMiniWaveCanvas(wave, item.peaks, playing);
    });
    const stopAll = document.querySelector("#soundpad-stop-all");
    if (stopAll) stopAll.disabled = soundpadPlayingIds.size === 0;
}

function applySoundpadState(state) {
    if (!state || typeof state !== "object") return;
    soundpadItems = Array.isArray(state.items) ? state.items : [];
    if (typeof state.volume === "number" && Number.isFinite(state.volume)) {
        soundpadVolume = Math.max(0, Math.min(1.5, state.volume));
    }
    if (typeof state.monitorEnabled === "boolean") {
        soundpadMonitorEnabled = state.monitorEnabled;
    }
    renderSoundpadView();
    void configureGlobalHotkey();
}

async function uploadSoundpadFiles(fileList) {
    const files = [...(fileList || [])];
    if (!files.length || !coreConnected) return;
    soundpadBusyCount += 1;
    renderSoundpadView();
    try {
        for (const file of files) {
            const wavBase64 = await encodeFileToMonoWavBase64(file);
            const cleanName = (file.name || "Efeito").replace(/\.[^.]+$/, "").trim() || "Efeito";
            const res = await coreRequest("soundpad_add", {
                name: cleanName,
                wavBase64,
                shortcut: "",
            });
            if (res?.state) applySoundpadState(res.state);
        }
    } catch (error) {
        await showMessage({ title: t("notice"), message: String(error?.message || error) });
    } finally {
        soundpadBusyCount = Math.max(0, soundpadBusyCount - 1);
        renderSoundpadView();
    }
}

async function renameSoundpadClip(item) {
    const nextName = await showMessage({
        type: "input",
        title: t("soundpad_rename"),
        message: t("soundpad_rename_prompt"),
        acceptLabel: t("save"),
        initialValue: item.name,
    });
    if (!nextName) return;
    try {
        const res = await coreRequest("soundpad_rename", { id: item.id, name: nextName });
        if (res?.state) applySoundpadState(res.state);
    } catch (error) {
        await showMessage({ title: t("notice"), message: String(error) });
    }
}

async function deleteSoundpadClip(item) {
    if (!(await showMessage({
        type: "confirm",
        title: t("soundpad_delete"),
        message: t("soundpad_delete_confirm").replace("{name}", () => item.name),
        acceptLabel: t("delete"),
        danger: true,
    }))) return;
    try {
        if (soundpadLocalPlayingId === item.id) stopLocalSoundpadPreview();
        const res = await coreRequest("soundpad_delete", { id: item.id });
        soundpadPlayingIds.delete(item.id);
        if (res?.state) applySoundpadState(res.state);
    } catch (error) {
        await showMessage({ title: t("notice"), message: String(error) });
    }
}

function stopSoundpadTrimPreview() {
    if (!trimState) return;
    if (trimState.rafId !== null) {
        window.cancelAnimationFrame(trimState.rafId);
        trimState.rafId = null;
    }
    if (trimState.source) {
        try {
            trimState.source.stop();
        } catch {
            // Already stopped.
        }
        trimState.source.disconnect();
        trimState.source = null;
    }
    trimState.playing = false;
    trimState.playheadMs = null;
    const previewBtn = document.querySelector("#soundpad-trim-preview");
    if (previewBtn) previewBtn.textContent = t("soundpad_preview");
    drawSoundpadTrimCanvas();
}

function drawSoundpadTrimCanvas() {
    const canvas = document.querySelector("#soundpad-trim-canvas");
    if (!canvas || !trimState || canvas.clientWidth < 2) return;
    const { context, width, height } = prepareCanvas(canvas);
    const colors = themeCanvasColors || readThemeCanvasColors();
    context.clearRect(0, 0, width, height);

    const duration = Math.max(1, trimState.durationMs);
    const startX = (trimState.startMs / duration) * width;
    const endX = (trimState.endMs / duration) * width;

    const peaks = trimState.peaks || [];
    const midY = height / 2;
    if (peaks.length) {
        const step = width / peaks.length;
        const barW = Math.max(1.5, step * 0.65);
        for (let i = 0; i < peaks.length; i += 1) {
            const cx = i * step + step / 2;
            const inSel = cx >= startX && cx <= endX;
            const amp = Math.max(0.05, Math.min(1, Number(peaks[i]) || 0));
            const barH = Math.max(2, amp * (height - 18));
            context.fillStyle = inSel ? colors.accent : colors.grid;
            context.fillRect(cx - barW / 2, midY - barH / 2, barW, barH);
        }
    }

    context.fillStyle = "rgb(2 6 12 / 48%)";
    if (startX > 0) context.fillRect(0, 0, startX, height);
    if (endX < width) context.fillRect(endX, 0, width - endX, height);

    [startX, endX].forEach((handleX) => {
        const clampedX = Math.max(1.5, Math.min(width - 1.5, handleX));
        context.strokeStyle = colors.live;
        context.lineWidth = 2;
        context.beginPath();
        context.moveTo(clampedX, 0);
        context.lineTo(clampedX, height);
        context.stroke();
    });

    if (trimState.playing && trimState.playheadMs !== null) {
        const playX = Math.max(0, Math.min(width, (trimState.playheadMs / duration) * width));
        context.strokeStyle = colors.accent;
        context.lineWidth = 1.5;
        context.beginPath();
        context.moveTo(playX, 0);
        context.lineTo(playX, height);
        context.stroke();
    }
}

function syncSoundpadTrimControls() {
    if (!trimState) return;
    const startInput = document.querySelector("#soundpad-trim-start");
    const endInput = document.querySelector("#soundpad-trim-end");
    const startOut = document.querySelector("#soundpad-trim-start-value");
    const endOut = document.querySelector("#soundpad-trim-end-value");
    const durOut = document.querySelector("#soundpad-trim-duration");
    if (startInput) startInput.value = String(Math.round(trimState.startMs));
    if (endInput) endInput.value = String(Math.round(trimState.endMs));
    if (startOut) startOut.textContent = formatDurationMs(trimState.startMs);
    if (endOut) endOut.textContent = formatDurationMs(trimState.endMs);
    if (durOut) durOut.textContent = formatDurationMs(Math.max(0, trimState.endMs - trimState.startMs));
    drawSoundpadTrimCanvas();
}

async function openSoundpadTrimDialog(item) {
    if (!coreConnected || !openModalDialog) return;
    const token = ++trimOpenToken;
    try {
        const payload = await coreRequest("soundpad_get_audio", { id: item.id });
        if (token !== trimOpenToken) return;
        const ctx = getSoundpadAudioContext();
        const audioBuffer = ctx ? await ctx.decodeAudioData(decodeBase64ToArrayBuffer(payload.wavBase64)) : null;
        if (token !== trimOpenToken) return;
        const durationMs = Math.max(SOUNDPAD_MIN_TRIM_MS, Number(payload.durationMs) || item.durationMs || 50);

        const steps = 192;
        let finePeaks = payload.peaks || item.peaks || [];
        if (audioBuffer) {
            const chan = audioBuffer.getChannelData(0);
            finePeaks = [];
            for (let i = 0; i < steps; i += 1) {
                const s = Math.floor((i * chan.length) / steps);
                const e = Math.max(s + 1, Math.floor(((i + 1) * chan.length) / steps));
                let max = 0;
                for (let j = s; j < e; j += 1) {
                    const a = Math.abs(chan[j]);
                    if (a > max) max = a;
                }
                finePeaks.push(max);
            }
        }

        trimState = {
            id: item.id,
            name: payload.name || item.name,
            durationMs,
            startMs: 0,
            endMs: durationMs,
            peaks: finePeaks,
            audioBuffer,
            source: null,
            playing: false,
            playheadMs: null,
            rafId: null,
            dragTarget: null,
        };

        document.querySelector("#soundpad-trim-name").textContent = trimState.name;
        const startInput = document.querySelector("#soundpad-trim-start");
        const endInput = document.querySelector("#soundpad-trim-end");
        startInput.min = "0";
        startInput.max = String(Math.max(0, durationMs - SOUNDPAD_MIN_TRIM_MS));
        startInput.step = "10";
        endInput.min = String(Math.min(durationMs, SOUNDPAD_MIN_TRIM_MS));
        endInput.max = String(durationMs);
        endInput.step = "10";
        document.querySelector("#soundpad-trim-preview").textContent = t("soundpad_preview");

        openModalDialog(document.querySelector("#soundpad-trim-dialog"));
        window.requestAnimationFrame(() => syncSoundpadTrimControls());
    } catch (error) {
        await showMessage({ title: t("notice"), message: String(error) });
    }
}

function setupSoundpadTrimDialog() {
    const dialog = document.querySelector("#soundpad-trim-dialog");
    const canvas = document.querySelector("#soundpad-trim-canvas");
    const startInput = document.querySelector("#soundpad-trim-start");
    const endInput = document.querySelector("#soundpad-trim-end");
    const previewBtn = document.querySelector("#soundpad-trim-preview");
    const applyBtn = document.querySelector("#soundpad-trim-apply");
    if (!dialog || !canvas) return;

    dialog.addEventListener("close", () => {
        stopSoundpadTrimPreview();
        trimState = null;
    });

    startInput.addEventListener("input", () => {
        if (!trimState) return;
        stopSoundpadTrimPreview();
        const next = Math.min(Number(startInput.value), trimState.endMs - SOUNDPAD_MIN_TRIM_MS);
        trimState.startMs = Math.max(0, next);
        syncSoundpadTrimControls();
    });

    endInput.addEventListener("input", () => {
        if (!trimState) return;
        stopSoundpadTrimPreview();
        const next = Math.max(Number(endInput.value), trimState.startMs + SOUNDPAD_MIN_TRIM_MS);
        trimState.endMs = Math.min(trimState.durationMs, next);
        syncSoundpadTrimControls();
    });

    const updateFromPointer = (clientX) => {
        if (!trimState || !trimState.dragTarget) return;
        const rect = canvas.getBoundingClientRect();
        if (rect.width <= 0) return;
        const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
        const ms = Math.round((ratio * trimState.durationMs) / 10) * 10;
        if (trimState.dragTarget === "start") {
            trimState.startMs = Math.max(0, Math.min(trimState.endMs - SOUNDPAD_MIN_TRIM_MS, ms));
        } else {
            trimState.endMs = Math.min(trimState.durationMs, Math.max(trimState.startMs + SOUNDPAD_MIN_TRIM_MS, ms));
        }
        syncSoundpadTrimControls();
    };

    canvas.addEventListener("pointerdown", (event) => {
        if (!trimState) return;
        stopSoundpadTrimPreview();
        const rect = canvas.getBoundingClientRect();
        if (rect.width <= 0) return;
        const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
        const clickMs = ratio * trimState.durationMs;
        trimState.dragTarget =
            Math.abs(clickMs - trimState.startMs) <= Math.abs(clickMs - trimState.endMs)
                ? "start"
                : "end";
        canvas.setPointerCapture(event.pointerId);
        updateFromPointer(event.clientX);
    });
    canvas.addEventListener("pointermove", (event) => {
        if (!trimState?.dragTarget) return;
        updateFromPointer(event.clientX);
    });
    const endDrag = () => {
        if (trimState) trimState.dragTarget = null;
    };
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    previewBtn.addEventListener("click", () => {
        if (!trimState) return;
        if (trimState.playing) {
            stopSoundpadTrimPreview();
            return;
        }
        const ctx = getSoundpadAudioContext();
        if (!ctx || !trimState.audioBuffer) return;
        const startSec = trimState.startMs / 1000;
        const durSec = Math.max(0.05, (trimState.endMs - trimState.startMs) / 1000);
        const source = ctx.createBufferSource();
        source.buffer = trimState.audioBuffer;
        const gain = ctx.createGain();
        gain.gain.value = Math.max(0, Math.min(1.5, soundpadVolume));
        source.connect(gain);
        gain.connect(ctx.destination);
        const startedAt = ctx.currentTime;
        trimState.source = source;
        trimState.playing = true;
        trimState.playheadMs = trimState.startMs;
        previewBtn.textContent = t("soundpad_preview_stop");

        const tick = () => {
            if (!trimState || !trimState.playing) return;
            const elapsedMs = (ctx.currentTime - startedAt) * 1000;
            trimState.playheadMs = Math.min(trimState.endMs, trimState.startMs + elapsedMs);
            drawSoundpadTrimCanvas();
            trimState.rafId = window.requestAnimationFrame(tick);
        };
        source.onended = () => {
            if (trimState?.source === source) stopSoundpadTrimPreview();
        };
        source.start(0, startSec, durSec);
        trimState.rafId = window.requestAnimationFrame(tick);
    });

    applyBtn.addEventListener("click", async () => {
        if (!trimState) return;
        stopSoundpadTrimPreview();
        const { id, startMs, endMs } = trimState;
        applyBtn.disabled = true;
        try {
            const res = await coreRequest("soundpad_trim", { id, startMs, endMs });
            if (res?.state) applySoundpadState(res.state);
            closeModalDialog?.(dialog);
        } catch (error) {
            await showMessage({ title: t("notice"), message: String(error) });
        } finally {
            applyBtn.disabled = false;
        }
    });
}

function renderSoundpadView() {
    const panel = document.querySelector("#tab_soundpad");
    if (!panel) return;

    const existingList = panel.querySelector("#soundpad-list");
    if (!existingList) return;

    const searchInput = panel.querySelector("#soundpad-search");
    if (searchInput) {
        searchInput.placeholder = t("soundpad_search");
        searchInput.setAttribute("aria-label", t("soundpad_search"));
        if (searchInput.value !== soundpadSearchQuery) {
            searchInput.value = soundpadSearchQuery;
        }
    }

    const volumeInput = panel.querySelector("#soundpad-volume");
    const volumeValue = panel.querySelector("#soundpad-volume-value");
    if (volumeInput) volumeInput.value = String(Math.round(soundpadVolume * 100));
    if (volumeValue) volumeValue.textContent = `${Math.round(soundpadVolume * 100)} %`;

    const monitorInput = panel.querySelector("#soundpad-monitor");
    if (monitorInput) monitorInput.checked = soundpadMonitorEnabled;

    const uploadBtn = panel.querySelector("#soundpad-upload-btn");
    if (uploadBtn) {
        uploadBtn.disabled = !coreConnected || soundpadBusyCount > 0;
        const label = uploadBtn.querySelector("span");
        if (label) label.textContent = soundpadBusyCount > 0 ? t("soundpad_uploading") : t("soundpad_add");
    }

    const stopAllBtn = panel.querySelector("#soundpad-stop-all");
    if (stopAllBtn) stopAllBtn.disabled = soundpadPlayingIds.size === 0;

    const shortcutWarn = panel.querySelector("#soundpad-shortcut-warn");
    if (shortcutWarn) {
        const hasLocalOnly = soundpadItems.some(
            (item) => item.shortcut && soundpadLocalOnlyIds.has(item.id),
        );
        shortcutWarn.textContent = hasLocalOnly ? t("soundpad_shortcut_unavailable") : "";
        shortcutWarn.hidden = !hasLocalOnly;
    }

    const query = soundpadSearchQuery.trim().toLowerCase();
    const visibleItems = query
        ? soundpadItems.filter((item) => item.name.toLowerCase().includes(query))
        : soundpadItems;

    existingList.replaceChildren();
    if (soundpadItems.length === 0) {
        const empty = document.createElement("section");
        empty.className = "card soundpad-empty";
        const heading = document.createElement("h3");
        heading.className = "soundpad-empty-title";
        heading.textContent = t("soundpad_empty_title");
        const hint = document.createElement("p");
        hint.className = "soundpad-empty-hint";
        hint.textContent = t("soundpad_empty_hint");
        const addBtn = document.createElement("button");
        addBtn.type = "button";
        addBtn.className = "button button-primary soundpad-upload-btn";
        addBtn.textContent = t("soundpad_add");
        addBtn.disabled = !coreConnected || soundpadBusyCount > 0;
        addBtn.addEventListener("click", () => panel.querySelector("#soundpad-file-input")?.click());
        empty.append(heading, hint, addBtn);
        existingList.append(empty);
        return;
    }

    if (visibleItems.length === 0) {
        const empty = document.createElement("section");
        empty.className = "card soundpad-empty";
        const hint = document.createElement("p");
        hint.className = "soundpad-empty-hint";
        hint.textContent = t("soundpad_no_results");
        empty.append(hint);
        existingList.append(empty);
        return;
    }

    const grid = document.createElement("div");
    grid.className = "soundpad-grid";
    captureSoundpadButton = null;

    visibleItems.forEach((item) => {
        const card = document.createElement("article");
        const isPlaying = soundpadPlayingIds.has(item.id);
        card.className = `card soundpad-card${isPlaying ? " is-playing" : ""}`;
        card.dataset.soundId = item.id;

        const top = document.createElement("div");
        top.className = "soundpad-card-top";

        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "button soundpad-play-btn";
        const playLabel = t(isPlaying ? "soundpad_stop" : "soundpad_play");
        playBtn.setAttribute("aria-label", playLabel);
        playBtn.title = playLabel;
        playBtn.append(createSvgIcon(
            isPlaying ? ["M7 7h10v10H7z"] : ["M8 5v14l11-7z"],
            14,
        ));
        playBtn.addEventListener("click", () => {
            void triggerSoundpadClip(item.id, { stopIfPlaying: true });
        });

        const titleWrap = document.createElement("div");
        titleWrap.className = "soundpad-title-wrap";
        const nameEl = document.createElement("span");
        nameEl.className = "soundpad-name";
        nameEl.textContent = item.name;
        nameEl.title = item.name;
        const durationEl = document.createElement("span");
        durationEl.className = "soundpad-duration";
        durationEl.textContent = formatDurationMs(item.durationMs);
        titleWrap.append(nameEl, durationEl);

        top.append(playBtn, titleWrap);

        const waveCanvas = document.createElement("canvas");
        waveCanvas.className = "soundpad-mini-wave";
        waveCanvas.dataset.soundId = item.id;
        waveCanvas.setAttribute("aria-hidden", "true");

        const footer = document.createElement("div");
        footer.className = "soundpad-card-footer";

        const shortcutWrap = document.createElement("div");
        shortcutWrap.className = "soundpad-shortcut-wrap";

        const shortcutBtn = document.createElement("button");
        shortcutBtn.type = "button";
        const isCapturing = captureSoundpadId === item.id;
        shortcutBtn.className = `button soundpad-shortcut-btn${isCapturing ? " is-capturing" : ""}${!item.shortcut && !isCapturing ? " is-empty" : ""}`;
        const portalDesc = soundpadPortalDescriptions[item.id];
        shortcutBtn.textContent = isCapturing
            ? t("key_capture")
            : (portalDesc || (item.shortcut ? formatHotkey(item.shortcut) : t("soundpad_set_shortcut")));
        shortcutBtn.title = t("soundpad_set_shortcut");
        if (isCapturing) captureSoundpadButton = shortcutBtn;

        shortcutBtn.addEventListener("click", async () => {
            if (captureHotkey) return;
            if (waylandHotkeys && item.shortcut && !soundpadLocalOnlyIds.has(item.id)) {
                try {
                    await invoke("configure_wayland_global_shortcut");
                } catch (error) {
                    await showMessage({ title: t("notice"), message: String(error) });
                }
                return;
            }
            if (captureSoundpadId === item.id) {
                finishSoundpadCapture();
                return;
            }
            captureSoundpadId = item.id;
            renderSoundpadView();
            void configureGlobalHotkey();
        });
        shortcutWrap.append(shortcutBtn);

        if (item.shortcut && !isCapturing) {
            const clearBtn = document.createElement("button");
            clearBtn.type = "button";
            clearBtn.className = "button soundpad-icon-btn";
            clearBtn.setAttribute("aria-label", t("soundpad_clear_shortcut"));
            clearBtn.title = t("soundpad_clear_shortcut");
            clearBtn.append(createSvgIcon(["M18 6 6 18", "M6 6l12 12"], 12));
            clearBtn.addEventListener("click", async () => {
                try {
                    const res = await coreRequest("soundpad_set_shortcut", { id: item.id, shortcut: "" });
                    if (res?.state) applySoundpadState(res.state);
                } catch (error) {
                    await showMessage({ title: t("notice"), message: String(error) });
                }
            });
            shortcutWrap.append(clearBtn);
        }

        const actions = document.createElement("div");
        actions.className = "soundpad-actions";

        const renameBtn = document.createElement("button");
        renameBtn.type = "button";
        renameBtn.className = "button soundpad-icon-btn";
        renameBtn.setAttribute("aria-label", t("soundpad_rename"));
        renameBtn.title = t("soundpad_rename");
        renameBtn.append(createSvgIcon([
            "M12 20h9",
            "M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z",
        ], 13));
        renameBtn.addEventListener("click", () => void renameSoundpadClip(item));

        const trimBtn = document.createElement("button");
        trimBtn.type = "button";
        trimBtn.className = "button soundpad-icon-btn";
        trimBtn.setAttribute("aria-label", t("soundpad_trim"));
        trimBtn.title = t("soundpad_trim");
        trimBtn.append(createSvgIcon([
            "M6 6a3 3 0 1 0 0.01 0Z",
            "M6 18a3 3 0 1 0 0.01 0Z",
            "M20 4 8.12 15.88",
            "M14.47 14.48 20 20",
            "M8.12 8.12 12 12",
        ], 13));
        trimBtn.addEventListener("click", () => void openSoundpadTrimDialog(item));

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "button soundpad-icon-btn button-danger-outline";
        deleteBtn.setAttribute("aria-label", t("soundpad_delete"));
        deleteBtn.title = t("soundpad_delete");
        deleteBtn.append(createSvgIcon([
            "M4 7h16",
            "M9 7V4h6v3",
            "M6 7l1 13h10l1-13",
        ], 13));
        deleteBtn.addEventListener("click", () => void deleteSoundpadClip(item));

        actions.append(renameBtn, trimBtn, deleteBtn);
        footer.append(shortcutWrap, actions);
        card.append(top, waveCanvas, footer);
        grid.append(card);
    });

    existingList.append(grid);
    window.requestAnimationFrame(drawSoundpadMiniWaves);
}

function renderSoundpadTab(panel) {
    panel.classList.add("soundpad-panel");

    const fileInput = document.createElement("input");
    fileInput.id = "soundpad-file-input";
    fileInput.type = "file";
    fileInput.accept = "audio/*,.mp3,.wav,.ogg,.flac,.m4a,.aac,.opus";
    fileInput.multiple = true;
    fileInput.hidden = true;
    fileInput.addEventListener("change", () => {
        if (fileInput.files?.length) void uploadSoundpadFiles(fileInput.files);
        fileInput.value = "";
    });

    const toolbar = document.createElement("section");
    toolbar.className = "card soundpad-toolbar";

    const row = document.createElement("div");
    row.className = "soundpad-toolbar-row";

    const uploadBtn = document.createElement("button");
    uploadBtn.id = "soundpad-upload-btn";
    uploadBtn.type = "button";
    uploadBtn.className = "button button-primary soundpad-upload-btn";
    uploadBtn.append(createSvgIcon([
        "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4",
        "M17 8l-5-5-5 5",
        "M12 3v12",
    ], 14));
    const uploadLabel = document.createElement("span");
    uploadLabel.textContent = t("soundpad_add");
    uploadBtn.append(uploadLabel);
    uploadBtn.addEventListener("click", () => fileInput.click());

    const searchInput = document.createElement("input");
    searchInput.id = "soundpad-search";
    searchInput.type = "search";
    searchInput.className = "soundpad-search";
    searchInput.placeholder = t("soundpad_search");
    searchInput.setAttribute("aria-label", t("soundpad_search"));
    searchInput.addEventListener("input", () => {
        soundpadSearchQuery = searchInput.value;
        renderSoundpadView();
    });

    const stopAllBtn = document.createElement("button");
    stopAllBtn.id = "soundpad-stop-all";
    stopAllBtn.type = "button";
    stopAllBtn.className = "button";
    stopAllBtn.dataset.i18n = "soundpad_stop_all";
    stopAllBtn.textContent = t("soundpad_stop_all");
    stopAllBtn.disabled = true;
    stopAllBtn.addEventListener("click", () => void stopAllSoundpadClips());

    row.append(uploadBtn, searchInput, stopAllBtn);

    const metaRow = document.createElement("div");
    metaRow.className = "soundpad-meta-row";

    const volumeLabel = document.createElement("label");
    volumeLabel.className = "slider-card soundpad-volume-card";
    const volumeHead = document.createElement("span");
    volumeHead.className = "slider-head";
    const volumeTitle = document.createElement("span");
    volumeTitle.className = "slider-title";
    volumeTitle.dataset.i18n = "soundpad_volume";
    volumeTitle.textContent = t("soundpad_volume");
    const volumeOut = document.createElement("output");
    volumeOut.id = "soundpad-volume-value";
    volumeOut.className = "slider-value";
    volumeOut.textContent = "100 %";
    volumeHead.append(volumeTitle, volumeOut);

    const volumeInput = document.createElement("input");
    volumeInput.id = "soundpad-volume";
    volumeInput.type = "range";
    volumeInput.min = "0";
    volumeInput.max = "150";
    volumeInput.step = "1";
    volumeInput.value = "100";
    volumeInput.dataset.i18nLabel = "soundpad_volume";
    volumeInput.setAttribute("aria-label", t("soundpad_volume"));
    volumeInput.addEventListener("input", () => {
        soundpadVolume = Math.max(0, Math.min(1.5, Number(volumeInput.value) / 100));
        volumeOut.textContent = `${Math.round(soundpadVolume * 100)} %`;
        window.clearTimeout(soundpadSettingsTimer);
        soundpadSettingsTimer = window.setTimeout(() => {
            if (!coreConnected) return;
            void coreRequest("soundpad_set_settings", { volume: soundpadVolume }).catch(() => {});
        }, 70);
    });
    volumeLabel.append(volumeHead, volumeInput);

    const monitorSwitch = document.createElement("label");
    monitorSwitch.className = "switch-row";
    const monitorInput = document.createElement("input");
    monitorInput.id = "soundpad-monitor";
    monitorInput.type = "checkbox";
    monitorInput.checked = soundpadMonitorEnabled;
    monitorInput.addEventListener("change", () => {
        soundpadMonitorEnabled = monitorInput.checked;
        if (!soundpadMonitorEnabled) {
            stopLocalSoundpadPreview();
            updateSoundpadPlayingUI();
        }
        if (!coreConnected) return;
        void coreRequest("soundpad_set_settings", { monitorEnabled: soundpadMonitorEnabled })
            .catch((error) => setAudioStatus(String(error), audioRunning, true));
    });
    const monitorTrack = document.createElement("span");
    monitorTrack.className = "switch-track";
    monitorTrack.setAttribute("aria-hidden", "true");
    const monitorText = document.createElement("span");
    monitorText.dataset.i18n = "soundpad_monitor";
    monitorText.textContent = t("soundpad_monitor");
    monitorSwitch.append(monitorInput, monitorTrack, monitorText);

    metaRow.append(volumeLabel, monitorSwitch);

    const shortcutWarn = document.createElement("p");
    shortcutWarn.id = "soundpad-shortcut-warn";
    shortcutWarn.className = "field-label";
    shortcutWarn.hidden = true;

    toolbar.append(row, metaRow, shortcutWarn);

    const listHost = document.createElement("div");
    listHost.id = "soundpad-list";

    panel.addEventListener("dragover", (event) => {
        if (!event.dataTransfer?.types?.includes("Files")) return;
        event.preventDefault();
        panel.classList.add("is-dragover");
    });
    panel.addEventListener("dragleave", (event) => {
        if (!panel.contains(event.relatedTarget)) {
            panel.classList.remove("is-dragover");
        }
    });
    panel.addEventListener("drop", (event) => {
        panel.classList.remove("is-dragover");
        if (!event.dataTransfer?.files?.length) return;
        event.preventDefault();
        void uploadSoundpadFiles(event.dataTransfer.files);
    });

    panel.append(fileInput, toolbar, listHost);
    renderSoundpadView();
}

function renderTabs() {
    const tabList = document.querySelector("#tab-list");
    const content = document.querySelector("#tab-content");
    tabList.replaceChildren();
    content.replaceChildren();

    TAB_DEFS.forEach((definition) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "tab-button";
        button.id = `${definition.id}-button`;
        button.role = "tab";
        button.dataset.tab = definition.id;
        button.dataset.tabLabel = definition.id;
        button.textContent = t(definition.id);
        button.setAttribute("aria-controls", definition.id);
        button.addEventListener("click", () => selectTab(definition.id));
        tabList.append(button);

        const panel = document.createElement("div");
        panel.id = definition.id;
        panel.className = "tab-panel";
        panel.role = "tabpanel";
        panel.setAttribute("aria-labelledby", button.id);
        if (definition.special === "eq") {
            renderEqTab(panel);
        } else if (definition.special === "mixer") {
            renderMixerTab(panel);
        } else if (definition.special === "soundpad") {
            renderSoundpadTab(panel);
        } else {
            GROUPS[definition.groups].forEach((group) => panel.append(renderEffectCard(group)));
        }
        content.append(panel);
    });
    selectTab(currentTab);
    applyLanguage(language);
    renderControlValues();
}

function selectTab(id) {
    if (id !== "tab_soundpad" && captureSoundpadId !== null) finishSoundpadCapture();
    currentTab = id;
    document.querySelectorAll(".tab-button").forEach((button) => {
        const selected = button.dataset.tab === id;
        button.classList.toggle("is-selected", selected);
        button.setAttribute("aria-selected", String(selected));
        button.tabIndex = selected ? 0 : -1;
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.hidden = panel.id !== id;
    });
    if (id === "tab_eq") drawEqCurve();
    if (id === "tab_soundpad") window.requestAnimationFrame(drawSoundpadMiniWaves);
}

function applyLocalPatch(patch) {
    Object.assign(params, patch);
    renderControlValues();
    Object.entries(patch).forEach(([key, value]) => scheduleParameterUpdate(key, value));
}

function resetEqualizer() {
    applyLocalPatch({
        eq_hpf_enabled: true, eq_hpf_hz: 80, eq_lpf_enabled: false, eq_lpf_hz: 12000,
        eq_band1_db: 0, eq_band2_db: 0, eq_band3_db: 0, eq_band4_db: 0, eq_band5_db: 0,
    });
}

function prepareCanvas(canvas) {
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const targetWidth = Math.round(width * ratio);
    const targetHeight = Math.round(height * ratio);
    const resized = canvas.width !== targetWidth || canvas.height !== targetHeight;
    if (resized) {
        canvas.width = targetWidth;
        canvas.height = targetHeight;
    }
    const context = canvas.getContext("2d");
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    return { context, width, height, resized };
}

function drawEqCurve() {
    const canvas = document.querySelector("#eq-canvas");
    if (!canvas || canvas.clientWidth < 2) return;
    const { context, width, height } = prepareCanvas(canvas);
    const colors = themeCanvasColors || readThemeCanvasColors();
    const pad = { left: 36, right: 12, top: 14, bottom: 22 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const minDb = -18;
    const maxDb = 12;
    const yFor = (db) => pad.top + ((maxDb - db) / (maxDb - minDb)) * plotH;

    context.clearRect(0, 0, width, height);
    context.font = '10px "JetBrains Mono", monospace';
    context.textBaseline = "middle";
    [-12, -6, 0, 6, 12].forEach((db) => {
        const y = yFor(db);
        context.strokeStyle = db === 0 ? colors.zero : colors.grid;
        context.lineWidth = 1;
        context.beginPath();
        context.moveTo(pad.left, y);
        context.lineTo(width - pad.right, y);
        context.stroke();
        context.fillStyle = colors.subtle;
        context.fillText(`${db}`, 5, y);
    });
    const frequencies = [20, 100, 500, 1000, 5000, 10000, 20000];
    frequencies.forEach((frequency) => {
        const x = pad.left + (Math.log10(frequency / 20) / 3) * plotW;
        context.strokeStyle = colors.grid;
        context.beginPath();
        context.moveTo(x, pad.top);
        context.lineTo(x, pad.top + plotH);
        context.stroke();
        context.fillStyle = colors.subtle;
        context.textAlign = "center";
        context.fillText(frequency >= 1000 ? `${frequency / 1000}k` : String(frequency), x, height - 9);
    });

    const eqEnabled = Boolean(params.eq_enabled);
    const centers = [120, 400, 1200, 3500, 7500];
    const gains = [1, 2, 3, 4, 5].map((index) => Number(params[`eq_band${index}_db`] || 0));
    context.strokeStyle = eqEnabled ? colors.accent : colors.subtle;
    context.lineWidth = 2;
    context.beginPath();
    for (let i = 0; i <= 180; i += 1) {
        const frequency = 20 * (1000 ** (i / 180));
        const x = pad.left + (i / 180) * plotW;
        let db = 0;
        if (eqEnabled) {
            centers.forEach((center, band) => {
                const distance = Math.log(frequency / center);
                db += gains[band] * Math.exp(-0.5 * (distance / 0.55) ** 2);
            });
            if (params.eq_hpf_enabled && frequency < Number(params.eq_hpf_hz || 80)) {
                db -= Math.min(24, (Math.log(Number(params.eq_hpf_hz || 80) / frequency) / Math.LN2) * 12);
            }
            if (params.eq_lpf_enabled && frequency > Number(params.eq_lpf_hz || 12000)) {
                db -= Math.min(24, (Math.log(frequency / Number(params.eq_lpf_hz || 12000)) / Math.LN2) * 12);
            }
        }
        const y = yFor(Math.max(minDb, Math.min(maxDb, db)));
        if (i === 0) context.moveTo(x, y);
        else context.lineTo(x, y);
    }
    context.stroke();

    const badge = document.querySelector("#eq-hpf-badge");
    if (badge) {
        badge.textContent = !eqEnabled
            ? t("eq_flat")
            : (params.eq_hpf_enabled ? `HPF ${Math.round(params.eq_hpf_hz || 80)} Hz` : "");
    }
}

function drawWaveform(samples) {
    const elements = getMeterElements();
    const canvas = elements.waveform;
    if (!canvas || canvas.clientWidth < 2) return;
    const data = samples?.length ? samples : null;
    let isFlat = !data;
    if (data) {
        isFlat = true;
        for (let i = 0; i < data.length; i += 1) {
            const v = +data[i];
            if (v >= 1e-4 || v <= -1e-4) {
                isFlat = false;
                break;
            }
        }
    }
    const ratio = window.devicePixelRatio || 1;
    const targetWidth = Math.round(canvas.clientWidth * ratio);
    const targetHeight = Math.round(canvas.clientHeight * ratio);
    if (!waveformDirty && isFlat && lastWaveformWasFlat
        && canvas.width === targetWidth && canvas.height === targetHeight) {
        return;
    }

    const { context, width, height } = prepareCanvas(canvas);
    const colors = themeCanvasColors || readThemeCanvasColors();
    context.clearRect(0, 0, width, height);
    context.strokeStyle = colors.grid;
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(0, height / 2);
    context.lineTo(width, height / 2);
    context.stroke();

    context.strokeStyle = colors.accent;
    context.lineWidth = 1.5;
    context.beginPath();
    if (!data || isFlat) {
        context.moveTo(0, height / 2);
        context.lineTo(width, height / 2);
    } else {
        const lastIndex = Math.max(1, data.length - 1);
        for (let index = 0; index < data.length; index += 1) {
            const x = (index / lastIndex) * width;
            const sample = +data[index] || 0;
            const y = height / 2 - Math.max(-1, Math.min(1, sample)) * (height * 0.42);
            if (index === 0) context.moveTo(x, y);
            else context.lineTo(x, y);
        }
    }
    context.stroke();
    waveformDirty = false;
    lastWaveformWasFlat = isFlat;
}

function getMeterElements() {
    if (!meterElements) {
        meterElements = {
            inputMeter: document.querySelector("#input-meter"),
            outputMeter: document.querySelector("#output-meter"),
            inputDb: document.querySelector("#input-db"),
            outputDb: document.querySelector("#output-db"),
            waveform: document.querySelector("#waveform"),
        };
    }
    return meterElements;
}

function updateMeters(meter) {
    const inputLevel = Math.max(0, Math.min(60, Number(meter.inputPeakDb ?? -60) + 60));
    const outputLevel = Math.max(0, Math.min(60, Number(meter.outputPeakDb ?? -60) + 60));
    const elements = getMeterElements();
    const inputWidth = `${(inputLevel / 60) * 100}%`;
    const outputWidth = `${(outputLevel / 60) * 100}%`;
    const inputText = `${inputLevel.toFixed(0)} dB`;
    const outputText = `${outputLevel.toFixed(0)} dB`;

    if (lastMeterDisplay.inputWidth !== inputWidth) {
        lastMeterDisplay.inputWidth = inputWidth;
        elements.inputMeter.style.width = inputWidth;
    }
    if (lastMeterDisplay.outputWidth !== outputWidth) {
        lastMeterDisplay.outputWidth = outputWidth;
        elements.outputMeter.style.width = outputWidth;
    }
    if (lastMeterDisplay.inputText !== inputText) {
        lastMeterDisplay.inputText = inputText;
        elements.inputDb.textContent = inputText;
    }
    if (lastMeterDisplay.outputText !== outputText) {
        lastMeterDisplay.outputText = outputText;
        elements.outputDb.textContent = outputText;
    }

    lastWaveformSamples = Array.isArray(meter.waveform) ? meter.waveform : [];
    drawWaveform(lastWaveformSamples);
    if (Boolean(meter.running) !== audioRunning) {
        audioRunning = Boolean(meter.running);
        setAudioStatus(audioRunning ? t("audio_started") : t("stopped"), audioRunning);
    }
    if (Array.isArray(meter.soundpadPlaying)) {
        const nextIds = new Set(meter.soundpadPlaying);
        if (!soundpadLocalSource && (nextIds.size !== soundpadPlayingIds.size
            || [...nextIds].some((id) => !soundpadPlayingIds.has(id)))) {
            soundpadPlayingIds = nextIds;
            updateSoundpadPlayingUI();
        }
    }
}

async function pollMeters() {
    if (!coreConnected || meterBusy || document.hidden) return;
    meterBusy = true;
    try {
        updateMeters(await coreRequest("meters"));
    } catch {
        // A telemetry hiccup should not interrupt audio controls.
    } finally {
        meterBusy = false;
    }
}

function fillDeviceSelect(select, items, savedIndex, emptyLabel = "no_devices") {
    select.replaceChildren();
    if (items.length === 0) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = t(emptyLabel);
        select.append(option);
        return;
    }
    items.forEach((device) => {
        const option = document.createElement("option");
        option.value = String(device.index);
        option.textContent = device.name;
        select.append(option);
    });
    const saved = items.find((device) => String(device.index) === String(savedIndex));
    select.value = String(saved?.index ?? items[0].index);
}

function isCableInput(device) {
    const normalized = String(device?.name || "").toLowerCase().replace(/[^a-z0-9]/g, "");
    return normalized === "cableinput";
}

function renderDevices() {
    fillDeviceSelect(document.querySelector("#input-device"), devices.inputs, routing.inputIndex);
    const virtualOutputs = devices.outputs.filter((device) => device.isVirtualOutput
        && (!virtualOutputSetupSupported || isCableInput(device)));
    document.querySelector("#configure-virtual-output").hidden =
        !virtualOutputSetupSupported || !virtualOutputSetupCanRetry
        || (virtualOutputs.length > 0 && virtualMicrophoneAvailable);
    const preferredOutput = virtualOutputs.find((device) => /cable\s*input/i.test(device.name))
        || virtualOutputs.find((device) => /vb[\s-]*audio/i.test(device.name))
        || virtualOutputs[0];
    routing.outputIndex = String(preferredOutput?.index ?? "");
    updateRoutingFromControls();
}

function updateRoutingFromControls() {
    routing = {
        inputIndex: document.querySelector("#input-device").value,
        outputIndex: String(routing.outputIndex ?? ""),
        blocksize: document.querySelector("#latency-select").value || "512",
        monitorEnabled: document.querySelector("#monitor-enabled").checked,
    };
    saveRouting();
}

async function updateMonitor(control) {
    const enabled = control.checked;
    updateRoutingFromControls();
    if (!audioRunning) return;

    control.disabled = true;
    try {
        await coreRequest("set_monitor", { enabled });
    } catch (error) {
        control.checked = false;
        updateRoutingFromControls();
        setAudioStatus(String(error), audioRunning, true);
    } finally {
        control.disabled = false;
    }
}

async function refreshDevices() {
    const button = document.querySelector("#refresh-devices");
    button.disabled = true;
    try {
        await enqueueAudioOperation(async () => {
            if (audioRunning) {
                await coreRequest("stop_audio");
                audioRunning = false;
            }
            devices = await coreRequest("refresh_devices");
            renderDevices();
            setAudioStatus(t("devices_refreshed"), audioRunning);
            await startAudio();
        });
    } catch (error) {
        setAudioStatus(String(error), audioRunning, true);
    } finally {
        button.disabled = false;
    }
}

async function configureVirtualOutput() {
    const button = document.querySelector("#configure-virtual-output");
    button.disabled = true;
    try {
        const setup = await coreRequest("ensure_virtual_output");
        virtualOutputSetupSupported = setup.supported === true;
        virtualOutputSetupCanRetry = setup.canRetry === true;
        virtualMicrophoneAvailable = setup.microphoneAvailable !== false;
        devices = await coreRequest("list_devices");
        renderDevices();
        if (setup.available && virtualMicrophoneAvailable
      && devices.outputs.some((device) => device.isVirtualOutput
        && (!virtualOutputSetupSupported || isCableInput(device)))) {
            await ensureAudioRunning();
        } else {
            setAudioStatus(
                setup.message || (!virtualMicrophoneAvailable
                    ? t("virtual_microphone_setup_failed")
                    : t("virtual_output_setup_failed")),
                false,
                true,
            );
        }
    } catch (error) {
        setAudioStatus(String(error), false, true);
    } finally {
        button.disabled = false;
    }
}

function renderPresets() {
    const select = document.querySelector("#preset-select");
    const value = selectedPreset;
    select.replaceChildren();
    const current = document.createElement("option");
    current.value = "";
    current.textContent = t("current_config");
    select.append(current);
    presetNames.builtIn.forEach((name) => {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = name;
        select.append(option);
    });
    presetNames.custom.forEach((name) => {
        const option = document.createElement("option");
        option.value = `★ ${name}`;
        option.textContent = `★ ${name}`;
        select.append(option);
    });
    select.value = [...select.options].some((option) => option.value === value) ? value : "";
    document.querySelector("#delete-preset").disabled = !select.value.startsWith("★ ");
}

async function refreshPresets() {
    presetNames = await coreRequest("list_presets");
    renderPresets();
}

async function applyPreset(value) {
    const custom = value.startsWith("★ ");
    const name = custom ? value.slice(2) : value;
    if (!name) return;
    window.clearTimeout(paramTimer);
    try {
        await flushParameterUpdates();
        const applied = await coreRequest("apply_preset", { name, custom });
        const merged = mergePresetAppliedParams({
            appliedParams: applied,
            liveBypass: params.bypass,
            pttState,
        });
        params = merged.nextParams;
        pttState = merged.nextPttState;
        if (merged.needsBypassSync) {
            scheduleParameterUpdate("bypass", params.bypass, true);
        }
        selectedPreset = value;
        saveVoiceSettings();
        renderPresets();
        renderControlValues();
        if (merged.shouldFinishLingerNow) {
            releaseHeldHotkey(true);
        }
        setAudioStatus(`${t("preset")}: ${name}`, audioRunning);
    } catch (error) {
        renderPresets();
        setAudioStatus(String(error), audioRunning, true);
    }
}

async function savePreset() {
    const name = await showMessage({
        type: "input", title: t("save"), message: t("save_preset_prompt"), acceptLabel: t("save"),
    });
    if (name === null) return;
    try {
        window.clearTimeout(paramTimer);
        await flushParameterUpdates();
        await coreRequest("save_preset", { name });
        selectedPreset = `★ ${name}`;
        saveVoiceSettings();
        await refreshPresets();
        setAudioStatus(t("preset_saved"), audioRunning);
    } catch (error) {
        await showMessage({ title: t("notice"), message: String(error) });
    }
}

async function deletePreset() {
    const selected = document.querySelector("#preset-select").value;
    if (!selected.startsWith("★ ")) {
        await showMessage({ title: t("notice"), message: t("only_custom_delete") });
        return;
    }
    const name = selected.slice(2);
    if (!(await showMessage({
        type: "confirm", title: t("delete"),
        message: t("delete_preset_confirm").replace("{name}", () => name),
        acceptLabel: t("delete"), danger: true,
    }))) return;
    try {
        window.clearTimeout(paramTimer);
        await flushParameterUpdates();
        await coreRequest("delete_preset", { name });
        selectedPreset = "";
        const applied = await coreRequest("apply_preset", { name: "Normal", custom: false });
        const merged = mergePresetAppliedParams({
            appliedParams: applied,
            liveBypass: params.bypass,
            pttState,
        });
        params = merged.nextParams;
        pttState = merged.nextPttState;
        if (merged.needsBypassSync) {
            scheduleParameterUpdate("bypass", params.bypass, true);
        }
        saveVoiceSettings();
        await refreshPresets();
        renderControlValues();
        if (merged.shouldFinishLingerNow) {
            releaseHeldHotkey(true);
        }
        setAudioStatus(t("preset_deleted"), audioRunning);
    } catch (error) {
        await showMessage({ title: t("notice"), message: String(error) });
    }
}

async function startAudio(restart = false) {
    const monitorControl = document.querySelector("#monitor-enabled");
    if (!coreConnected || (audioRunning && !restart)) return;
    monitorControl.disabled = true;
    try {
        if (audioRunning) {
            await coreRequest("stop_audio");
            audioRunning = false;
        }

        updateRoutingFromControls();
        const inputIndex = Number(routing.inputIndex);
        const outputIndex = Number(routing.outputIndex);
        if (virtualOutputSetupSupported && !virtualMicrophoneAvailable) {
            setAudioStatus(t("virtual_microphone_setup_failed"), false, true);
            return;
        }
        if (routing.inputIndex === "" || !Number.isInteger(inputIndex)) {
            setAudioStatus(t("start_required_devices"), false, true);
            return;
        }
        const virtualOutput = devices.outputs.some((device) => device.isVirtualOutput
            && device.index === outputIndex
            && (!virtualOutputSetupSupported || isCableInput(device)));
        if (!virtualOutput) {
            setAudioStatus(t("virtual_output_required"), false, true);
            return;
        }
        setAudioStatus(t("audio_starting"), false);
        const result = await coreRequest("start_audio", {
            input_index: inputIndex,
            output_index: outputIndex,
            blocksize: Number(routing.blocksize) || 512,
            monitor_enabled: routing.monitorEnabled,
        });
        audioRunning = Boolean(result.started);
        if (audioRunning) {
            stopLocalSoundpadPreview();
            updateSoundpadPlayingUI();
        }
        setAudioStatus(result.monitorError || result.message || (audioRunning ? t("audio_started") : t("stopped")),
            audioRunning, !audioRunning || Boolean(result.monitorError));
    } catch (error) {
        setAudioStatus(`${t("audio_error")}: ${String(error)}`, audioRunning, true);
    } finally {
        monitorControl.disabled = false;
    }
}

function enqueueAudioOperation(operation) {
    const result = audioOperationQueue.then(operation, operation);
    audioOperationQueue = result.catch((error) => {
        setAudioStatus(`${t("audio_error")}: ${String(error)}`, audioRunning, true);
    });
    return result;
}

function ensureAudioRunning(restart = false) {
    return enqueueAudioOperation(() => startAudio(restart));
}

function cancelBypassRelease() {
    if (hotkeyReleaseTimer !== null) {
        window.clearTimeout(hotkeyReleaseTimer);
        hotkeyReleaseTimer = null;
    }
    pttState = { ...pttState, lingerActive: false };
}

function setBypass(enabled) {
    params.bypass = Boolean(enabled);
    updateBypassButton();
    scheduleParameterUpdate("bypass", params.bypass, true);
}

function releaseHeldHotkey(immediate = false) {
    const plan = planHotkeyRelease(pttState, {
        immediate,
        holdMode: Boolean(document.querySelector("#hotkey-hold")?.checked),
        echoEnabled: Boolean(params.echo_enabled),
        echoLingerMs: params.echo_linger_ms,
    });
    if (plan.cancelLingerTimer) cancelBypassRelease();
    pttState = plan.nextPttState;

    if (plan.action === "noop" || plan.action === "keep_linger") {
        return;
    }
    if (plan.action === "restore_now") {
        if (plan.restoreBypass !== null) setBypass(plan.restoreBypass);
        return;
    }

    hotkeyReleaseTimer = window.setTimeout(() => {
        hotkeyReleaseTimer = null;
        const completed = completeHotkeyRelease(pttState);
        pttState = completed.nextPttState;
        if (completed.restoreBypass !== null) setBypass(completed.restoreBypass);
    }, plan.delayMs);
}

function pressHotkey() {
    if (captureHotkey || !document.querySelector("#hotkey-enabled").checked) return;
    const plan = beginHotkeyPress(pttState, {
        bypass: params.bypass,
        holdMode: Boolean(document.querySelector("#hotkey-hold")?.checked),
    });
    if (!plan.changed) return;
    if (plan.cancelLingerTimer) cancelBypassRelease();
    pttState = plan.nextPttState;
    if (plan.nextBypass !== null) setBypass(plan.nextBypass);
    playHotkeyFeedback();
}

function renderGlobalHotkeyStatus() {
    const status = document.querySelector("#hotkey-status");
    if (!captureHotkey) {
        document.querySelector("#hotkey-key").textContent =
            portalHotkeyDescription || formatHotkey(hotkey);
    }
    status.textContent = hotkeyGlobalError ? t("hotkey_local_only") : "";
    status.title = hotkeyGlobalError;
    status.hidden = !status.textContent;
}

function handleGlobalHotkey(state) {
    if (waylandHotkeys && typeof state?.description === "string") {
        portalHotkeyDescription = state.description;
        renderGlobalHotkeyStatus();
        return;
    }
    if (state === "Pressed" && registeredHotkey === hotkey) pressHotkey();
    if (state === "Released") releaseHeldHotkey();
    if (state === "Unavailable") {
        releaseHeldHotkey(true);
        registeredHotkey = null;
        portalHotkeyDescription = "";
        hotkeyGlobalError = "XDG GlobalShortcuts session closed";
        renderGlobalHotkeyStatus();
    }
}

function handleSoundpadGlobalHotkey(payload) {
    if (!payload || typeof payload.id !== "string") return;
    if (waylandHotkeys && typeof payload.description === "string") {
        soundpadPortalDescriptions[payload.id] = payload.description;
        renderSoundpadView();
        return;
    }
    if (captureHotkey || captureSoundpadId !== null) return;
    void triggerSoundpadClip(payload.id, { stopIfPlaying: false });
}

function configureGlobalHotkey() {
    if (!("__TAURI_INTERNALS__" in window)) return Promise.resolve();

    hotkeyRegistrationQueue = hotkeyRegistrationQueue.then(async () => {
        const hotkeyEnabled = document.querySelector("#hotkey-enabled")?.checked !== false;
        const desiredHotkey = !captureHotkey && hotkeyEnabled ? hotkey : null;
        const activeSoundpadEntries = captureSoundpadId === null
            ? soundpadItems
                .filter((item) => Boolean(item.shortcut))
                .filter((item) => !(desiredHotkey && item.shortcut === desiredHotkey))
                .map((item) => ({ id: item.id, shortcut: item.shortcut }))
            : [];
        const nextSoundpadSig = activeSoundpadEntries.map((entry) => `${entry.id}:${entry.shortcut}`).join("|");
        if (registeredHotkey === desiredHotkey
            && soundpadRegisteredKeySig === nextSoundpadSig
            && (!hotkeyGlobalError || desiredHotkey)) {
            return;
        }
        try {
            if (desiredHotkey) {
                listenForGlobalHotkey ??= await listen("voxcraft-global-hotkey", ({ payload }) => {
                    handleGlobalHotkey(payload);
                });
            }
            if (activeSoundpadEntries.length) {
                listenForSoundpadHotkey ??= await listen("voxcraft-soundpad-hotkey", ({ payload }) => {
                    handleSoundpadGlobalHotkey(payload);
                });
            }
            const previous = registeredHotkey;
            let nextRegisteredHotkey = registeredHotkey;
            let nextHotkeyError = "";
            portalHotkeyDescription = "";
            soundpadPortalDescriptions = {};
            soundpadLocalOnlyIds = new Set();
            if (previous || desiredHotkey || soundpadRegisteredKeySig || nextSoundpadSig) {
                waylandHotkeys ??= await invoke("is_wayland_session");
                if (waylandHotkeys) {
                    nextRegisteredHotkey = null;
                    const desiredMouseBypass = Boolean(desiredHotkey && isMouseHotkey(desiredHotkey));
                    const desiredPortalBypass = desiredMouseBypass ? null : desiredHotkey;
                    if (desiredMouseBypass) {
                        nextHotkeyError = "Botões do mouse funcionam apenas com a janela focada nesta plataforma.";
                    }
                    try {
                        const portalResult = await invoke("set_wayland_global_shortcut", {
                            shortcut: desiredPortalBypass,
                            soundpadShortcuts: activeSoundpadEntries,
                        });
                        portalHotkeyDescription = portalResult?.bypassDescription || "";
                        soundpadPortalDescriptions = portalResult?.soundpadDescriptions || {};
                        if (desiredPortalBypass && portalHotkeyDescription) {
                            nextRegisteredHotkey = desiredPortalBypass;
                        } else if (desiredPortalBypass) {
                            nextHotkeyError = "Atalho global indisponível no portal Wayland.";
                        }
                        activeSoundpadEntries.forEach((entry) => {
                            if (!soundpadPortalDescriptions[entry.id]) {
                                soundpadLocalOnlyIds.add(entry.id);
                            }
                        });
                    } catch (error) {
                        nextHotkeyError = String(error);
                        activeSoundpadEntries.forEach((entry) => soundpadLocalOnlyIds.add(entry.id));
                    }
                } else {
                    if (previous && previous !== desiredHotkey) {
                        await invoke("configure_native_hotkey", { shortcut: previous, enabled: false });
                        nextRegisteredHotkey = null;
                    }
                    if (!desiredHotkey) {
                        nextRegisteredHotkey = null;
                    } else if (previous !== desiredHotkey || hotkeyGlobalError) {
                        try {
                            await invoke("configure_native_hotkey", { shortcut: desiredHotkey, enabled: true });
                            nextRegisteredHotkey = desiredHotkey;
                        } catch (error) {
                            nextRegisteredHotkey = null;
                            nextHotkeyError = String(error);
                        }
                    }
                    const soundpadErrors = await invoke("configure_soundpad_hotkeys", {
                        entries: activeSoundpadEntries,
                    });
                    soundpadLocalOnlyIds = new Set(Object.keys(soundpadErrors || {}));
                }
            }
            releaseHeldHotkey(true);
            registeredHotkey = nextRegisteredHotkey;
            soundpadRegisteredKeySig = nextSoundpadSig;
            hotkeyGlobalError = nextHotkeyError;
        } catch (error) {
            registeredHotkey = null;
            hotkeyGlobalError = String(error);
            activeSoundpadEntries.forEach((entry) => soundpadLocalOnlyIds.add(entry.id));
            console.error("Não foi possível configurar o atalho global:", error);
        }
        renderGlobalHotkeyStatus();
        renderSoundpadView();
    });

    return hotkeyRegistrationQueue;
}

function setupHotkey() {
    playHotkeyFeedback = setupHotkeyFeedback();
    const keyButton = document.querySelector("#hotkey-key");
    const hotkeyEnabledControl = document.querySelector("#hotkey-enabled");
    const hotkeyHoldControl = document.querySelector("#hotkey-hold");
    const hotkeyDelayControl = document.querySelector("#hotkey-delay");

    hotkey = normalizeHotkey(hotkey);
    localStorage.setItem("voxcraft-hotkey", hotkey);
    const finishCapture = () => {
        const wasCapturing = captureHotkey;
        captureHotkey = false;
        keyButton.classList.remove("is-capturing");
        renderGlobalHotkeyStatus();
        if (wasCapturing) void configureGlobalHotkey();
    };
    keyButton.textContent = formatHotkey(hotkey);
    keyButton.addEventListener("click", async () => {
        await hotkeyRegistrationQueue;
        if (waylandHotkeys && registeredHotkey) {
            keyButton.disabled = true;
            try {
                await invoke("configure_wayland_global_shortcut");
            } catch (error) {
                await showMessage({ title: t("notice"), message: String(error) });
            } finally {
                keyButton.disabled = false;
            }
            return;
        }
        captureHotkey = true;
        releaseHeldHotkey(true);
        keyButton.textContent = t("key_capture");
        keyButton.classList.add("is-capturing");
        void configureGlobalHotkey();
    });
    document.querySelector("#settings-dialog").addEventListener("close", finishCapture);

    hotkeyEnabledControl.checked = localStorage.getItem("voxcraft-hotkey-enabled") !== "false";
    hotkeyHoldControl.checked = localStorage.getItem("voxcraft-hotkey-hold") === "true";
    localStorage.removeItem("voxcraft-hotkey-delay");
    hotkeyDelayControl.setAttribute("aria-label", t("ptt_release_delay"));

    const syncHotkeyHoldControl = () => {
        hotkeyHoldControl.disabled = !hotkeyEnabledControl.checked;
        if (hotkeyHoldControl.disabled && hotkeyHoldControl.checked) {
            hotkeyHoldControl.checked = false;
            localStorage.setItem("voxcraft-hotkey-hold", "false");
        }
        hotkeyDelayControl.disabled = !hotkeyEnabledControl.checked || !hotkeyHoldControl.checked;
    };
    syncHotkeyHoldControl();
    hotkeyEnabledControl.addEventListener("change", (event) => {
        localStorage.setItem("voxcraft-hotkey-enabled", String(event.target.checked));
        if (!event.target.checked) releaseHeldHotkey(true);
        syncHotkeyHoldControl();
        void configureGlobalHotkey();
    });
    hotkeyHoldControl.addEventListener("change", (event) => {
        if (!hotkeyEnabledControl.checked) return;
        localStorage.setItem("voxcraft-hotkey-hold", String(event.target.checked));
        releaseHeldHotkey(true);
        syncHotkeyHoldControl();
    });
    hotkeyDelayControl.addEventListener("input", () => {
        setEchoLingerDelayMs(hotkeyDelayControl.value);
    });

    let suppressMouseUpButton = null;
    const commitSoundpadShortcutCapture = (captured) => {
        const targetId = captureSoundpadId;
        finishSoundpadCapture();
        if (!captured || !targetId) return;
        if (hotkeyEnabledControl.checked && captured === hotkey) {
            void showMessage({ title: t("notice"), message: t("soundpad_hotkey_conflict") });
            return;
        }
        void coreRequest("soundpad_set_shortcut", { id: targetId, shortcut: captured })
            .then((res) => {
                if (res?.state) applySoundpadState(res.state);
            })
            .catch((error) => showMessage({ title: t("notice"), message: String(error) }));
    };

    window.addEventListener("keydown", (event) => {
        if (captureSoundpadId !== null) {
            event.preventDefault();
            event.stopImmediatePropagation();
            const modifiers = hotkeyModifiersFromEvent(event);
            if (event.code === "Escape" && modifiers.length === 0) {
                finishSoundpadCapture();
                return;
            }
            if (modifierKeyFromEvent(event)) {
                if (captureSoundpadButton) {
                    captureSoundpadButton.textContent = formatHotkeyCapture(modifiers);
                }
                return;
            }
            const key = normalizeHotkeyKey(event.code || event.key);
            commitSoundpadShortcutCapture(normalizeOptionalHotkey([...modifiers, key].join("+")));
            return;
        }
        if (captureHotkey) {
            event.preventDefault();
            event.stopImmediatePropagation();
            const modifiers = hotkeyModifiersFromEvent(event);
            if (event.code === "Escape" && modifiers.length === 0) {
                finishCapture();
                return;
            }

            if (modifierKeyFromEvent(event)) {
                keyButton.textContent = formatHotkeyCapture(modifiers);
                return;
            }

            const key = normalizeHotkeyKey(event.code || event.key);
            hotkey = normalizeHotkey([...modifiers, key].join("+"));
            localStorage.setItem("voxcraft-hotkey", hotkey);
            finishCapture();
            return;
        }
        const target = event.target;
        const isFormControl = target instanceof HTMLElement
            && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName);

        if (!event.repeat && !isFormControl) {
            const matchedClip = soundpadItems.find((item) => {
                if (!item.shortcut) return false;
                if (!matchesHotkeyEvent(event, item.shortcut)) return false;
                const isBrowserMode = !("__TAURI_INTERNALS__" in window);
                return isBrowserMode || Boolean(hotkeyGlobalError) || soundpadLocalOnlyIds.has(item.id);
            });
            if (matchedClip) {
                event.preventDefault();
                void triggerSoundpadClip(matchedClip.id, { stopIfPlaying: false });
                return;
            }
        }

        if (registeredHotkey === hotkey || event.repeat
            || !hotkeyEnabledControl.checked
            || !matchesHotkeyEvent(event, hotkey)) return;
        if (isFormControl) return;
        event.preventDefault();
        pressHotkey();
    });
    window.addEventListener("keyup", (event) => {
        if (captureSoundpadId !== null && modifierKeyFromEvent(event)) {
            if (captureSoundpadButton) {
                captureSoundpadButton.textContent = formatHotkeyCapture(hotkeyModifiersFromEvent(event));
            }
            return;
        }
        if (captureHotkey && modifierKeyFromEvent(event)) {
            keyButton.textContent = formatHotkeyCapture(hotkeyModifiersFromEvent(event));
            return;
        }
        const modifier = modifierKeyFromEvent(event);
        const { key, modifiers } = hotkeyParts(hotkey);
        const eventKey = eventHotkeyKey(event);
        if (registeredHotkey !== hotkey && pttState.hotkeyDown
            && (eventKey === key || (modifier && modifiers.has(modifier)))) {
            releaseHeldHotkey();
        }
    });
    window.addEventListener("mousedown", (event) => {
        if (isBrowserNavigationMouseButton(event.button)) {
            event.preventDefault();
        }
        const mouseToken = mouseButtonTokenFromEvent(event);
        if (!mouseToken) return;

        if (captureSoundpadId !== null) {
            event.preventDefault();
            event.stopImmediatePropagation();
            suppressMouseUpButton = event.button;
            const modifiers = hotkeyModifiersFromEvent(event);
            commitSoundpadShortcutCapture(normalizeOptionalHotkey([...modifiers, mouseToken].join("+")));
            return;
        }
        if (captureHotkey) {
            event.preventDefault();
            event.stopImmediatePropagation();
            suppressMouseUpButton = event.button;
            const modifiers = hotkeyModifiersFromEvent(event);
            hotkey = normalizeHotkey([...modifiers, mouseToken].join("+"));
            localStorage.setItem("voxcraft-hotkey", hotkey);
            finishCapture();
            return;
        }

        const matchedClip = soundpadItems.find((item) => {
            if (!item.shortcut) return false;
            if (!matchesHotkeyEvent(event, item.shortcut)) return false;
            const isBrowserMode = !("__TAURI_INTERNALS__" in window);
            return isBrowserMode || Boolean(hotkeyGlobalError) || soundpadLocalOnlyIds.has(item.id);
        });
        if (matchedClip) {
            event.preventDefault();
            void triggerSoundpadClip(matchedClip.id, { stopIfPlaying: false });
            return;
        }

        if (registeredHotkey === hotkey
            || !hotkeyEnabledControl.checked
            || !matchesHotkeyEvent(event, hotkey)) return;
        event.preventDefault();
        pressHotkey();
    }, true);
    window.addEventListener("mouseup", (event) => {
        if (isBrowserNavigationMouseButton(event.button)) {
            event.preventDefault();
        }
        if (suppressMouseUpButton === event.button) {
            suppressMouseUpButton = null;
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }
        const mouseToken = mouseButtonTokenFromEvent(event);
        if (!mouseToken) return;
        if (registeredHotkey !== hotkey && pttState.hotkeyDown
            && mouseToken === hotkeyParts(hotkey).key) {
            event.preventDefault();
            releaseHeldHotkey();
        }
    }, true);
    window.addEventListener("auxclick", (event) => {
        if (isBrowserNavigationMouseButton(event.button)) {
            event.preventDefault();
            event.stopPropagation();
        }
    }, true);
    window.addEventListener("blur", () => {
        suppressMouseUpButton = null;
        if (captureSoundpadId !== null) finishSoundpadCapture();
        if (registeredHotkey !== hotkey) releaseHeldHotkey();
    });

    void configureGlobalHotkey();
}

function applyStoredThemeAndLanguage() {
    buildThemePicker();
    document.querySelector("#language-select").value = language;
    applyTheme(theme);
    applyLanguage(language);
}

function buildDynamicsControls() {
    const container = document.querySelector("#dynamics-controls");
    container.append(
        createSlider(slider("input_gain_db", "input_gain", -20, 20, 0.5, "dB")),
        createToggleSlider(
            "noise_suppression_enabled",
            "noise_suppression",
            slider("noise_suppression_level", "noise_suppression_level", 0, 3, 1, "", 1, true),
        ),
        createToggleSlider(
            "echo_cancellation_enabled",
            "echo_cancellation",
            slider("echo_cancellation_level", "echo_cancellation_level", 0, 3, 1, "", 1, true),
        ),
        createSlider(slider("comp_threshold_db", "comp_thresh", -20, -4, 0.5, "dB")),
        createSlider(slider("output_gain_db", "output_vol", -20, 20, 0.5, "dB")),
    );
}

function setupDialogs() {
    const modalLayer = document.querySelector("#modal-layer");
    const appShell = document.querySelector(".app-shell");
    const titlebar = appShell.querySelector(".window-titlebar");
    const dialogs = [...document.querySelectorAll(".dialog")];
    let activeDialog = null;
    let restoreFocusTo = null;
    const messageDialog = document.querySelector("#message-dialog");
    const messageForm = document.querySelector("#message-form");
    const messageTitle = document.querySelector("#message-title");
    const messageText = document.querySelector("#message-text");
    const messageInput = document.querySelector("#message-input");
    const messageCancel = document.querySelector("#message-cancel");
    const messageAccept = document.querySelector("#message-accept");
    let pendingMessage = null;

    const setContentInert = (inert) => {
        for (const child of appShell.children) {
            if (child !== titlebar && child !== modalLayer) child.inert = inert;
        }
    };

    const closeDialog = (dialog) => {
        if (dialog.open) dialog.close();
    };

    const openDialog = (dialog, initialFocus) => {
        if (activeDialog === dialog) return;
        if (captureSoundpadId !== null) finishSoundpadCapture();
        const trigger = activeDialog ? restoreFocusTo : document.activeElement;
        if (activeDialog) closeDialog(activeDialog);

        restoreFocusTo = trigger;
        activeDialog = dialog;
        modalLayer.hidden = false;
        setContentInert(true);
        dialog.setAttribute("aria-modal", "true");
        dialog.show();

        const firstFocusable = dialog.querySelector(
            '[autofocus], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        );
        (initialFocus || firstFocusable || dialog).focus();
    };

    for (const dialog of dialogs) {
        dialog.addEventListener("close", () => {
            if (dialog === messageDialog && pendingMessage) {
                const { resolve, value } = pendingMessage;
                pendingMessage = null;
                resolve(value);
            }
            if (activeDialog !== dialog) return;
            activeDialog = null;
            dialog.removeAttribute("aria-modal");
            modalLayer.hidden = true;
            setContentInert(false);

            if (restoreFocusTo instanceof HTMLElement && restoreFocusTo.isConnected) {
                restoreFocusTo.focus({ preventScroll: true });
            }
            restoreFocusTo = null;
        });
    }

    openModalDialog = openDialog;
    closeModalDialog = closeDialog;

    showMessage = ({ type = "alert", title, message, acceptLabel = "OK", danger = false, initialValue = "" }) => {
        if (pendingMessage) return Promise.resolve(null);

        messageTitle.textContent = title;
        messageText.textContent = message;
        messageInput.value = initialValue;
        messageInput.hidden = type !== "input";
        messageCancel.hidden = type === "alert";
        messageAccept.disabled = type === "input" && !String(initialValue).trim();
        messageAccept.textContent = acceptLabel;
        messageAccept.classList.toggle("button-danger", danger);
        messageAccept.classList.toggle("button-primary", !danger);

        return new Promise((resolve) => {
            pendingMessage = { resolve, value: null, type };
            openDialog(messageDialog, type === "input" ? messageInput
                : type === "confirm" ? messageCancel : messageAccept);
            if (type === "input" && initialValue) messageInput.select();
        });
    };

    messageInput.addEventListener("input", () => {
        messageAccept.disabled = !messageInput.value.trim();
    });
    messageForm.addEventListener("submit", (event) => {
        event.preventDefault();
        if (!pendingMessage || messageAccept.disabled) return;
        pendingMessage.value = pendingMessage.type === "input" ? messageInput.value.trim() : true;
        closeDialog(messageDialog);
    });

    window.addEventListener("keydown", (event) => {
        if (!activeDialog || captureHotkey) return;

        if (event.key === "Escape") {
            event.preventDefault();
            event.stopImmediatePropagation();
            closeDialog(activeDialog);
            return;
        }
        if (event.key !== "Tab") return;

        const focusable = [...activeDialog.querySelectorAll(
            'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
        )].filter((element) => element.getClientRects().length > 0);
        if (focusable.length === 0) {
            event.preventDefault();
            activeDialog.focus();
            return;
        }

        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (!activeDialog.contains(document.activeElement)) {
            event.preventDefault();
            (event.shiftKey ? last : first).focus();
        } else if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    }, true);

    document.querySelector("#open-settings").addEventListener("click", () => {
        if (pendingMessage) return;
        openDialog(document.querySelector("#settings-dialog"));
        void syncAutostartState();
    });
    document.querySelector("#open-updates").addEventListener("click", () => {
        const dialog = document.querySelector("#updates-dialog");
        if (pendingMessage) return;
        openDialog(dialog);
        const button = document.querySelector("#check-updates");
        if (button.dataset.action === "check") button.click();
    });
    document.querySelectorAll("[data-close-dialog]").forEach((button) => {
        button.addEventListener("click", () =>
            closeDialog(document.querySelector(`#${button.dataset.closeDialog}`)));
    });
    setupSoundpadTrimDialog();
    document.querySelector("#language-select").addEventListener("change", (event) => applyLanguage(event.target.value));
}

function setupEvents() {
    document.querySelector("#preset-select").addEventListener("change", (event) => {
        const value = event.target.value;
        if (value) {
            void applyPreset(value);
        } else {
            selectedPreset = "";
            saveVoiceSettings();
            renderPresets();
        }
    });
    document.querySelector("#save-preset").addEventListener("click", () => void savePreset());
    document.querySelector("#delete-preset").addEventListener("click", () => void deletePreset());
    document.querySelector("#bypass-button").addEventListener("click", () => {
        cancelBypassRelease();
        pttState = createPttState();
        setBypass(!params.bypass);
    });
    document.querySelector("#refresh-devices").addEventListener("click", () => void refreshDevices());
    document.querySelector("#configure-virtual-output").addEventListener("click", () => void configureVirtualOutput());
    ["input-device", "latency-select"].forEach((id) => {
        document.querySelector(`#${id}`).addEventListener("change", () => {
            updateRoutingFromControls();
            if (coreConnected) void ensureAudioRunning(true);
        });
    });
    const latencySelect = document.querySelector("#latency-select");
    const savedBlocksize = String(routing.blocksize);
    if ([...latencySelect.options].some((option) => option.value === savedBlocksize)) {
        latencySelect.value = savedBlocksize;
    }
    const monitorControl = document.querySelector("#monitor-enabled");
    monitorControl.checked = routing.monitorEnabled === true;
    monitorControl.addEventListener("change", () => void updateMonitor(monitorControl));
}

async function connectCore() {
    if (!("__TAURI_INTERNALS__" in window)) {
        setAudioStatus(t("browser_mode"), false, true);
        return;
    }

    setAudioStatus(t("core_starting"), false);
    try {
        const status = await invoke("get_runtime_status");
        if (!status.coreConnected) {
            setAudioStatus(status.message || t("core_unavailable"), false, true);
            return;
        }
        const [loadedParams, presetList, soundpadState] = await Promise.all([
            coreRequest("get_params"),
            coreRequest("list_presets"),
            coreRequest("soundpad_list"),
        ]);
        let virtualOutputSetup = {
            supported: false,
            available: false,
            microphoneAvailable: true,
            created: false,
            canRetry: false,
            message: null,
        };
        try {
            virtualOutputSetup = await coreRequest("ensure_virtual_output");
        } catch (error) {
            virtualOutputSetup.message = String(error);
        }
        virtualOutputSetupSupported = virtualOutputSetup.supported === true;
        virtualOutputSetupCanRetry = virtualOutputSetup.canRetry === true;
        virtualMicrophoneAvailable = virtualOutputSetup.microphoneAvailable !== false;
        const deviceList = await coreRequest("list_devices");
        const saved = readStoredVoiceSettings();
        const savedParams = Object.fromEntries(Object.entries(loadedParams).flatMap(([key, fallback]) => {
            let value = saved.params?.[key];
            if (typeof value !== typeof fallback) return [];
            if (typeof value === "number" && !Number.isFinite(value)) return [];
            if (key === "noise_suppression_level" || key === "echo_cancellation_level") {
                const rounded = Math.round(value);
                value = Math.max(0, Math.min(3, rounded));
            } else if (key === "echo_linger_ms") {
                value = clampPttDelayMs(value);
            } else if (key === "input_gain_db" || key === "output_gain_db") {
                value = Math.max(-20, Math.min(20, value));
            } else if (key === "comp_threshold_db") {
                value = Math.max(-20, Math.min(-4, value));
            } else if (key === "gate_threshold_db") {
                value = Math.max(-60, Math.min(-30, value));
            } else if (key === "output_gate_threshold_db") {
                value = Math.max(-30, Math.min(0, value));
            }
            return [[key, value]];
        }));
        if (Object.keys(savedParams).length) {
            try {
                params = await coreRequest("set_params", { params: savedParams });
            } catch (error) {
                console.warn("Parâmetros salvos inválidos ignorados:", error);
                params = loadedParams;
            }
        } else {
            params = loadedParams;
        }
        presetNames = presetList;
        if (typeof saved.selectedPreset === "string") {
            const custom = saved.selectedPreset.startsWith("★ ");
            const name = custom ? saved.selectedPreset.slice(2) : saved.selectedPreset;
            if ((custom ? presetNames.custom : presetNames.builtIn).includes(name)) {
                selectedPreset = saved.selectedPreset;
            }
        }
        devices = deviceList;
        coreConnected = true;
        renderPresets();
        renderDevices();
        renderControlValues();
        applySoundpadState(soundpadState);
        if (virtualOutputSetup.supported
            && (!virtualOutputSetup.available || !virtualMicrophoneAvailable)) {
            setAudioStatus(
                virtualOutputSetup.message || (!virtualMicrophoneAvailable
                    ? t("virtual_microphone_setup_failed")
                    : t("virtual_output_setup_failed")),
                false,
                true,
            );
        } else {
            await ensureAudioRunning();
        }
        if (meterIntervalId !== null) window.clearInterval(meterIntervalId);
        meterIntervalId = window.setInterval(() => void pollMeters(), 180);
    } catch (error) {
        coreConnected = false;
        setAudioStatus(`${t("core_unavailable")}: ${String(error)}`, false, true);
    }
}

function applyAutostartState(state) {
    const autostartControl = document.querySelector("#autostart-enabled");
    const autostartLabel = document.querySelector("#autostart-label");
    if (!autostartControl || !autostartLabel) return;

    autostartSupported = state?.supported === true;
    const labelKey = state?.platform === "windows" ? "startup_label_windows" : "startup_label";
    autostartLabel.dataset.i18n = labelKey;
    autostartLabel.textContent = t(labelKey);
    autostartControl.checked = state?.enabled === true;
    autostartControl.disabled = !autostartSupported;
}

async function syncAutostartState() {
    const autostartControl = document.querySelector("#autostart-enabled");
    if (!autostartControl || autostartBusy) return;
    if (!("__TAURI_INTERNALS__" in window)) {
        autostartSupported = false;
        autostartControl.checked = false;
        autostartControl.disabled = true;
        return;
    }

    try {
        const state = await invoke("get_autostart_state");
        if (!autostartBusy) applyAutostartState(state);
    } catch (error) {
        console.error("Não foi possível consultar a inicialização com o sistema:", error);
        autostartSupported = false;
        autostartControl.disabled = true;
    }
}

function setupAutostart() {
    const autostartControl = document.querySelector("#autostart-enabled");
    if (!autostartControl) return;

    autostartControl.addEventListener("change", async () => {
        if (!("__TAURI_INTERNALS__" in window) || autostartBusy) return;
        const nextEnabled = autostartControl.checked;
        autostartBusy = true;
        autostartControl.disabled = true;
        try {
            const state = await invoke("set_autostart_enabled", { enabled: nextEnabled });
            applyAutostartState(state);
        } catch (error) {
            autostartControl.checked = !nextEnabled;
            await showMessage({
                title: t("notice"),
                message: `${t("startup_err")}: ${String(error)}`,
            });
        } finally {
            autostartBusy = false;
            if ("__TAURI_INTERNALS__" in window) {
                autostartControl.disabled = !autostartSupported;
            }
        }
    });

    void syncAutostartState();
}

export function initializeStudio() {
    buildDynamicsControls();
    setupGateThresholdControl();
    renderTabs();
    applyStoredThemeAndLanguage();
    setupEvents();
    setupDialogs();
    setupAutostart();
    setupWindowControls(t);
    setupHotkey();
    updateBypassButton();
    setupUpdater();
    setupCustomScrollbars();

    const redrawVisibleCanvases = () => {
        waveformDirty = true;
        drawEqCurve();
        drawWaveform(lastWaveformSamples);
        drawSoundpadMiniWaves();
        drawSoundpadTrimCanvas();
    };

    let resizeRafId = null;
    const scheduleCanvasRedraw = () => {
        if (resizeRafId !== null) return;
        resizeRafId = window.requestAnimationFrame(() => {
            resizeRafId = null;
            redrawVisibleCanvases();
        });
    };

    window.addEventListener("resize", scheduleCanvasRedraw);
    document.addEventListener("visibilitychange", () => {
        if (!document.hidden) {
            redrawVisibleCanvases();
            if (coreConnected) void pollMeters();
        }
    });

    if ("__TAURI_INTERNALS__" in window) {
        void listen("voxcraft-window-shown", () => {
            redrawVisibleCanvases();
            if (coreConnected) void pollMeters();
        }).catch((error) => console.error("Não foi possível acompanhar a exibição da janela:", error));

        // Reveal the themed shell on the next frame so the WebView commits the saved theme before showing.
        window.requestAnimationFrame(() => {
            void getCurrentWindow().show()
                .catch((error) => console.error("Não foi possível mostrar a janela:", error))
                .then(connectCore);
        });
    } else {
        void connectCore();
    }
}
