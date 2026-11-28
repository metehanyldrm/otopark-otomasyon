import AppKit
import Foundation
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var serverProcess: Process?
    private var serverPort: UInt16 = 0
    private var baseURL: URL?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        setupMainMenu()
        setupWindow()

        do {
            serverPort = try findFreePort()
            try startBackendServer(port: serverPort)
            waitForServerAndLoad(port: serverPort)
        } catch {
            showFatalError("Uygulama başlatılamadı: \(error.localizedDescription)")
        }

        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let proc = serverProcess, proc.isRunning {
            proc.terminate()
            proc.waitUntilExit()
        }
    }

    private func setupWindow() {
        let screenFrame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1280, height: 820)
        let width = min(1220, screenFrame.width * 0.88)
        let height = min(820, screenFrame.height * 0.88)
        let rect = NSRect(x: 0, y: 0, width: width, height: height)

        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.center()
        window.title = "Otopark Otomasyon Sistemi"
        window.minSize = NSSize(width: 820, height: 600)

        let config = WKWebViewConfiguration()
        let contentController = WKUserContentController()
        let printHookScript = WKUserScript(
            source: """
            window.print = function() {
              if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.nativePrint) {
                window.webkit.messageHandlers.nativePrint.postMessage("print");
              }
            };
            """,
            injectionTime: .atDocumentStart,
            forMainFrameOnly: false
        )
        contentController.addUserScript(printHookScript)
        contentController.add(self, name: "nativePrint")
        config.userContentController = contentController

        webView = WKWebView(frame: rect, configuration: config)
        webView.uiDelegate = self
        webView.navigationDelegate = self
        webView.autoresizingMask = [.width, .height]

        let loadingHTML = """
        <!doctype html><html lang="tr"><head><meta charset="utf-8">
        <style>
          body { font-family: -apple-system, sans-serif; display: grid; place-items: center; height: 100vh; margin: 0; background: #f4f6f9; color: #111827; }
          .box { text-align: center; }
          .badge { width: 56px; height: 56px; border-radius: 14px; background: #1d4ed8; color: #fff; font-size: 28px; font-weight: 800; display: inline-grid; place-items: center; margin-bottom: 12px; }
        </style></head>
        <body><div class="box"><div class="badge">P</div><div>Otopark Otomasyon Sistemi başlatılıyor...</div></div></body></html>
        """
        webView.loadHTMLString(loadingHTML, baseURL: nil)

        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
    }

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        // Uygulama Menüsü
        let appMenuItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Otopark Otomasyon Hakkında", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Gizle", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Çıkış", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu
        mainMenu.addItem(appMenuItem)

        // Dosya / İşlemler Menüsü
        let fileMenuItem = NSMenuItem()
        let fileMenu = NSMenu(title: "İşlemler")
        fileMenu.addItem(withTitle: "Ana Ekran (Giriş / Fiş)", action: #selector(goHome), keyEquivalent: "1")
        fileMenu.addItem(withTitle: "Admin Paneli", action: #selector(goAdmin), keyEquivalent: "2")
        fileMenu.addItem(.separator())
        fileMenu.addItem(withTitle: "Sayfayı Yenile", action: #selector(reloadPage), keyEquivalent: "r")
        fileMenu.addItem(withTitle: "Yazdır...", action: #selector(printCurrentPage), keyEquivalent: "p")
        fileMenu.addItem(.separator())
        fileMenu.addItem(withTitle: "Varsayılan Tarayıcıda Aç", action: #selector(openInBrowser), keyEquivalent: "b")
        fileMenuItem.submenu = fileMenu
        mainMenu.addItem(fileMenuItem)

        // Düzen Menüsü (Kopyala/Yapıştır desteği için)
        let editMenuItem = NSMenuItem()
        let editMenu = NSMenu(title: "Düzen")
        editMenu.addItem(withTitle: "Geri Al", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Yinele", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "Kes", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Kopyala", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Yapıştır", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Tümünü Seç", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu
        mainMenu.addItem(editMenuItem)

        NSApp.mainMenu = mainMenu
    }

    @objc private func goHome() {
        guard let url = baseURL else { return }
        webView.load(URLRequest(url: url))
    }

    @objc private func goAdmin() {
        guard let url = baseURL?.appendingPathComponent("admin") else { return }
        webView.load(URLRequest(url: url))
    }

    @objc private func reloadPage() {
        webView.reload()
    }

    @objc private func openInBrowser() {
        if let current = webView.url, current.scheme == "http" {
            NSWorkspace.shared.open(current)
        } else if let url = baseURL {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func printCurrentPage() {
        runNativePrint()
    }

    private func runNativePrint() {
        let printInfo = (NSPrintInfo.shared.copy() as? NSPrintInfo) ?? NSPrintInfo()
        printInfo.topMargin = 16
        printInfo.bottomMargin = 16
        printInfo.leftMargin = 16
        printInfo.rightMargin = 16
        printInfo.isHorizontallyCentered = true
        printInfo.isVerticallyCentered = false

        let op = webView.printOperation(with: printInfo)
        op.showsPrintPanel = true
        op.showsProgressPanel = true
        op.runModal(for: window, delegate: nil, didRun: nil, contextInfo: nil)
    }

    // MARK: - WKScriptMessageHandler
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.name == "nativePrint" {
            DispatchQueue.main.async { [weak self] in
                self?.runNativePrint()
            }
        }
    }

    // MARK: - WKUIDelegate (alert / confirm desteği)
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "Otopark Otomasyon"
        alert.informativeText = message
        alert.addButton(withTitle: "Tamam")
        alert.beginSheetModal(for: window) { _ in
            completionHandler()
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = "Onay"
        alert.informativeText = message
        alert.addButton(withTitle: "Evet")
        alert.addButton(withTitle: "İptal")
        alert.beginSheetModal(for: window) { response in
            completionHandler(response == .alertFirstButtonReturn)
        }
    }

    // MARK: - Backend Başlatma
    private func findFreePort() throws -> UInt16 {
        let sock = socket(AF_INET, SOCK_STREAM, 0)
        guard sock >= 0 else {
            throw NSError(domain: "OtoparkApp", code: 1, userInfo: [NSLocalizedDescriptionKey: "Port oluşturulamadı."])
        }
        defer { close(sock) }

        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        addr.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))

        let bindResult = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(sock, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        guard bindResult == 0 else {
            throw NSError(domain: "OtoparkApp", code: 2, userInfo: [NSLocalizedDescriptionKey: "Boş port bulunamadı."])
        }

        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let nameResult = withUnsafeMutablePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                getsockname(sock, $0, &len)
            }
        }
        guard nameResult == 0 else {
            throw NSError(domain: "OtoparkApp", code: 3, userInfo: [NSLocalizedDescriptionKey: "Port okunamadı."])
        }
        return UInt16(bigEndian: addr.sin_port)
    }

    private func startBackendServer(port: UInt16) throws {
        guard let resourcePath = Bundle.main.resourcePath else {
            throw NSError(domain: "OtoparkApp", code: 4, userInfo: [NSLocalizedDescriptionKey: "Uygulama kaynakları bulunamadı."])
        }
        let scriptPath = URL(fileURLWithPath: resourcePath).appendingPathComponent("app.py").path
        guard FileManager.default.fileExists(atPath: scriptPath) else {
            throw NSError(domain: "OtoparkApp", code: 5, userInfo: [NSLocalizedDescriptionKey: "Sunucu dosyası (app.py) bulunamadı."])
        }

        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        let dataDir = appSupport.appendingPathComponent("OtoparkOtomasyon", isDirectory: true)
        try FileManager.default.createDirectory(at: dataDir, withIntermediateDirectories: true)
        let dbPath = dataDir.appendingPathComponent("otopark.db").path

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = [scriptPath]
        proc.currentDirectoryURL = URL(fileURLWithPath: resourcePath)

        var env = ProcessInfo.processInfo.environment
        env["HOST"] = "127.0.0.1"
        env["PORT"] = String(port)
        env["OTOPARK_DB_PATH"] = dbPath
        env["OTOPARK_QUIET"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        proc.environment = env

        proc.standardError = FileHandle.nullDevice
        proc.standardOutput = FileHandle.nullDevice

        try proc.run()
        serverProcess = proc
    }

    private func waitForServerAndLoad(port: UInt16) {
        let rootURL = URL(string: "http://127.0.0.1:\(port)/")!
        let healthURL = URL(string: "http://127.0.0.1:\(port)/api/health")!
        baseURL = rootURL

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var ready = false
            for _ in 0..<80 {
                if let proc = self?.serverProcess, !proc.isRunning {
                    break
                }
                let sem = DispatchSemaphore(value: 0)
                var req = URLRequest(url: healthURL)
                req.timeoutInterval = 0.4
                URLSession.shared.dataTask(with: req) { _, response, _ in
                    if let http = response as? HTTPURLResponse, http.statusCode == 200 {
                        ready = true
                    }
                    sem.signal()
                }.resume()
                sem.wait()
                if ready { break }
                Thread.sleep(forTimeInterval: 0.1)
            }

            DispatchQueue.main.async {
                guard let self = self else { return }
                if ready {
                    self.webView.load(URLRequest(url: rootURL))
                } else {
                    self.showFatalError("Yerel sunucu zamanında yanıt vermedi.")
                }
            }
        }
    }

    private func showFatalError(_ message: String) {
        let alert = NSAlert()
        alert.alertStyle = .critical
        alert.messageText = "Başlatma Hatası"
        alert.informativeText = message
        alert.addButton(withTitle: "Kapat")
        alert.runModal()
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
