#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use std::{
    io::{BufRead, BufReader},
    process::{Child, Command, Stdio},
    sync::Mutex,
};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Manager, WebviewUrl, WebviewWindowBuilder,
};
fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let dir = std::env::current_exe()?.parent().unwrap().to_owned();
            let mut cmd =
                Command::new(dir.join(format!("cineus-api{}", std::env::consts::EXE_SUFFIX)));
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                cmd.creation_flags(0x08000000);
            }
            let flag = std::env::temp_dir().join(format!("cineus-tray-{}", std::process::id()));
            cmd.env("CINEUS_TRAY_FLAG", &flag);
            let mut child = cmd
                .arg("--sidecar")
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()?;
            let mut url = String::new();
            BufReader::new(child.stdout.take().unwrap()).read_line(&mut url)?;
            if !url.starts_with("http://127.0.0.1:") {
                return Err("Backend failed to start".into());
            }
            app.manage(Mutex::new(child));
            let window =
                WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url.trim().parse()?))
                    .title("Cineus Next")
                    .inner_size(1280., 820.)
                    .min_inner_size(900., 600.)
                    .build()?;
            let open = MenuItem::with_id(app, "open", "Cineus Next", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Выход / Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &quit])?;
            let tray = TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .menu(&menu)
                .on_menu_event(|app, event| {
                    if event.id.as_ref() == "quit" {
                        app.exit(0)
                    } else if let Some(w) = app.get_webview_window("main") {
                        let _ = w.show();
                        let _ = w.set_focus();
                    }
                })
                .build(app)?;
            tray.set_visible(false)?;
            let w = window.clone();
            window.on_window_event(move |event| {
                if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                    if flag.is_file() {
                        api.prevent_close();
                        let _ = tray.set_visible(true);
                        let _ = w.hide();
                    }
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Cineus startup")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                let mut child = app.state::<Mutex<Child>>().inner().lock().unwrap();
                drop(child.stdin.take());
                let _ = child.wait();
            }
        });
}
