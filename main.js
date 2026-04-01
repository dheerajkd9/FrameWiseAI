/**
 * FrameWise Desktop — Electron Main Process
 * Launches the bundled Python/Flask AI engine on a random local port,
 * then opens the app UI in a native window.
 * No internet required. No data leaves the machine.
 */

const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron')
const path   = require('path')
const { execFile, spawn } = require('child_process')
const http   = require('http')
const fs     = require('fs')

// ── Config ────────────────────────────────────────────────────────────────────
const DEV_MODE    = process.env.NODE_ENV === 'development'
const PORT        = 47821   // fixed local port for Python Flask server
let   pyProcess   = null
let   mainWindow  = null

// ── Find bundled Python executable ───────────────────────────────────────────
function getPythonExe() {
  const ext      = process.platform === 'win32' ? '.exe' : ''
  const exeName  = `framewise_engine${ext}`

  if (DEV_MODE) {
    // In dev: expect a built executable in ./engine/dist/
    return path.join(__dirname, 'engine', 'dist', exeName)
  }

  // In production: Electron-builder copies it to resources/engine/
  return path.join(process.resourcesPath, 'engine', exeName)
}

// ── Start Python AI engine ────────────────────────────────────────────────────
function startPythonEngine() {
  return new Promise((resolve, reject) => {
    const exePath = getPythonExe()

    if (!fs.existsSync(exePath)) {
      if (DEV_MODE) {
        // Dev fallback: run Python source directly
        console.log('Dev mode: running Python source directly')
        pyProcess = spawn('python', [
          path.join(__dirname, 'engine', 'app.py'),
          '--port', String(PORT)
        ], { stdio: 'pipe' })
      } else {
        return reject(new Error(`AI engine not found at: ${exePath}`))
      }
    } else {
      pyProcess = execFile(exePath, ['--port', String(PORT)], {
        windowsHide: true
      })
    }

    pyProcess.stdout?.on('data', d => console.log('[Python]', d.toString()))
    pyProcess.stderr?.on('data', d => console.error('[Python ERR]', d.toString()))
    pyProcess.on('error', err => console.error('[Python crash]', err))

    // Poll until Flask is ready
    let attempts = 0
    const check = () => {
      http.get(`http://127.0.0.1:${PORT}/api/health`, res => {
        if (res.statusCode === 200) resolve()
        else retry()
      }).on('error', retry)
    }
    const retry = () => {
      attempts++
      if (attempts > 40) reject(new Error('AI engine failed to start after 20s'))
      else setTimeout(check, 500)
    }
    setTimeout(check, 800)
  })
}

// ── Create main window ────────────────────────────────────────────────────────
function createWindow() {
  mainWindow = new BrowserWindow({
    width:  1100,
    height: 760,
    minWidth:  800,
    minHeight: 600,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    backgroundColor: '#0c0905',
    show: false,
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload:         path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    }
  })

  mainWindow.loadURL(`http://127.0.0.1:${PORT}/`)

  mainWindow.once('ready-to-show', () => {
    mainWindow.show()
    if (DEV_MODE) mainWindow.webContents.openDevTools()
  })

  mainWindow.on('closed', () => { mainWindow = null })

  // Open external links in browser, not Electron
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('http')) shell.openExternal(url)
    return { action: 'deny' }
  })
}

// ── Show loading splash while Python starts ───────────────────────────────────
function createSplash() {
  const splash = new BrowserWindow({
    width: 420, height: 280,
    frame: false, alwaysOnTop: true,
    transparent: true, resizable: false,
    backgroundColor: '#00000000',
    webPreferences: { contextIsolation: true }
  })
  splash.loadFile(path.join(__dirname, 'splash.html'))
  return splash
}

// ── App lifecycle ─────────────────────────────────────────────────────────────
app.whenReady().then(async () => {
  const splash = createSplash()

  try {
    await startPythonEngine()
    splash.close()
    createWindow()
  } catch (err) {
    splash.close()
    dialog.showErrorBox(
      'FrameWise — Startup Error',
      `The AI engine failed to start.\n\n${err.message}\n\nPlease reinstall FrameWise.`
    )
    app.quit()
  }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('before-quit', () => {
  if (pyProcess) {
    pyProcess.kill('SIGTERM')
    pyProcess = null
  }
})

// ── IPC: open folder in file explorer ────────────────────────────────────────
ipcMain.handle('open-folder', async (_, folderPath) => {
  if (fs.existsSync(folderPath)) shell.openPath(folderPath)
})

// ── IPC: choose output folder ─────────────────────────────────────────────────
ipcMain.handle('choose-output-folder', async () => {
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openDirectory'],
    title: 'Choose where to save your albums'
  })
  return result.canceled ? null : result.filePaths[0]
})
