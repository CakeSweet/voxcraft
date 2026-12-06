use std::{
    ffi::OsString,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::Mutex,
    time::Duration,
};
use tauri::Manager;

#[derive(Debug)]
struct StagedRpmUpdate {
    path: PathBuf,
}

impl Drop for StagedRpmUpdate {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

#[derive(Default)]
pub(super) struct PendingRpmUpdate(Mutex<Option<StagedRpmUpdate>>);

impl PendingRpmUpdate {
    #[cfg(target_os = "linux")]
    fn replace(&self, next: StagedRpmUpdate) -> Result<(), String> {
        let mut slot = self
            .0
            .lock()
            .map_err(|_| "estado da atualização RPM indisponível".to_string())?;
        *slot = Some(next);
        Ok(())
    }

    #[cfg(target_os = "linux")]
    fn staged_path(&self) -> Result<PathBuf, String> {
        let slot = self
            .0
            .lock()
            .map_err(|_| "estado da atualização RPM indisponível".to_string())?;
        slot.as_ref()
            .map(|entry| entry.path.clone())
            .ok_or_else(|| "nenhuma atualização .rpm foi baixada".to_string())
    }

    pub(super) fn clear(&self) {
        if let Ok(mut slot) = self.0.lock() {
            *slot = None;
        }
    }
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct RpmUpdateInfo {
    pub(super) version: String,
}

fn public_key() -> Option<&'static str> {
    option_env!("UPDATER_PUBLIC_KEY").filter(|key| !key.trim().is_empty())
}

pub(super) fn configure(builder: tauri::Builder<tauri::Wry>) -> tauri::Builder<tauri::Wry> {
    match public_key() {
        Some(key) => builder.plugin(tauri_plugin_updater::Builder::new().pubkey(key).build()),
        None => builder,
    }
}

#[tauri::command]
pub(super) fn updater_is_configured() -> bool {
    public_key().is_some()
}

#[tauri::command]
pub(super) fn updater_target() -> Option<String> {
    let platform = format!("{}-{}", std::env::consts::OS, std::env::consts::ARCH);

    #[cfg(target_os = "linux")]
    {
        use tauri::utils::{config::BundleType, platform::bundle_type};
        let format = match bundle_type()? {
            BundleType::Deb => "deb",
            BundleType::Rpm => "rpm",
            _ => return None,
        };
        Some(format!("{platform}-{format}"))
    }

    #[cfg(not(target_os = "linux"))]
    {
        Some(platform)
    }
}

fn strip_deleted_suffix(path: &Path) -> PathBuf {
    #[cfg(unix)]
    {
        use std::os::unix::ffi::{OsStrExt, OsStringExt};

        let bytes = path.as_os_str().as_bytes();
        if let Some(stripped) = bytes.strip_suffix(b" (deleted)") {
            return PathBuf::from(OsString::from_vec(stripped.to_vec()));
        }
        path.to_path_buf()
    }

    #[cfg(not(unix))]
    {
        if let Some(stripped) = path
            .to_str()
            .and_then(|value| value.strip_suffix(" (deleted)"))
        {
            return PathBuf::from(stripped);
        }
        path.to_path_buf()
    }
}

fn is_launchable_executable(path: &Path) -> bool {
    #[cfg(target_os = "linux")]
    {
        is_executable_file(path)
    }

    #[cfg(not(target_os = "linux"))]
    {
        path.is_file()
    }
}

fn select_restart_executable<F>(
    appimage: Option<OsString>,
    current_exe: Option<PathBuf>,
    arg0: Option<OsString>,
    fallback_candidates: &[PathBuf],
    is_valid: F,
) -> Option<PathBuf>
where
    F: Fn(&Path) -> bool,
{
    if let Some(appimage_path) = appimage.filter(|value| !value.is_empty()) {
        let candidate = PathBuf::from(appimage_path);
        if is_valid(&candidate) {
            return Some(candidate);
        }
    }

    if let Some(exe) = current_exe {
        let cleaned = strip_deleted_suffix(&exe);
        if is_valid(&cleaned) {
            return Some(cleaned);
        }
        if cleaned != exe && is_valid(&exe) {
            return Some(exe);
        }
    }

    if let Some(arg0_val) = arg0.filter(|value| !value.is_empty()) {
        let candidate = PathBuf::from(&arg0_val);
        if candidate.components().count() > 1 && is_valid(&candidate) {
            return Some(candidate);
        }
    }

    for candidate in fallback_candidates {
        if is_valid(candidate) {
            return Some(candidate.clone());
        }
    }

    None
}

fn resolve_restart_executable() -> Result<PathBuf, String> {
    #[cfg(target_os = "linux")]
    let appimage = std::env::var_os("APPIMAGE");
    #[cfg(not(target_os = "linux"))]
    let appimage: Option<OsString> = None;

    let current_exe = std::env::current_exe().ok();
    let arg0 = std::env::args_os().next();

    let mut fallbacks: Vec<PathBuf> = Vec::new();
    #[cfg(target_os = "linux")]
    {
        if let Some(arg0_name) = arg0
            .as_deref()
            .and_then(|value| Path::new(value).file_name())
            .and_then(std::ffi::OsStr::to_str)
        {
            if let Some(found) = find_executable_in_path(arg0_name) {
                fallbacks.push(found);
            }
        }
        if let Some(found) = find_executable_in_path("voxcraft-app") {
            fallbacks.push(found);
        }
        fallbacks.push(PathBuf::from("/usr/bin/voxcraft-app"));
        fallbacks.push(PathBuf::from("/usr/local/bin/voxcraft-app"));
    }

    select_restart_executable(
        appimage,
        current_exe,
        arg0,
        &fallbacks,
        is_launchable_executable,
    )
    .ok_or_else(|| "não foi possível localizar o executável atualizado do VoxCraft Studio".into())
}

#[tauri::command]
pub(super) async fn restart_app(app: tauri::AppHandle) -> Result<(), String> {
    let executable = resolve_restart_executable()?;
    let launch_args: Vec<OsString> = std::env::args_os().skip(1).collect();
    let app_for_shutdown = app.clone();

    tauri::async_runtime::spawn_blocking(move || -> Result<(), String> {
        // Release single-instance IPC/lock and stop the Python DSP core BEFORE spawning
        // the updated binary, otherwise the new instance exits as AlreadyRunning or
        // collides with the active virtual audio sink.
        crate::shutdown_runtime_resources(&app_for_shutdown);

        let mut command = Command::new(&executable);
        command
            .args(&launch_args)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());

        command.spawn().map_err(|error| {
            format!(
                "não foi possível iniciar a nova versão ({}): {error}",
                executable.display()
            )
        })?;

        let hide_handle = app_for_shutdown.clone();
        let _ = app_for_shutdown.run_on_main_thread(move || {
            if let Some(window) = hide_handle.get_webview_window("main") {
                let _ = window.hide();
            }
        });

        // Allow this async Tauri command to reply cleanly before closing the GTK/WebView
        // event loop, and force-exit after a short grace period if a toolkit hook stalls.
        let exit_handle = app_for_shutdown.clone();
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(150));
            exit_handle.exit(0);
            std::thread::sleep(Duration::from_millis(1500));
            std::process::exit(0);
        });

        Ok(())
    })
    .await
    .map_err(|error| format!("falha ao reiniciar o aplicativo: {error}"))?
}

