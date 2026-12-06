use std::collections::HashMap;
#[cfg(target_os = "windows")]
use std::{
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread::{self, JoinHandle},
    time::Duration,
};
use tauri::AppHandle;
#[cfg(target_os = "windows")]
use tauri::Emitter;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MouseButton {
    Middle,
    X1,
    X2,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ModifierMask {
    pub ctrl: bool,
    pub alt: bool,
    pub shift: bool,
    pub super_key: bool,
}

#[cfg(target_os = "windows")]
impl ModifierMask {
    pub fn any(self) -> bool {
        self.ctrl || self.alt || self.shift || self.super_key
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MouseShortcut {
    pub modifiers: ModifierMask,
    pub button: MouseButton,
}

pub fn parse_mouse_shortcut(shortcut: &str) -> Option<MouseShortcut> {
    let trimmed = shortcut.trim();
    if trimmed.is_empty() {
        return None;
    }
    let tokens: Vec<_> = trimmed
        .split('+')
        .map(str::trim)
        .filter(|token| !token.is_empty())
        .collect();
    let (button_token, modifier_tokens) = tokens.split_last()?;

    let button = match button_token.to_ascii_lowercase().as_str() {
        "mouse3" | "mousemiddle" | "middleclick" | "mbutton" => MouseButton::Middle,
        "mouse4" | "mouseback" | "xbutton1" | "browserback" => MouseButton::X1,
        "mouse5" | "mouseforward" | "xbutton2" | "browserforward" => MouseButton::X2,
        _ => return None,
    };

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

    Some(MouseShortcut { modifiers, button })
}

pub fn is_mouse_shortcut(shortcut: &str) -> bool {
    parse_mouse_shortcut(shortcut).is_some()
}

#[cfg(target_os = "windows")]
#[derive(Clone)]
struct BypassBinding {
    spec: MouseShortcut,
    was_down: bool,
    ignore_until_release: bool,
}

#[cfg(target_os = "windows")]
#[derive(Clone)]
struct SoundpadBinding {
    id: String,
    spec: MouseShortcut,
    was_down: bool,
    ignore_until_release: bool,
}

#[cfg(target_os = "windows")]
#[derive(Default)]
struct SharedState {
    bypass: Option<BypassBinding>,
    soundpad: Vec<SoundpadBinding>,
}

#[derive(Default)]
pub struct MouseHotkeyManager {
    #[cfg(target_os = "windows")]
    shared: Arc<Mutex<SharedState>>,
    #[cfg(target_os = "windows")]
    worker: Mutex<Option<WorkerHandle>>,
}

#[cfg(target_os = "windows")]
struct WorkerHandle {
    stop: Arc<AtomicBool>,
    join: JoinHandle<()>,
}

impl MouseHotkeyManager {
    pub fn set_bypass(&self, app: &AppHandle, shortcut: Option<&str>) -> Result<(), String> {
        let parsed = match shortcut {
            Some(text) => Some(
                parse_mouse_shortcut(text)
                    .ok_or_else(|| format!("atalho de mouse inválido: {text}"))?,
            ),
            None => None,
        };

        #[cfg(not(target_os = "windows"))]
        {
            let _ = app;
            if parsed.is_some() {
                return Err(
                    "botões laterais do mouse funcionam apenas com a janela focada nesta plataforma"
                        .into(),
                );
            }
            Ok(())
        }

        #[cfg(target_os = "windows")]
        {
            let needs_worker = {
                let mut state = self
                    .shared
                    .lock()
                    .map_err(|_| "estado dos atalhos de mouse indisponível".to_string())?;
                state.bypass = parsed.map(|spec| {
                    let down = windows_impl::is_button_down(spec.button);
                    BypassBinding {
                        spec,
                        was_down: false,
                        ignore_until_release: down,
                    }
                });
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

        #[cfg(not(target_os = "windows"))]
        {
            let _ = app;
            for (sound_id, _shortcut) in entries {
                errors.insert(
                    sound_id.clone(),
                    "botões do mouse funcionam apenas com a janela focada nesta plataforma"
                        .to_string(),
                );
            }
            errors
        }

        #[cfg(target_os = "windows")]
        {
            let mut bindings = Vec::new();
            for (sound_id, shortcut) in entries {
                if let Some(spec) = parse_mouse_shortcut(shortcut) {
                    let down = windows_impl::is_button_down(spec.button);
                    bindings.push(SoundpadBinding {
                        id: sound_id.clone(),
                        spec,
                        was_down: false,
                        ignore_until_release: down,
                    });
                } else {
                    errors.insert(sound_id.clone(), "atalho de mouse inválido".to_string());
                }
            }

            let needs_worker = if let Ok(mut state) = self.shared.lock() {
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
        #[cfg(target_os = "windows")]
        {
            if let Ok(mut worker) = self.worker.lock() {
                if let Some(handle) = worker.take() {
                    handle.stop.store(true, Ordering::Release);
                    let _ = handle.join.join();
                }
            }
            if let Ok(mut state) = self.shared.lock() {
                state.bypass = None;
                state.soundpad.clear();
            }
        }
    }

    #[cfg(target_os = "windows")]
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
            .name("voxcraft-mouse-hotkey".into())
            .spawn(move || windows_impl::poll_loop(app_handle, shared, stop_flag))
        {
            *worker = Some(WorkerHandle { stop, join });
        }
    }
}

impl Drop for MouseHotkeyManager {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(target_os = "windows")]
mod windows_impl {
    use super::{ModifierMask, MouseButton, MouseShortcut, SharedState};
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

    const VK_SHIFT: i32 = 0x10;
    const VK_CONTROL: i32 = 0x11;
    const VK_MENU: i32 = 0x12;
    const VK_LWIN: i32 = 0x5B;
    const VK_RWIN: i32 = 0x5C;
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

    pub fn is_button_down(button: MouseButton) -> bool {
        match button {
            MouseButton::Middle => is_vkey_down(VK_MBUTTON),
            MouseButton::X1 => is_vkey_down(VK_XBUTTON1),
            MouseButton::X2 => is_vkey_down(VK_XBUTTON2),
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

    fn is_chord_down(spec: MouseShortcut, mods: ModifierMask) -> bool {
        if !is_button_down(spec.button) {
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
                    let btn_down = is_button_down(binding.spec.button);
                    if binding.ignore_until_release {
                        if !btn_down {
                            binding.ignore_until_release = false;
                            binding.was_down = false;
                        }
                    } else {
                        let down = is_chord_down(binding.spec, mods);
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
                    let btn_down = is_button_down(binding.spec.button);
                    if binding.ignore_until_release {
                        if !btn_down {
                            binding.ignore_until_release = false;
                            binding.was_down = false;
                        }
                        continue;
                    }
                    let down = is_chord_down(binding.spec, mods);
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

#[cfg(test)]
mod tests {
    use super::{is_mouse_shortcut, parse_mouse_shortcut, ModifierMask, MouseButton, MouseShortcut};

    #[test]
    fn parses_mouse_buttons_and_modifiers() {
        assert_eq!(
            parse_mouse_shortcut("Mouse4"),
            Some(MouseShortcut {
                modifiers: ModifierMask::default(),
                button: MouseButton::X1,
            })
        );
        assert_eq!(
            parse_mouse_shortcut("CTRL+SHIFT+Mouse5"),
            Some(MouseShortcut {
                modifiers: ModifierMask {
                    ctrl: true,
                    shift: true,
                    ..Default::default()
                },
                button: MouseButton::X2,
            })
        );
        assert_eq!(
            parse_mouse_shortcut("mousemiddle"),
            Some(MouseShortcut {
                modifiers: ModifierMask::default(),
                button: MouseButton::Middle,
            })
        );
    }

    #[test]
    fn ignores_keyboard_and_invalid_shortcuts() {
        assert!(!is_mouse_shortcut("F9"));
        assert!(!is_mouse_shortcut("CTRL+KeyA"));
        assert!(!is_mouse_shortcut(""));
        assert!(!is_mouse_shortcut("UNKNOWN+Mouse4"));
    }
}
