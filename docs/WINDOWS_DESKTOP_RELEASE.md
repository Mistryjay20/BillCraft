# BillCraft — Windows Desktop Release Guide (Tauri 2)

> **STATUS: POSTPONED**  
> Windows desktop packaging is postponed and is **not** part of the current Phase 10 browser-based multi-tenant SaaS release. The existing `desktop/` scaffold is retained in the repository for a future phase and has been decoupled from the browser production bundle (`src/`).

## 1. Architecture & Security Guarantees (Future Desktop Phase)
- **Thin Native Client:** `desktop/` wraps the production React + Vite bundle inside **Tauri 2** (Windows WebView2).
- **No Embedded Database or Backend:** PostgreSQL, FastAPI, and Playwright are **never** bundled into the Windows installer.
- **Centralized HTTPS Backend:** All API calls, authentication, GST calculations, PDF generation, and report exports route exclusively to `VITE_API_BASE_URL` over **HTTPS**.
- **Desktop File Downloads:** `src/services/api.js` invokes the Rust Tauri command `save_file_with_dialog` (`desktop/src-tauri/src/lib.rs`) to prompt the user with a native Windows Save dialog when downloading invoice PDFs, quotation PDFs, CSVs, and `.xlsx` workbooks.
- **External Links:** `open_external_url` enforces `https://` URLs exclusively.

---

## 2. Desktop Project Structure
```text
desktop/
├── .env.desktop.example         # HTTPS VITE_API_BASE_URL configuration template
├── package.json                 # Tauri 2 CLI scripts (isolated from web package.json)
└── src-tauri/
    ├── Cargo.toml               # Tauri 2 + dialog, fs, opener plugins
    ├── build.rs                 # tauri_build::build()
    ├── tauri.conf.json          # App metadata, CSP, NSIS & MSI Windows bundler config
    ├── capabilities/default.json
    ├── icons/                   # 32x32.png, 128x128.png, 128x128@2x.png, icon.ico
    └── src/
        ├── main.rs
        └── lib.rs               # save_file_with_dialog + open_external_url
```

---

## 3. Building the Windows Installer (NSIS `.exe` & WiX `.msi`)

> **Environment Note:** Building native Windows installers requires a Windows 10/11 build host (or GitHub Actions `windows-latest` runner) with Rust (`rustup`), Visual Studio C++ Build Tools, WebView2 Runtime, and NSIS/WiX. The Linux development container used in Phase 10 does not contain `rustc`, `cargo`, or Windows MSI/NSIS bundlers, so the actual `.exe`/`.msi` compilation must be executed on Windows/CI.

### Build Steps on Windows 10/11 (PowerShell)
1. **Install prerequisites:**
   - Node.js 20+
   - Rust (`winget install Rustlang.Rustup`, ensure `x86_64-pc-windows-msvc` target)
   - Microsoft Visual Studio C++ Build Tools (Desktop development with C++)
2. **Configure the production HTTPS API endpoint** at repository root `.env.production.local`:
   ```env
   VITE_API_BASE_URL=https://api.yourdomain.com/api/v1
   VITE_DESKTOP_APP=true
   ```
3. **Install dependencies and build installer:**
   ```powershell
   npm ci
   cd desktop
   npm install
   npm run build:win
   ```
4. **Generated Installer Artifacts:**
   - NSIS setup executable: `desktop/src-tauri/target/release/bundle/nsis/BillCraft_1.0.0_x64-setup.exe`
   - MSI enterprise installer: `desktop/src-tauri/target/release/bundle/msi/BillCraft_1.0.0_x64_en-US.msi`

---

## 4. Code Signing Requirements & Limitations
- **Unsigned Builds Trigger SmartScreen:** Without an Authenticode EV/OV code-signing certificate, Windows Defender SmartScreen displays *"Windows protected your PC"* on first launch.
- **Signing Configuration:** Before public Windows distribution:
  1. Obtain an Authenticode Code Signing Certificate (OV/EV certificate or Azure Trusted Signing).
  2. Set `bundle.windows.certificateThumbprint` in `desktop/src-tauri/tauri.conf.json` (or `TAURI_SIGNING_PRIVATE_KEY` / `signtool` step in CI) with `digestAlgorithm: "sha256"` and `timestampUrl: "http://timestamp.digicert.com"`.
- **Auto-Updates:** Tauri 2 `tauri-plugin-updater` can be enabled once a signed HTTPS release manifest endpoint (`latest.json`) and Ed25519 signing keypair (`TAURI_SIGNING_PRIVATE_KEY`) are provisioned in CI.

---

## 5. Desktop Verification Checklist (Run on Windows Test VM)
1. Install `BillCraft_1.0.0_x64-setup.exe` cleanly as standard user / per-machine.
2. Launch `BillCraft` from Start Menu; verify title, icon, and zero embedded database processes.
3. Confirm login against centralized `https://api.yourdomain.com/api/v1` succeeds and persists across restart.
4. Create an invoice, generate PDF, and confirm native Windows Save dialog writes a valid `.pdf` file.
5. Export CSV, Excel (`.xlsx`), and PDF reports and verify downloaded files open cleanly in Excel/Edge.
6. Confirm CORS on the backend includes `http://tauri.localhost` and `https://tauri.localhost`.