#[cfg(target_os = "linux")]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RpmPackageManager {
    Dnf5,
    Dnf,
    Zypper,
    Yum,
    Rpm,
}

#[cfg(target_os = "linux")]
impl RpmPackageManager {
    const PRIORITY: [Self; 5] = [Self::Dnf5, Self::Dnf, Self::Zypper, Self::Yum, Self::Rpm];

    fn binary_name(self) -> &'static str {
        match self {
            Self::Dnf5 => "dnf5",
            Self::Dnf => "dnf",
            Self::Zypper => "zypper",
            Self::Yum => "yum",
            Self::Rpm => "rpm",
        }
    }

    fn install_args(self, rpm_path: &std::path::Path) -> Vec<std::ffi::OsString> {
        let mut args: Vec<std::ffi::OsString> = match self {
            Self::Dnf5 | Self::Dnf => vec![
                "install".into(),
                "-y".into(),
                "--setopt=localpkg_gpgcheck=0".into(),
            ],
            Self::Zypper => vec![
                "--non-interactive".into(),
                "install".into(),
                "--allow-unsigned-rpm".into(),
            ],
            Self::Yum => vec!["install".into(), "-y".into(), "--nogpgcheck".into()],
            Self::Rpm => vec!["-U".into(), "--nosignature".into()],
        };
        args.push(rpm_path.as_os_str().to_os_string());
        args
    }
}

