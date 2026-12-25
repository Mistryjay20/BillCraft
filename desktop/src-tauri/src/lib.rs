use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

fn sanitize_download_filename(raw: &str) -> String {
    let cleaned: String = raw
        .chars()
        .map(|c| match c {
            '\\' | '/' | ':' | '*' | '?' | '"' | '<' | '>' | '|' => '_',
            _ => c,
        })
        .collect();
    let trimmed = cleaned.trim_matches(|c| c == '.' || c == ' ');
    if trimmed.is_empty() {
        "document.pdf".to_string()
    } else {
        trimmed.chars().take(120).collect()
    }
}

#[tauri::command]
async fn save_file_with_dialog(
    app: tauri::AppHandle,
    file_name: String,
    bytes: Vec<u8>,
) -> Result<Option<String>, String> {
    let safe_name = sanitize_download_filename(&file_name);
    let (tx, rx) = tokio_oneshot_channel();

    app.dialog()
        .file()
        .set_file_name(&safe_name)
        .save_file(move |file_path| {
            let _ = tx.send(file_path.map(|p| p.to_string()));
        });

    let chosen = rx.recv().map_err(|e| format!("Save dialog cancelled: {e}"))?;
    let Some(target_path) = chosen else {
        return Ok(None);
    };

    std::fs::write(&target_path, bytes).map_err(|e| format!("Failed writing file: {e}"))?;
    Ok(Some(target_path))
}

fn tokio_oneshot_channel<T>() -> (std::sync::mpsc::Sender<T>, std::sync::mpsc::Receiver<T>) {
    std::sync::mpsc::channel()
}

#[tauri::command]
fn open_external_url(app: tauri::AppHandle, url: String) -> Result<(), String> {
    if !url.starts_with("https://") {
        return Err("Only HTTPS external links may be opened from BillCraft Desktop.".to_string());
    }
    app.opener()
        .open_url(url, None::<&str>)
        .map_err(|e| format!("Failed to open external URL: {e}"))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            save_file_with_dialog,
            open_external_url
        ])
        .run(tauri::generate_context!())
        .expect("error while running BillCraft desktop application");
}
