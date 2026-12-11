use std::collections::HashMap;
#[cfg(any(target_os = "windows", target_os = "linux"))]
use std::{
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread::{self, JoinHandle},
    time::Duration,
};
use tauri::AppHandle;
#[cfg(any(target_os = "windows", target_os = "linux"))]
use tauri::Emitter;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MouseButton {
    Middle,
    X1,
    X2,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum KeyTarget {
    Letter(u8),
    Digit(u8),
    Function(u8),
    Numpad(u8),
    NumpadMultiply,
    NumpadAdd,
    NumpadSubtract,
    NumpadDecimal,
    NumpadDivide,
    NumpadEnter,
    NumpadEqual,
    NumpadComma,
    Space,
    Enter,
    Tab,
    Backspace,
    Escape,
    CapsLock,
    NumLock,
    ScrollLock,
    Pause,
    PrintScreen,
    Insert,
    Delete,
    Home,
    End,
    PageUp,
    PageDown,
    ArrowLeft,
    ArrowUp,
    ArrowRight,
    ArrowDown,
    ContextMenu,
    Backquote,
    Minus,
    Equal,
    BracketLeft,
    BracketRight,
    Backslash,
    Semicolon,
    Quote,
    Comma,
    Period,
    Slash,
    IntlBackslash,
    IntlRo,
    IntlYen,
    AudioVolumeMute,
    AudioVolumeDown,
    AudioVolumeUp,
    MediaTrackNext,
    MediaTrackPrevious,
    MediaStop,
    MediaPlayPause,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TriggerTarget {
    Mouse(MouseButton),
    Key(KeyTarget),
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ModifierMask {
    pub ctrl: bool,
    pub alt: bool,
    pub shift: bool,
    pub super_key: bool,
}

impl ModifierMask {
    #[cfg_attr(not(any(target_os = "windows", target_os = "linux")), allow(dead_code))]
    pub fn any(self) -> bool {
        self.ctrl || self.alt || self.shift || self.super_key
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct NativeShortcut {
    pub modifiers: ModifierMask,
    pub target: TriggerTarget,
}

fn parse_key_token(token: &str) -> Option<KeyTarget> {
    let trimmed = token.trim();
    if trimmed.len() == 1 {
        let byte = trimmed.as_bytes()[0];
        if byte.is_ascii_alphabetic() {
            return Some(KeyTarget::Letter(byte.to_ascii_uppercase()));
        }
        if byte.is_ascii_digit() {
            return Some(KeyTarget::Digit(byte));
        }
    }

    if let Some(letter) = trimmed.strip_prefix("Key") {
        if letter.len() == 1 && letter.as_bytes()[0].is_ascii_alphabetic() {
            return Some(KeyTarget::Letter(letter.as_bytes()[0].to_ascii_uppercase()));
        }
    }

    if let Some(digit) = trimmed.strip_prefix("Digit") {
        if digit.len() == 1 && digit.as_bytes()[0].is_ascii_digit() {
            return Some(KeyTarget::Digit(digit.as_bytes()[0]));
        }
    }

    if let Some(numpad_digit) = trimmed.strip_prefix("Numpad") {
        if numpad_digit.len() == 1 && numpad_digit.as_bytes()[0].is_ascii_digit() {
            return Some(KeyTarget::Numpad(numpad_digit.as_bytes()[0] - b'0'));
        }
    }

    if let Some(fn_num) = trimmed.strip_prefix('F').or_else(|| trimmed.strip_prefix('f')) {
        if let Ok(number) = fn_num.parse::<u8>() {
            if (1..=24).contains(&number) {
                return Some(KeyTarget::Function(number));
            }
        }
    }

    match trimmed {
        "Space" | "space" => Some(KeyTarget::Space),
        "Enter" | "Return" => Some(KeyTarget::Enter),
        "Tab" => Some(KeyTarget::Tab),
        "Backspace" | "BackSpace" => Some(KeyTarget::Backspace),
        "Escape" | "Esc" => Some(KeyTarget::Escape),
        "CapsLock" | "Caps_Lock" => Some(KeyTarget::CapsLock),
        "NumLock" | "Num_Lock" => Some(KeyTarget::NumLock),
        "ScrollLock" | "Scroll_Lock" => Some(KeyTarget::ScrollLock),
        "Pause" => Some(KeyTarget::Pause),
        "PrintScreen" => Some(KeyTarget::PrintScreen),
        "Insert" => Some(KeyTarget::Insert),
        "Delete" => Some(KeyTarget::Delete),
        "Home" => Some(KeyTarget::Home),
        "End" => Some(KeyTarget::End),
        "PageUp" | "Page_Up" => Some(KeyTarget::PageUp),
        "PageDown" | "Page_Down" => Some(KeyTarget::PageDown),
        "ArrowLeft" | "Left" => Some(KeyTarget::ArrowLeft),
        "ArrowUp" | "Up" => Some(KeyTarget::ArrowUp),
        "ArrowRight" | "Right" => Some(KeyTarget::ArrowRight),
        "ArrowDown" | "Down" => Some(KeyTarget::ArrowDown),
        "ContextMenu" => Some(KeyTarget::ContextMenu),
        "NumpadMultiply" => Some(KeyTarget::NumpadMultiply),
        "NumpadAdd" => Some(KeyTarget::NumpadAdd),
        "NumpadSubtract" => Some(KeyTarget::NumpadSubtract),
        "NumpadDecimal" => Some(KeyTarget::NumpadDecimal),
        "NumpadDivide" => Some(KeyTarget::NumpadDivide),
        "NumpadEnter" => Some(KeyTarget::NumpadEnter),
        "NumpadEqual" => Some(KeyTarget::NumpadEqual),
        "NumpadComma" => Some(KeyTarget::NumpadComma),
        "Backquote" | "grave" => Some(KeyTarget::Backquote),
        "Minus" | "minus" => Some(KeyTarget::Minus),
        "Equal" | "equal" => Some(KeyTarget::Equal),
        "BracketLeft" | "bracketleft" | "Bracketleft" => Some(KeyTarget::BracketLeft),
        "BracketRight" | "bracketright" | "Bracketright" => Some(KeyTarget::BracketRight),
        "Backslash" | "backslash" => Some(KeyTarget::Backslash),
        "Semicolon" | "semicolon" => Some(KeyTarget::Semicolon),
        "Quote" | "apostrophe" => Some(KeyTarget::Quote),
        "Comma" | "comma" => Some(KeyTarget::Comma),
        "Period" | "period" => Some(KeyTarget::Period),
        "Slash" | "slash" => Some(KeyTarget::Slash),
        "IntlBackslash" => Some(KeyTarget::IntlBackslash),
        "IntlRo" => Some(KeyTarget::IntlRo),
        "IntlYen" => Some(KeyTarget::IntlYen),
        "AudioVolumeMute" | "VolumeMute" => Some(KeyTarget::AudioVolumeMute),
        "AudioVolumeDown" | "VolumeDown" => Some(KeyTarget::AudioVolumeDown),
        "AudioVolumeUp" | "VolumeUp" => Some(KeyTarget::AudioVolumeUp),
        "MediaTrackNext" => Some(KeyTarget::MediaTrackNext),
        "MediaTrackPrevious" => Some(KeyTarget::MediaTrackPrevious),
        "MediaStop" => Some(KeyTarget::MediaStop),
        "MediaPlayPause" => Some(KeyTarget::MediaPlayPause),
        _ => None,
    }
}

pub fn parse_shortcut(shortcut: &str) -> Option<NativeShortcut> {
    let trimmed = shortcut.trim();
    if trimmed.is_empty() {
        return None;
    }
    let tokens: Vec<_> = trimmed
        .split('+')
        .map(str::trim)
        .filter(|token| !token.is_empty())
        .collect();
    let (key_token, modifier_tokens) = tokens.split_last()?;

    let mut modifiers = ModifierMask::default();
    for token in modifier_tokens {
        match token.to_ascii_uppercase().as_str() {
            "CTRL" | "CONTROL" => modifiers.ctrl = true,
            "ALT" | "OPTION" => modifiers.alt = true,
            "SHIFT" => modifiers.shift = true,
            "SUPER" | "META" | "CMD" | "COMMAND" => modifiers.super_key = true,
            _ => return None,
        }
    }

    let target = match key_token.to_ascii_lowercase().as_str() {
        "mouse3" | "mousemiddle" | "middleclick" | "mbutton" => {
            TriggerTarget::Mouse(MouseButton::Middle)
        }
        "mouse4" | "mouseback" | "xbutton1" | "browserback" => {
            TriggerTarget::Mouse(MouseButton::X1)
        }
        "mouse5" | "mouseforward" | "xbutton2" | "browserforward" => {
            TriggerTarget::Mouse(MouseButton::X2)
        }
        _ => TriggerTarget::Key(parse_key_token(key_token)?),
    };

    Some(NativeShortcut { modifiers, target })
}

#[allow(dead_code)]
pub fn is_mouse_shortcut(shortcut: &str) -> bool {
    matches!(
        parse_shortcut(shortcut),
        Some(NativeShortcut {
            target: TriggerTarget::Mouse(_),
            ..
        })
    )
}

#[cfg(any(target_os = "windows", target_os = "linux"))]
#[derive(Clone)]
struct BypassBinding {
    spec: NativeShortcut,
    was_down: bool,
    ignore_until_release: bool,
}

#[cfg(any(target_os = "windows", target_os = "linux"))]
#[derive(Clone)]
struct SoundpadBinding {
    id: String,
    spec: NativeShortcut,
    was_down: bool,
    ignore_until_release: bool,
}

#[cfg(any(target_os = "windows", target_os = "linux"))]
#[derive(Default)]
struct SharedState {
    generation: u64,
    bypass: Option<BypassBinding>,
    soundpad: Vec<SoundpadBinding>,
}

#[cfg(any(target_os = "windows", target_os = "linux"))]
struct WorkerHandle {
    stop: Arc<AtomicBool>,
    join: JoinHandle<()>,
}

#[derive(Default)]
pub struct NativeHotkeyManager {
    #[cfg(any(target_os = "windows", target_os = "linux"))]
    shared: Arc<Mutex<SharedState>>,
    #[cfg(any(target_os = "windows", target_os = "linux"))]
    worker: Mutex<Option<WorkerHandle>>,
}

impl NativeHotkeyManager {
    pub fn set_bypass(&self, app: &AppHandle, shortcut: Option<&str>) -> Result<(), String> {
        let parsed = match shortcut {
            Some(text) => Some(
                parse_shortcut(text)
                    .ok_or_else(|| format!("atalho não suportado: {text}"))?,
            ),
            None => None,
        };

        #[cfg(not(any(target_os = "windows", target_os = "linux")))]
        {
            let _ = app;
            if parsed.is_some() {
                return Err("atalhos nativos não suportados nesta plataforma".into());
            }
            Ok(())
        }

        #[cfg(target_os = "windows")]
        {
            let needs_worker = {
                let mut state = self
                    .shared
                    .lock()
                    .map_err(|_| "estado dos atalhos indisponível".to_string())?;
                state.generation = state.generation.wrapping_add(1);
                state.bypass = parsed.map(|spec| BypassBinding {
                    spec,
                    was_down: false,
                    ignore_until_release: windows_impl::is_target_down(spec.target),
                });
                state.bypass.is_some() || !state.soundpad.is_empty()
            };
            self.sync_worker(app, needs_worker);
            Ok(())
        }

        #[cfg(target_os = "linux")]
        {
            let binding = match parsed {
                Some(spec) => {
                    if matches!(spec.target, TriggerTarget::Mouse(_)) {
                        return Err(
                            "botões laterais do mouse funcionam apenas com a janela focada nesta plataforma"
                                .into(),
                        );
                    }
                    let down = linux_impl::validate_shortcut_and_state(spec)?;
                    Some(BypassBinding {
                        spec,
                        was_down: false,
                        ignore_until_release: down,
                    })
                }
                None => None,
            };

            let needs_worker = {
                let mut state = self
                    .shared
                    .lock()
                    .map_err(|_| "estado dos atalhos indisponível".to_string())?;
                state.generation = state.generation.wrapping_add(1);
                state.bypass = binding;
                state.bypass.is_some() || !state.soundpad.is_empty()
            };
            self.sync_worker(app, needs_worker);
            Ok(())
        }
    }

    pub fn set_soundpad(
        &self,
        app: &AppHandle,
        entries: &[(String, String)],
    ) -> HashMap<String, String> {
        let mut errors = HashMap::new();

        #[cfg(not(any(target_os = "windows", target_os = "linux")))]
        {
            let _ = app;
            for (sound_id, _shortcut) in entries {
                errors.insert(
                    sound_id.clone(),
                    "atalhos nativos não suportados nesta plataforma".to_string(),
                );
            }
            errors
        }

        #[cfg(target_os = "windows")]
        {
            let mut bindings = Vec::new();
            for (sound_id, shortcut) in entries {
                if let Some(spec) = parse_shortcut(shortcut) {
                    bindings.push(SoundpadBinding {
                        id: sound_id.clone(),
                        spec,
                        was_down: false,
                        ignore_until_release: windows_impl::is_target_down(spec.target),
                    });
                } else {
                    errors.insert(sound_id.clone(), "atalho inválido".to_string());
                }
            }

            let needs_worker = if let Ok(mut state) = self.shared.lock() {
                state.generation = state.generation.wrapping_add(1);
                state.soundpad = bindings;
                state.bypass.is_some() || !state.soundpad.is_empty()
            } else {
                false
            };
            self.sync_worker(app, needs_worker);
            errors
        }

        #[cfg(target_os = "linux")]
        {
            let mut bindings = Vec::new();
            let mut keyboard_specs: Vec<(String, NativeShortcut)> = Vec::new();

            for (sound_id, shortcut) in entries {
                let Some(spec) = parse_shortcut(shortcut) else {
                    errors.insert(sound_id.clone(), "atalho inválido".to_string());
                    continue;
                };
                if matches!(spec.target, TriggerTarget::Mouse(_)) {
                    errors.insert(
                        sound_id.clone(),
                        "botões do mouse funcionam apenas com a janela focada nesta plataforma"
                            .to_string(),
                    );
                    continue;
                }
                keyboard_specs.push((sound_id.clone(), spec));
            }

            if !keyboard_specs.is_empty() {
                match linux_impl::validate_batch(&keyboard_specs) {
                    Ok(results) => {
                        for ((sound_id, spec), outcome) in
                            keyboard_specs.into_iter().zip(results.into_iter())
                        {
                            match outcome {
                                Ok(down) => bindings.push(SoundpadBinding {
                                    id: sound_id,
                                    spec,
                                    was_down: false,
                                    ignore_until_release: down,
                                }),
                                Err(err) => {
                                    errors.insert(sound_id, err);
                                }
                            }
                        }
                    }
                    Err(err) => {
                        for (sound_id, _) in keyboard_specs {
                            errors.insert(sound_id, err.clone());
                        }
                    }
                }
            }

            let needs_worker = if let Ok(mut state) = self.shared.lock() {
                state.generation = state.generation.wrapping_add(1);
                state.soundpad = bindings;
                state.bypass.is_some() || !state.soundpad.is_empty()
            } else {
                false
            };
            self.sync_worker(app, needs_worker);
            errors
        }
    }

    pub fn shutdown(&self) {
        #[cfg(any(target_os = "windows", target_os = "linux"))]
        {
            if let Ok(mut worker) = self.worker.lock() {
                if let Some(handle) = worker.take() {
                    handle.stop.store(true, Ordering::Release);
                    let _ = handle.join.join();
                }
            }
            if let Ok(mut state) = self.shared.lock() {
                state.generation = state.generation.wrapping_add(1);
                state.bypass = None;
                state.soundpad.clear();
            }
        }
    }

    #[cfg(any(target_os = "windows", target_os = "linux"))]
    fn sync_worker(&self, app: &AppHandle, needs_worker: bool) {
        let Ok(mut worker) = self.worker.lock() else {
            return;
        };
        if !needs_worker {
            if let Some(handle) = worker.take() {
                handle.stop.store(true, Ordering::Release);
                let _ = handle.join.join();
            }
            return;
        }
        if worker.is_some() {
            return;
        }
        let stop = Arc::new(AtomicBool::new(false));
        let stop_flag = Arc::clone(&stop);
        let shared = Arc::clone(&self.shared);
        let app_handle = app.clone();
        if let Ok(join) = thread::Builder::new()
            .name("voxcraft-native-hotkey".into())
            .spawn(move || {
                #[cfg(target_os = "windows")]
                windows_impl::poll_loop(app_handle, shared, stop_flag);
                #[cfg(target_os = "linux")]
                linux_impl::poll_loop(app_handle, shared, stop_flag);
            })
        {
            *worker = Some(WorkerHandle { stop, join });
        }
    }
}

impl Drop for NativeHotkeyManager {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(target_os = "windows")]
mod windows_impl {
    use super::{KeyTarget, ModifierMask, MouseButton, NativeShortcut, SharedState, TriggerTarget};
    use serde_json::json;
    use std::{
        sync::{
            atomic::{AtomicBool, Ordering},
            Arc, Mutex,
        },
        thread,
        time::Duration,
    };
    use tauri::{AppHandle, Emitter};

    const VK_BACK: i32 = 0x08;
    const VK_TAB: i32 = 0x09;
    const VK_RETURN: i32 = 0x0D;
    const VK_SHIFT: i32 = 0x10;
    const VK_CONTROL: i32 = 0x11;
    const VK_MENU: i32 = 0x12;
    const VK_PAUSE: i32 = 0x13;
    const VK_CAPITAL: i32 = 0x14;
    const VK_ESCAPE: i32 = 0x1B;
    const VK_SPACE: i32 = 0x20;
    const VK_PRIOR: i32 = 0x21;
    const VK_NEXT: i32 = 0x22;
    const VK_END: i32 = 0x23;
    const VK_HOME: i32 = 0x24;
    const VK_LEFT: i32 = 0x25;
    const VK_UP: i32 = 0x26;
    const VK_RIGHT: i32 = 0x27;
    const VK_DOWN: i32 = 0x28;
    const VK_SNAPSHOT: i32 = 0x2C;
    const VK_INSERT: i32 = 0x2D;
    const VK_DELETE: i32 = 0x2E;
    const VK_LWIN: i32 = 0x5B;
    const VK_RWIN: i32 = 0x5C;
    const VK_APPS: i32 = 0x5D;
    const VK_MULTIPLY: i32 = 0x6A;
    const VK_ADD: i32 = 0x6B;
    const VK_SEPARATOR: i32 = 0x6C;
    const VK_SUBTRACT: i32 = 0x6D;
    const VK_DECIMAL: i32 = 0x6E;
    const VK_DIVIDE: i32 = 0x6F;
    const VK_NUMLOCK: i32 = 0x90;
    const VK_SCROLL: i32 = 0x91;
    const VK_OEM_NEC_EQUAL: i32 = 0x92;
    const VK_VOLUME_MUTE: i32 = 0xAD;
    const VK_VOLUME_DOWN: i32 = 0xAE;
    const VK_VOLUME_UP: i32 = 0xAF;
    const VK_MEDIA_NEXT_TRACK: i32 = 0xB0;
    const VK_MEDIA_PREV_TRACK: i32 = 0xB1;
    const VK_MEDIA_STOP: i32 = 0xB2;
    const VK_MEDIA_PLAY_PAUSE: i32 = 0xB3;
    const VK_OEM_1: i32 = 0xBA;
    const VK_OEM_PLUS: i32 = 0xBB;
    const VK_OEM_COMMA: i32 = 0xBC;
    const VK_OEM_MINUS: i32 = 0xBD;
    const VK_OEM_PERIOD: i32 = 0xBE;
    const VK_OEM_2: i32 = 0xBF;
    const VK_OEM_3: i32 = 0xC0;
    const VK_ABNT_C1: i32 = 0xC1;
    const VK_ABNT_C2: i32 = 0xC2;
    const VK_OEM_4: i32 = 0xDB;
    const VK_OEM_5: i32 = 0xDC;
    const VK_OEM_6: i32 = 0xDD;
    const VK_OEM_7: i32 = 0xDE;
    const VK_OEM_102: i32 = 0xE2;
    const VK_MBUTTON: i32 = 0x04;
    const VK_XBUTTON1: i32 = 0x05;
    const VK_XBUTTON2: i32 = 0x06;

    #[link(name = "user32")]
    extern "system" {
        fn GetAsyncKeyState(v_key: i32) -> i16;
    }

    fn is_vkey_down(vkey: i32) -> bool {
        unsafe { ((GetAsyncKeyState(vkey) as u16) & 0x8000) != 0 }
    }

    fn key_is_down(key: KeyTarget) -> bool {
        match key {
            KeyTarget::Letter(b) => is_vkey_down(i32::from(b)),
            KeyTarget::Digit(b) => is_vkey_down(i32::from(b)),
            KeyTarget::Function(n) => is_vkey_down(0x70 + i32::from(n - 1)),
            KeyTarget::Numpad(n) => is_vkey_down(0x60 + i32::from(n)),
            KeyTarget::NumpadMultiply => is_vkey_down(VK_MULTIPLY),
            KeyTarget::NumpadAdd => is_vkey_down(VK_ADD),
            KeyTarget::NumpadSubtract => is_vkey_down(VK_SUBTRACT),
            KeyTarget::NumpadDecimal => is_vkey_down(VK_DECIMAL),
            KeyTarget::NumpadDivide => is_vkey_down(VK_DIVIDE),
            KeyTarget::NumpadEnter | KeyTarget::Enter => is_vkey_down(VK_RETURN),
            KeyTarget::NumpadEqual => is_vkey_down(VK_OEM_NEC_EQUAL),
            KeyTarget::NumpadComma => is_vkey_down(VK_ABNT_C2) || is_vkey_down(VK_SEPARATOR),
            KeyTarget::Space => is_vkey_down(VK_SPACE),
            KeyTarget::Tab => is_vkey_down(VK_TAB),
            KeyTarget::Backspace => is_vkey_down(VK_BACK),
            KeyTarget::Escape => is_vkey_down(VK_ESCAPE),
            KeyTarget::CapsLock => is_vkey_down(VK_CAPITAL),
            KeyTarget::NumLock => is_vkey_down(VK_NUMLOCK),
            KeyTarget::ScrollLock => is_vkey_down(VK_SCROLL),
            KeyTarget::Pause => is_vkey_down(VK_PAUSE),
            KeyTarget::PrintScreen => is_vkey_down(VK_SNAPSHOT),
            KeyTarget::Insert => is_vkey_down(VK_INSERT),
            KeyTarget::Delete => is_vkey_down(VK_DELETE),
            KeyTarget::Home => is_vkey_down(VK_HOME),
            KeyTarget::End => is_vkey_down(VK_END),
            KeyTarget::PageUp => is_vkey_down(VK_PRIOR),
            KeyTarget::PageDown => is_vkey_down(VK_NEXT),
            KeyTarget::ArrowLeft => is_vkey_down(VK_LEFT),
            KeyTarget::ArrowUp => is_vkey_down(VK_UP),
            KeyTarget::ArrowRight => is_vkey_down(VK_RIGHT),
            KeyTarget::ArrowDown => is_vkey_down(VK_DOWN),
            KeyTarget::ContextMenu => is_vkey_down(VK_APPS),
            KeyTarget::Backquote => is_vkey_down(VK_OEM_3),
            KeyTarget::Minus => is_vkey_down(VK_OEM_MINUS),
            KeyTarget::Equal => is_vkey_down(VK_OEM_PLUS),
            KeyTarget::BracketLeft => is_vkey_down(VK_OEM_4),
            KeyTarget::BracketRight => is_vkey_down(VK_OEM_6),
            KeyTarget::Backslash | KeyTarget::IntlYen => is_vkey_down(VK_OEM_5),
            KeyTarget::Semicolon => is_vkey_down(VK_OEM_1),
            KeyTarget::Quote => is_vkey_down(VK_OEM_7),
            KeyTarget::Comma => is_vkey_down(VK_OEM_COMMA),
            KeyTarget::Period => is_vkey_down(VK_OEM_PERIOD),
            KeyTarget::Slash => is_vkey_down(VK_OEM_2),
            KeyTarget::IntlBackslash => is_vkey_down(VK_OEM_102),
            KeyTarget::IntlRo => is_vkey_down(VK_ABNT_C1),
            KeyTarget::AudioVolumeMute => is_vkey_down(VK_VOLUME_MUTE),
            KeyTarget::AudioVolumeDown => is_vkey_down(VK_VOLUME_DOWN),
            KeyTarget::AudioVolumeUp => is_vkey_down(VK_VOLUME_UP),
            KeyTarget::MediaTrackNext => is_vkey_down(VK_MEDIA_NEXT_TRACK),
            KeyTarget::MediaTrackPrevious => is_vkey_down(VK_MEDIA_PREV_TRACK),
            KeyTarget::MediaStop => is_vkey_down(VK_MEDIA_STOP),
            KeyTarget::MediaPlayPause => is_vkey_down(VK_MEDIA_PLAY_PAUSE),
        }
    }

    pub fn is_target_down(target: TriggerTarget) -> bool {
        match target {
            TriggerTarget::Mouse(MouseButton::Middle) => is_vkey_down(VK_MBUTTON),
            TriggerTarget::Mouse(MouseButton::X1) => is_vkey_down(VK_XBUTTON1),
            TriggerTarget::Mouse(MouseButton::X2) => is_vkey_down(VK_XBUTTON2),
            TriggerTarget::Key(key) => key_is_down(key),
        }
    }

    fn current_modifiers() -> ModifierMask {
        ModifierMask {
            ctrl: is_vkey_down(VK_CONTROL),
            alt: is_vkey_down(VK_MENU),
            shift: is_vkey_down(VK_SHIFT),
            super_key: is_vkey_down(VK_LWIN) || is_vkey_down(VK_RWIN),
        }
    }

    fn is_chord_down(spec: NativeShortcut, target_down: bool, mods: ModifierMask) -> bool {
        if !target_down {
            return false;
        }
        if !spec.modifiers.any() {
            return true;
        }
        mods == spec.modifiers
    }

    pub fn poll_loop(
        app: AppHandle,
        shared: Arc<Mutex<SharedState>>,
        stop: Arc<AtomicBool>,
    ) {
        while !stop.load(Ordering::Acquire) {
            let mods = current_modifiers();
            let mut bypass_event: Option<&'static str> = None;
            let mut soundpad_events: Vec<String> = Vec::new();

            if let Ok(mut state) = shared.lock() {
                if let Some(binding) = state.bypass.as_mut() {
                    let target_down = is_target_down(binding.spec.target);
                    if binding.ignore_until_release {
                        if !target_down {
                            binding.ignore_until_release = false;
                            binding.was_down = false;
                        }
                    } else {
                        let down = is_chord_down(binding.spec, target_down, mods);
                        if down && !binding.was_down {
                            binding.was_down = true;
                            bypass_event = Some("Pressed");
                        } else if !down && binding.was_down {
                            binding.was_down = false;
                            bypass_event = Some("Released");
                        }
                    }
                }

                for binding in &mut state.soundpad {
                    let target_down = is_target_down(binding.spec.target);
                    if binding.ignore_until_release {
                        if !target_down {
                            binding.ignore_until_release = false;
                            binding.was_down = false;
                        }
                        continue;
                    }
                    let down = is_chord_down(binding.spec, target_down, mods);
                    if down && !binding.was_down {
                        binding.was_down = true;
                        soundpad_events.push(binding.id.clone());
                    } else if !down && binding.was_down {
                        binding.was_down = false;
                    }
                }
            }

            if let Some(state_label) = bypass_event {
                let _ = app.emit_to("main", "voxcraft-global-hotkey", state_label);
            }
            for sound_id in soundpad_events {
                let _ = app.emit_to("main", "voxcraft-soundpad-hotkey", json!({ "id": sound_id }));
            }

            thread::sleep(Duration::from_millis(8));
        }
    }
}

#[cfg(target_os = "linux")]
mod linux_impl {
    use super::{KeyTarget, ModifierMask, NativeShortcut, SharedState, TriggerTarget};
    use serde_json::json;
    use std::{
        ffi::{c_char, c_int, c_uchar, c_ulong},
        sync::{
            atomic::{AtomicBool, Ordering},
            Arc, Mutex,
        },
        thread,
        time::Duration,
    };
    use tauri::{AppHandle, Emitter};

    #[repr(C)]
    struct XDisplay {
        _private: [u8; 0],
    }

    #[link(name = "X11")]
    extern "C" {
        fn XOpenDisplay(display_name: *const c_char) -> *mut XDisplay;
        fn XCloseDisplay(display: *mut XDisplay) -> c_int;
        fn XKeysymToKeycode(display: *mut XDisplay, keysym: c_ulong) -> c_uchar;
        fn XQueryKeymap(display: *mut XDisplay, keys_return: *mut c_char) -> c_int;
    }

    struct XDisplayGuard(*mut XDisplay);

    impl XDisplayGuard {
        fn open() -> Option<Self> {
            let ptr = unsafe { XOpenDisplay(std::ptr::null()) };
            if ptr.is_null() {
                None
            } else {
                Some(Self(ptr))
            }
        }

        fn query_keymap(&self) -> [u8; 32] {
            let mut keys = [0u8; 32];
            unsafe {
                XQueryKeymap(self.0, keys.as_mut_ptr().cast::<c_char>());
            }
            keys
        }

        fn resolve_first_keycode(&self, keysyms: &[c_ulong]) -> u8 {
            for &keysym in keysyms {
                let code = unsafe { XKeysymToKeycode(self.0, keysym) };
                if code != 0 {
                    return code;
                }
            }
            0
        }
    }

    impl Drop for XDisplayGuard {
        fn drop(&mut self) {
            if !self.0.is_null() {
                unsafe {
                    XCloseDisplay(self.0);
                }
            }
        }
    }

    fn key_keysyms(key: KeyTarget) -> Vec<c_ulong> {
        match key {
            KeyTarget::Letter(b) => vec![c_ulong::from(b.to_ascii_lowercase())],
            KeyTarget::Digit(b) => vec![c_ulong::from(b)],
            KeyTarget::Function(n) => vec![0xFFBE + c_ulong::from(n - 1)],
            KeyTarget::Numpad(n) => vec![0xFFB0 + c_ulong::from(n)],
            KeyTarget::NumpadMultiply => vec![0xFFAA],
            KeyTarget::NumpadAdd => vec![0xFFAB],
            KeyTarget::NumpadComma => vec![0xFFAC],
            KeyTarget::NumpadSubtract => vec![0xFFAD],
            KeyTarget::NumpadDecimal => vec![0xFFAE],
            KeyTarget::NumpadDivide => vec![0xFFAF],
            KeyTarget::NumpadEnter => vec![0xFF8D],
            KeyTarget::NumpadEqual => vec![0xFFBD],
            KeyTarget::Space => vec![0x0020],
            KeyTarget::Enter => vec![0xFF0D],
            KeyTarget::Tab => vec![0xFF09],
            KeyTarget::Backspace => vec![0xFF08],
            KeyTarget::Escape => vec![0xFF1B],
            KeyTarget::CapsLock => vec![0xFFE5],
            KeyTarget::NumLock => vec![0xFF7F],
            KeyTarget::ScrollLock => vec![0xFF14],
            KeyTarget::Pause => vec![0xFF13],
            KeyTarget::PrintScreen => vec![0xFF61],
            KeyTarget::Insert => vec![0xFF63],
            KeyTarget::Delete => vec![0xFFFF],
            KeyTarget::Home => vec![0xFF50],
            KeyTarget::End => vec![0xFF57],
            KeyTarget::PageUp => vec![0xFF55],
            KeyTarget::PageDown => vec![0xFF56],
            KeyTarget::ArrowLeft => vec![0xFF51],
            KeyTarget::ArrowUp => vec![0xFF52],
            KeyTarget::ArrowRight => vec![0xFF53],
            KeyTarget::ArrowDown => vec![0xFF54],
            KeyTarget::ContextMenu => vec![0xFF67],
            KeyTarget::Backquote => vec![0x0060, 0x0027],
            KeyTarget::Minus => vec![0x002D],
            KeyTarget::Equal => vec![0x003D],
            KeyTarget::BracketLeft => vec![0x005B, 0xFE51],
            KeyTarget::BracketRight => vec![0x005D],
            KeyTarget::Backslash => vec![0x005C],
            KeyTarget::Semicolon => vec![0x003B, 0x00E7],
            KeyTarget::Quote => vec![0x0027, 0xFE53],
            KeyTarget::Comma => vec![0x002C],
            KeyTarget::Period => vec![0x002E],
            KeyTarget::Slash => vec![0x002F],
            KeyTarget::IntlBackslash => vec![0x003C, 0x005C],
            KeyTarget::IntlRo => vec![0x002F, 0x003F],
            KeyTarget::IntlYen => vec![0x00A5, 0x005C],
            KeyTarget::AudioVolumeMute => vec![0x1008_FF12],
            KeyTarget::AudioVolumeDown => vec![0x1008_FF11],
            KeyTarget::AudioVolumeUp => vec![0x1008_FF13],
            KeyTarget::MediaTrackNext => vec![0x1008_FF17],
            KeyTarget::MediaTrackPrevious => vec![0x1008_FF16],
            KeyTarget::MediaStop => vec![0x1008_FF15],
            KeyTarget::MediaPlayPause => vec![0x1008_FF14],
        }
    }

    fn resolve_target_keycode(display: &XDisplayGuard, target: TriggerTarget) -> Result<u8, String> {
        let TriggerTarget::Key(key) = target else {
            return Err("botões do mouse não são suportados neste monitor".into());
        };
        let keysyms = key_keysyms(key);
        let keycode = display.resolve_first_keycode(&keysyms);
        if keycode == 0 {
            Err("tecla não mapeada no servidor X11".into())
        } else {
            Ok(keycode)
        }
    }

    fn is_keycode_down(keys: &[u8; 32], keycode: u8) -> bool {
        keycode != 0 && (keys[(keycode >> 3) as usize] & (1u8 << (keycode & 7))) != 0
    }

    pub fn validate_shortcut_and_state(spec: NativeShortcut) -> Result<bool, String> {
        let display = XDisplayGuard::open()
            .ok_or_else(|| "servidor X11 indisponível para atalhos globais".to_string())?;
        let keycode = resolve_target_keycode(&display, spec.target)?;
        let keys = display.query_keymap();
        Ok(is_keycode_down(&keys, keycode))
    }

    pub fn validate_batch(
        specs: &[(String, NativeShortcut)],
    ) -> Result<Vec<Result<bool, String>>, String> {
        let display = XDisplayGuard::open()
            .ok_or_else(|| "servidor X11 indisponível para atalhos globais".to_string())?;
        let keys = display.query_keymap();
        Ok(specs
            .iter()
            .map(|(_, spec)| {
                resolve_target_keycode(&display, spec.target)
                    .map(|keycode| is_keycode_down(&keys, keycode))
            })
            .collect())
    }

    #[derive(Default)]
    struct ResolvedModifiers {
        ctrl: [u8; 2],
        alt: [u8; 3],
        shift: [u8; 2],
        super_key: [u8; 2],
    }

    impl ResolvedModifiers {
        fn from_display(display: &XDisplayGuard) -> Self {
            Self {
                ctrl: [
                    display.resolve_first_keycode(&[0xFFE3]),
                    display.resolve_first_keycode(&[0xFFE4]),
                ],
                alt: [
                    display.resolve_first_keycode(&[0xFFE9]),
                    display.resolve_first_keycode(&[0xFFEA]),
                    display.resolve_first_keycode(&[0xFE03]),
                ],
                shift: [
                    display.resolve_first_keycode(&[0xFFE1]),
                    display.resolve_first_keycode(&[0xFFE2]),
                ],
                super_key: [
                    display.resolve_first_keycode(&[0xFFEB]),
                    display.resolve_first_keycode(&[0xFFEC]),
                ],
            }
        }

        fn read(&self, keys: &[u8; 32]) -> ModifierMask {
            ModifierMask {
                ctrl: self.ctrl.iter().any(|&code| is_keycode_down(keys, code)),
                alt: self.alt.iter().any(|&code| is_keycode_down(keys, code)),
                shift: self.shift.iter().any(|&code| is_keycode_down(keys, code)),
                super_key: self.super_key.iter().any(|&code| is_keycode_down(keys, code)),
            }
        }
    }

    fn is_chord_down(spec: NativeShortcut, target_down: bool, mods: ModifierMask) -> bool {
        if !target_down {
            return false;
        }
        if !spec.modifiers.any() {
            return true;
        }
        mods == spec.modifiers
    }

    pub fn poll_loop(
        app: AppHandle,
        shared: Arc<Mutex<SharedState>>,
        stop: Arc<AtomicBool>,
    ) {
        let Some(display) = XDisplayGuard::open() else {
            return;
        };

        let mut resolved_mods = ResolvedModifiers::from_display(&display);
        let mut cached_generation = u64::MAX;
        let mut cached_bypass_keycode: u8 = 0;
        let mut cached_soundpad_keycodes: Vec<u8> = Vec::new();

        while !stop.load(Ordering::Acquire) {
            let sync_snapshot = shared.lock().ok().and_then(|state| {
                if state.generation == cached_generation {
                    None
                } else {
                    Some((
                        state.generation,
                        state.bypass.as_ref().map(|b| b.spec),
                        state.soundpad.iter().map(|s| s.spec).collect::<Vec<_>>(),
                    ))
                }
            });

            if let Some((next_generation, bypass_spec, soundpad_specs)) = sync_snapshot {
                resolved_mods = ResolvedModifiers::from_display(&display);
                cached_bypass_keycode = bypass_spec
                    .and_then(|spec| resolve_target_keycode(&display, spec.target).ok())
                    .unwrap_or(0);
                cached_soundpad_keycodes = soundpad_specs
                    .into_iter()
                    .map(|spec| resolve_target_keycode(&display, spec.target).unwrap_or(0))
                    .collect();
                cached_generation = next_generation;
            }

            let keys = display.query_keymap();
            let mods = resolved_mods.read(&keys);
            let mut bypass_event: Option<&'static str> = None;
            let mut soundpad_events: Vec<String> = Vec::new();

            if let Ok(mut state) = shared.lock() {
                if state.generation == cached_generation {
                    if let Some(binding) = state.bypass.as_mut() {
                        let target_down = is_keycode_down(&keys, cached_bypass_keycode);
                        if binding.ignore_until_release {
                            if !target_down {
                                binding.ignore_until_release = false;
                                binding.was_down = false;
                            }
                        } else {
                            let down = is_chord_down(binding.spec, target_down, mods);
                            if down && !binding.was_down {
                                binding.was_down = true;
                                bypass_event = Some("Pressed");
                            } else if !down && binding.was_down {
                                binding.was_down = false;
                                bypass_event = Some("Released");
                            }
                        }
                    }

                    for (binding, &keycode) in state
                        .soundpad
                        .iter_mut()
                        .zip(cached_soundpad_keycodes.iter())
                    {
                        let target_down = is_keycode_down(&keys, keycode);
                        if binding.ignore_until_release {
                            if !target_down {
                                binding.ignore_until_release = false;
                                binding.was_down = false;
                            }
                            continue;
                        }
                        let down = is_chord_down(binding.spec, target_down, mods);
                        if down && !binding.was_down {
                            binding.was_down = true;
                            soundpad_events.push(binding.id.clone());
                        } else if !down && binding.was_down {
                            binding.was_down = false;
                        }
                    }
                }
            }

            if let Some(state_label) = bypass_event {
                let _ = app.emit_to("main", "voxcraft-global-hotkey", state_label);
            }
            for sound_id in soundpad_events {
                let _ = app.emit_to("main", "voxcraft-soundpad-hotkey", json!({ "id": sound_id }));
            }

            thread::sleep(Duration::from_millis(8));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{
        is_mouse_shortcut, parse_shortcut, KeyTarget, ModifierMask, MouseButton, NativeShortcut,
        TriggerTarget,
    };

    #[test]
    fn parses_mouse_buttons_and_modifiers() {
        assert_eq!(
            parse_shortcut("Mouse4"),
            Some(NativeShortcut {
                modifiers: ModifierMask::default(),
                target: TriggerTarget::Mouse(MouseButton::X1),
            })
        );
        assert_eq!(
            parse_shortcut("CTRL+SHIFT+Mouse5"),
            Some(NativeShortcut {
                modifiers: ModifierMask {
                    ctrl: true,
                    shift: true,
                    ..Default::default()
                },
                target: TriggerTarget::Mouse(MouseButton::X2),
            })
        );
        assert_eq!(
            parse_shortcut("mousemiddle"),
            Some(NativeShortcut {
                modifiers: ModifierMask::default(),
                target: TriggerTarget::Mouse(MouseButton::Middle),
            })
        );
    }

    #[test]
    fn parses_keyboard_shortcuts_and_modifiers() {
        assert_eq!(
            parse_shortcut("F9"),
            Some(NativeShortcut {
                modifiers: ModifierMask::default(),
                target: TriggerTarget::Key(KeyTarget::Function(9)),
            })
        );
        assert_eq!(
            parse_shortcut("KeyT"),
            Some(NativeShortcut {
                modifiers: ModifierMask::default(),
                target: TriggerTarget::Key(KeyTarget::Letter(b'T')),
            })
        );
        assert_eq!(
            parse_shortcut("CTRL+SHIFT+KeyV"),
            Some(NativeShortcut {
                modifiers: ModifierMask {
                    ctrl: true,
                    shift: true,
                    ..Default::default()
                },
                target: TriggerTarget::Key(KeyTarget::Letter(b'V')),
            })
        );
        assert_eq!(
            parse_shortcut("ALT+Space"),
            Some(NativeShortcut {
                modifiers: ModifierMask {
                    alt: true,
                    ..Default::default()
                },
                target: TriggerTarget::Key(KeyTarget::Space),
            })
        );
        assert_eq!(
            parse_shortcut("Digit5"),
            Some(NativeShortcut {
                modifiers: ModifierMask::default(),
                target: TriggerTarget::Key(KeyTarget::Digit(b'5')),
            })
        );
        assert_eq!(
            parse_shortcut("Numpad1"),
            Some(NativeShortcut {
                modifiers: ModifierMask::default(),
                target: TriggerTarget::Key(KeyTarget::Numpad(1)),
            })
        );
    }

    #[test]
    fn rejects_invalid_shortcuts() {
        assert!(!is_mouse_shortcut("F9"));
        assert!(!is_mouse_shortcut("CTRL+KeyA"));
        assert_eq!(parse_shortcut(""), None);
        assert_eq!(parse_shortcut("UNKNOWN+Mouse4"), None);
        assert_eq!(parse_shortcut("UNKNOWN+KeyA"), None);
        assert_eq!(parse_shortcut("CTRL+"), None);
    }
}