#[cfg(target_os = "linux")]
fn is_rpm_target(target: &str) -> bool {
    target.trim().ends_with("-rpm")
}

#[cfg(target_os = "linux")]
fn sanitized_version_slug(version: &str) -> String {
    let slug: String = version
        .chars()
        .map(|ch| {
            if ch.is_ascii_alphanumeric() || ch == '.' || ch == '-' {
                ch
            } else {
                '_'
            }
        })
        .collect();
    if slug.is_empty() {
        "update".to_string()
    } else {
        slug
    }
}

#[cfg(target_os = "linux")]
fn parse_public_key_lines(text: &str) -> Option<minisign_verify::PublicKey> {
    for line in text.lines() {
        let candidate = line.trim();
        if candidate.is_empty() || candidate.starts_with("untrusted comment:") {
            continue;
        }
        if let Ok(key) = minisign_verify::PublicKey::from_base64(candidate) {
            return Some(key);
        }
    }
    None
}

#[cfg(target_os = "linux")]
fn decode_minisign_public_key(raw_key: &str) -> Result<minisign_verify::PublicKey, String> {
    use base64::Engine;

    let trimmed = raw_key.trim();
    if trimmed.is_empty() {
        return Err("chave pública do atualizador vazia".into());
    }
    if let Ok(key) = minisign_verify::PublicKey::from_base64(trimmed) {
        return Ok(key);
    }
    if let Ok(decoded_bytes) = base64::engine::general_purpose::STANDARD.decode(trimmed) {
        if let Ok(decoded_text) = std::str::from_utf8(&decoded_bytes) {
            if let Some(key) = parse_public_key_lines(decoded_text) {
                return Ok(key);
            }
        }
    }
    if let Some(key) = parse_public_key_lines(trimmed) {
        return Ok(key);
    }
    Err("chave pública do atualizador inválida".into())
}

#[cfg(target_os = "linux")]
fn decode_minisign_signature(raw_sig: &str) -> Result<minisign_verify::Signature, String> {
    use base64::Engine;

    let trimmed = raw_sig.trim();
    if trimmed.is_empty() {
        return Err("assinatura do pacote RPM ausente".into());
    }
    if let Ok(decoded_bytes) = base64::engine::general_purpose::STANDARD.decode(trimmed) {
        if let Ok(decoded_text) = std::str::from_utf8(&decoded_bytes) {
            if let Ok(signature) = minisign_verify::Signature::decode(decoded_text) {
                return Ok(signature);
            }
        }
    }
    minisign_verify::Signature::decode(trimmed)
        .map_err(|error| format!("assinatura do pacote RPM inválida: {error}"))
}

#[cfg(target_os = "linux")]
fn verify_rpm_signature(raw_key: &str, raw_sig: &str, bytes: &[u8]) -> Result<(), String> {
    let public_key = decode_minisign_public_key(raw_key)?;
    let signature = decode_minisign_signature(raw_sig)?;
    public_key
        .verify(bytes, &signature, false)
        .map_err(|error| format!("assinatura do pacote RPM não verificada: {error}"))
}

#[cfg(target_os = "linux")]
fn write_verified_rpm_file(version: &str, bytes: &[u8]) -> Result<PathBuf, String> {
    use std::{io::Write, os::unix::fs::PermissionsExt};

    let nonce = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|duration| duration.as_nanos())
        .unwrap_or(0);
    let file_name = format!(
        "voxcraft-studio-{}-{}-{nonce}.rpm",
        sanitized_version_slug(version),
        std::process::id()
    );
    let rpm_path = std::env::temp_dir().join(file_name);
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&rpm_path)
        .map_err(|error| format!("não foi possível gravar o pacote RPM temporário: {error}"))?;
    if let Err(error) = file
        .write_all(bytes)
        .and_then(|()| file.flush())
        .and_then(|()| {
            std::fs::set_permissions(&rpm_path, std::fs::Permissions::from_mode(0o644))
        })
    {
        let _ = std::fs::remove_file(&rpm_path);
        return Err(format!("falha ao salvar o pacote RPM temporário: {error}"));
    }
    Ok(rpm_path)
}

#[cfg(target_os = "linux")]
fn find_executable_in_path(name: &str) -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path_var) {
        let candidate = dir.join(name);
        if is_executable_file(&candidate) {
            return Some(candidate);
        }
    }
    None
}

#[cfg(target_os = "linux")]
fn is_executable_file(path: &std::path::Path) -> bool {
    use std::os::unix::fs::PermissionsExt;

    std::fs::metadata(path)
        .map(|meta| meta.is_file() && (meta.permissions().mode() & 0o111) != 0)
        .unwrap_or(false)
}

#[cfg(target_os = "linux")]
fn detect_rpm_installer(rpm_path: &std::path::Path) -> Option<(PathBuf, Vec<std::ffi::OsString>)> {
    for manager in RpmPackageManager::PRIORITY {
        if let Some(bin) = find_executable_in_path(manager.binary_name()) {
            return Some((bin, manager.install_args(rpm_path)));
        }
    }
    None
}

#[cfg(target_os = "linux")]
fn should_fallback_from_pkexec(exit_code: Option<i32>) -> bool {
    matches!(exit_code, Some(127))
}

#[cfg(target_os = "linux")]
fn command_error_message(prefix: &str, output: &std::process::Output) -> String {
    let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
    let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
    let detail = if !stderr.is_empty() { stderr } else { stdout };
    if detail.is_empty() {
        format!("{prefix} (código {})", output.status.code().unwrap_or(-1))
    } else {
        format!("{prefix}: {detail}")
    }
}

#[cfg(target_os = "linux")]
fn prompt_gui_password() -> Result<String, String> {
    let prompt_text = "Digite sua senha de administrador para instalar a atualização do VoxCraft Studio:";
    if let Some(zenity) = find_executable_in_path("zenity") {
        let output = std::process::Command::new(zenity)
            .args(["--password", "--title=Atualização do VoxCraft Studio"])
            .output()
            .map_err(|error| format!("não foi possível solicitar autorização: {error}"))?;
        if !output.status.success() {
            return Err("instalação cancelada pelo usuário".into());
        }
        return Ok(String::from_utf8_lossy(&output.stdout)
            .trim_end_matches(['\r', '\n'])
            .to_string());
    }
    if let Some(kdialog) = find_executable_in_path("kdialog") {
        let output = std::process::Command::new(kdialog)
            .args([
                "--password",
                prompt_text,
                "--title",
                "Atualização do VoxCraft Studio",
            ])
            .output()
            .map_err(|error| format!("não foi possível solicitar autorização: {error}"))?;
        if !output.status.success() {
            return Err("instalação cancelada pelo usuário".into());
        }
        return Ok(String::from_utf8_lossy(&output.stdout)
            .trim_end_matches(['\r', '\n'])
            .to_string());
    }
    Err("nenhum agente gráfico de autenticação (pkexec, zenity ou kdialog) está disponível".into())
}

#[cfg(target_os = "linux")]
fn run_with_sudo(
    installer_bin: &std::path::Path,
    installer_args: &[std::ffi::OsString],
) -> Result<(), String> {
    use std::{
        io::Write,
        process::{Command, Stdio},
    };

    let sudo = find_executable_in_path("sudo")
        .ok_or_else(|| "nem pkexec nem sudo foram encontrados para instalar o pacote".to_string())?;
    let password = prompt_gui_password()?;
    let mut child = Command::new(sudo)
        .arg("-S")
        .arg("-p")
        .arg("")
        .arg(installer_bin)
        .args(installer_args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("falha ao iniciar sudo: {error}"))?;

    if let Some(mut stdin) = child.stdin.take() {
        let _ = writeln!(stdin, "{password}");
    }
    let output = child
        .wait_with_output()
        .map_err(|error| format!("falha ao aguardar instalação via sudo: {error}"))?;
    if output.status.success() {
        Ok(())
    } else {
        Err(command_error_message(
            "falha ao instalar pacote .rpm",
            &output,
        ))
    }
}

#[cfg(target_os = "linux")]
fn run_rpm_installer(rpm_path: &std::path::Path) -> Result<(), String> {
    let (installer_bin, installer_args) = detect_rpm_installer(rpm_path).ok_or_else(|| {
        "nenhum gerenciador RPM (dnf5, dnf, zypper, yum ou rpm) encontrado".to_string()
    })?;

    if let Some(pkexec) = find_executable_in_path("pkexec") {
        let output = std::process::Command::new(pkexec)
            .arg(&installer_bin)
            .args(&installer_args)
            .output()
            .map_err(|error| format!("falha ao iniciar pkexec: {error}"))?;
        if output.status.success() {
            return Ok(());
        }
        let code = output.status.code();
        if code == Some(126) {
            return Err("instalação cancelada pelo usuário".into());
        }
        if !should_fallback_from_pkexec(code) {
            return Err(command_error_message(
                "falha ao instalar pacote .rpm",
                &output,
            ));
        }
    }

    run_with_sudo(&installer_bin, &installer_args)
}

#[cfg(target_os = "linux")]
#[tauri::command]
pub(super) async fn download_rpm_update(
    app: tauri::AppHandle,
    state: tauri::State<'_, PendingRpmUpdate>,
    target: String,
) -> Result<Option<RpmUpdateInfo>, String> {
    use tauri::Emitter;
    use tauri_plugin_updater::UpdaterExt;

    let key = public_key().ok_or_else(|| "atualizador não configurado neste build".to_string())?;
    let clean_target = target.trim();
    if !is_rpm_target(clean_target) {
        return Err("alvo inválido para atualização .rpm".into());
    }

    let updater = app
        .updater_builder()
        .pubkey(key)
        .target(clean_target)
        .build()
        .map_err(|error| format!("não foi possível inicializar o atualizador: {error}"))?;

    let Some(update) = updater
        .check()
        .await
        .map_err(|error| format!("não foi possível verificar atualizações: {error}"))?
    else {
        state.clear();
        return Ok(None);
    };

    let version = update.version.clone();
    let signature = update.signature.clone();
    let progress_app = app.clone();
    let finish_app = app.clone();
    let mut started = false;
    let mut downloaded: u64 = 0;

    let bytes = update
        .download(
            move |chunk_length, content_length| {
                if !started {
                    started = true;
                    let _ = progress_app.emit_to(
                        "main",
                        "voxcraft-update-progress",
                        serde_json::json!({
                            "event": "Started",
                            "data": { "contentLength": content_length }
                        }),
                    );
                }
                downloaded = downloaded.saturating_add(chunk_length as u64);
                let _ = progress_app.emit_to(
                    "main",
                    "voxcraft-update-progress",
                    serde_json::json!({
                        "event": "Progress",
                        "data": {
                            "chunkLength": chunk_length,
                            "downloaded": downloaded,
                            "contentLength": content_length,
                        }
                    }),
                );
            },
            move || {
                let _ = finish_app.emit_to(
                    "main",
                    "voxcraft-update-progress",
                    serde_json::json!({
                        "event": "Finished",
                        "data": {}
                    }),
                );
            },
        )
        .await
        .map_err(|error| format!("não foi possível baixar a atualização: {error}"))?;

    verify_rpm_signature(key, &signature, &bytes)?;
    let rpm_path = write_verified_rpm_file(&version, &bytes)?;
    state.replace(StagedRpmUpdate { path: rpm_path })?;

    Ok(Some(RpmUpdateInfo { version }))
}

#[cfg(not(target_os = "linux"))]
#[tauri::command]
pub(super) async fn download_rpm_update(
    _target: String,
) -> Result<Option<RpmUpdateInfo>, String> {
    Err("atualizações .rpm estão disponíveis apenas no Linux".into())
}

#[cfg(target_os = "linux")]
#[tauri::command]
pub(super) async fn install_rpm_update(
    state: tauri::State<'_, PendingRpmUpdate>,
) -> Result<(), String> {
    let rpm_path = state.staged_path()?;
    if !rpm_path.is_file() {
        state.clear();
        return Err("o pacote .rpm baixado não foi encontrado; baixe a atualização novamente".into());
    }

    let install_path = rpm_path.clone();
    tauri::async_runtime::spawn_blocking(move || run_rpm_installer(&install_path))
        .await
        .map_err(|error| error.to_string())??;

    state.clear();
    Ok(())
}

#[cfg(not(target_os = "linux"))]
#[tauri::command]
pub(super) async fn install_rpm_update() -> Result<(), String> {
    Err("atualizações .rpm estão disponíveis apenas no Linux".into())
}

#[cfg(all(test, target_os = "linux"))]
mod tests {
    use super::{
        decode_minisign_public_key, decode_minisign_signature, is_rpm_target,
        sanitized_version_slug, should_fallback_from_pkexec, verify_rpm_signature,
        RpmPackageManager,
    };
    use std::path::Path;

    #[test]
    fn builds_fedora_dnf_and_rpm_manager_commands_preserving_rpm_path() {
        let rpm = Path::new("/tmp/voxcraft-studio-2.5.9.rpm");
        assert_eq!(
            RpmPackageManager::Dnf5.install_args(rpm),
            ["install", "-y", "--setopt=localpkg_gpgcheck=0", "/tmp/voxcraft-studio-2.5.9.rpm"]
        );
        assert_eq!(
            RpmPackageManager::Dnf.install_args(rpm),
            ["install", "-y", "--setopt=localpkg_gpgcheck=0", "/tmp/voxcraft-studio-2.5.9.rpm"]
        );
        assert_eq!(
            RpmPackageManager::Zypper.install_args(rpm),
            [
                "--non-interactive",
                "install",
                "--allow-unsigned-rpm",
                "/tmp/voxcraft-studio-2.5.9.rpm"
            ]
        );
        assert_eq!(
            RpmPackageManager::Yum.install_args(rpm),
            ["install", "-y", "--nogpgcheck", "/tmp/voxcraft-studio-2.5.9.rpm"]
        );
        assert_eq!(
            RpmPackageManager::Rpm.install_args(rpm),
            ["-U", "--nosignature", "/tmp/voxcraft-studio-2.5.9.rpm"]
        );
    }

    #[test]
    fn recognizes_rpm_targets_and_sanitizes_version_slugs() {
        assert!(is_rpm_target("linux-x86_64-rpm"));
        assert!(!is_rpm_target("linux-x86_64-deb"));
        assert!(!is_rpm_target("windows-x86_64"));
        assert_eq!(sanitized_version_slug("2.5.9"), "2.5.9");
        assert_eq!(sanitized_version_slug("../../2.5.9"), ".._.._2.5.9");
    }

    #[test]
    fn does_not_fallback_when_user_cancels_polkit_or_dnf_fails() {
        assert!(!should_fallback_from_pkexec(Some(126)));
        assert!(!should_fallback_from_pkexec(Some(1)));
        assert!(should_fallback_from_pkexec(Some(127)));
    }

    #[test]
    fn decodes_base64_and_raw_minisign_keys_and_rejects_tampered_payload() {
        use base64::Engine;

        let raw_pub = "RWQf6LRCGA9i53mlYecO4IzT51TGPpvWucNSCh1CBM0QTaLn73Y7GFO3";
        let full_pub_text = format!("untrusted comment: minisign public key: E338184310C4523B\n{raw_pub}\n");
        let b64_pub = base64::engine::general_purpose::STANDARD.encode(full_pub_text.as_bytes());

        assert!(decode_minisign_public_key(raw_pub).is_ok());
        assert!(decode_minisign_public_key(&b64_pub).is_ok());
        assert!(decode_minisign_public_key("not-a-valid-key").is_err());

        let raw_sig = concat!(
            "untrusted comment: signature from minisign secret key\n",
            "RWQf6LRCGA9i559r3g7V1qNyJDApGip8MfqcadIgT9CuhV3EMhHoN1mGTkUidF/z7SrlQgXdy8ofjb7bNJJylDOocrCo8KLzZwo=\n",
            "trusted comment: timestamp:1633700835\tfile:test\tprehashed\n",
            "wLMDjy9FLAuxZ3q4NlEvkgtyhrr0gtTu6KC4KBJdITbbOeAi1zBIYo0v4iTgt8jJpIidRJnp94ABQkJAgAooBQ=="
        );
        let b64_sig = base64::engine::general_purpose::STANDARD.encode(raw_sig.as_bytes());
        assert!(decode_minisign_signature(raw_sig).is_ok());
        assert!(decode_minisign_signature(&b64_sig).is_ok());
        assert!(verify_rpm_signature(&b64_pub, &b64_sig, b"test").is_ok());
        assert!(verify_rpm_signature(&b64_pub, &b64_sig, b"tampered-rpm-bytes").is_err());
    }
}

#[cfg(test)]
mod restart_tests {
    use super::{select_restart_executable, strip_deleted_suffix};
    use std::ffi::OsString;
    use std::path::{Path, PathBuf};

    #[test]
    fn strips_linux_deleted_suffix_from_replaced_binary_path() {
        assert_eq!(
            strip_deleted_suffix(Path::new("/usr/bin/voxcraft-app (deleted)")),
            PathBuf::from("/usr/bin/voxcraft-app")
        );
        assert_eq!(
            strip_deleted_suffix(Path::new("/usr/bin/voxcraft-app")),
            PathBuf::from("/usr/bin/voxcraft-app")
        );
    }

    #[test]
    fn resolves_replaced_binary_after_package_upgrade() {
        let resolved = select_restart_executable(
            None,
            Some(PathBuf::from("/usr/bin/voxcraft-app (deleted)")),
            Some(OsString::from("voxcraft-app")),
            &[PathBuf::from("/usr/local/bin/voxcraft-app")],
            |path| path == Path::new("/usr/bin/voxcraft-app"),
        );
        assert_eq!(resolved, Some(PathBuf::from("/usr/bin/voxcraft-app")));
    }

    #[test]
    fn prefers_appimage_and_falls_back_to_installed_candidates() {
        let appimage = select_restart_executable(
            Some(OsString::from("/opt/VoxCraft.AppImage")),
            Some(PathBuf::from("/tmp/.mount_vox/usr/bin/voxcraft-app")),
            None,
            &[],
            |path| path == Path::new("/opt/VoxCraft.AppImage"),
        );
        assert_eq!(appimage, Some(PathBuf::from("/opt/VoxCraft.AppImage")));

        let fallback = select_restart_executable(
            None,
            None,
            Some(OsString::from("voxcraft-app")),
            &[
                PathBuf::from("/missing/voxcraft-app"),
                PathBuf::from("/usr/bin/voxcraft-app"),
            ],
            |path| path == Path::new("/usr/bin/voxcraft-app"),
        );
        assert_eq!(fallback, Some(PathBuf::from("/usr/bin/voxcraft-app")));
    }
}
