// fnspeak.app launcher.
//
// This small process is the app macOS sees, so Microphone, Input Monitoring and Accessibility are granted to
// "fnspeak" instead of Terminal. It runs the Python dictation code as a child process, which inherits those
// permissions, and does nothing else, so it stays responsive even when the Python side jams.
//
// - Opening fnspeak while it is already running (Spotlight, Finder, Raycast) restarts the Python side.
// - Quit from the menu bar quits both.
// - If the Python side crashes, it is restarted, up to 3 times in 2 minutes.
//
// Built by scripts/build-app.sh, which writes the repo path into Info.plist under FNSpeakRepo.

import AVFoundation
import AppKit
import ApplicationServices
import CoreGraphics

let restartExitCode: Int32 = 75  // the Python side exits with this to ask for a restart (menu > Restart)
let strayPattern = "(^|/)python[0-9.]* (-u )?-m dictation\\.app$"

final class Launcher: NSObject, NSApplicationDelegate {
    private let repo: URL
    private let logFD: Int32
    private var child: Process?
    private var restartRequested = false
    private var quitting = false
    private var crashes: [Date] = []
    private var permissionTimer: Timer?

    init(repo: URL) {
        self.repo = repo
        let logs = repo.appendingPathComponent("logs")
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        logFD = open(logs.appendingPathComponent("dictation.log").path, O_WRONLY | O_APPEND | O_CREAT, 0o644)
        super.init()
    }

    // MARK: lifecycle

    func applicationDidFinishLaunching(_ notification: Notification) {
        log("fnspeak.app started")
        killStrays()
        requestPermissions()
        startWhenAllowed()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        log("fnspeak opened again: restarting")
        crashes.removeAll()
        restart()
        return false
    }

    func applicationWillTerminate(_ notification: Notification) {
        quitting = true
        stopChild()
        log("fnspeak.app stopped")
    }

    // MARK: permissions

    private func requestPermissions() {
        if !CGPreflightListenEventAccess() {
            CGRequestListenEventAccess()
        }
        let prompt = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
        if !AXIsProcessTrustedWithOptions([prompt: true] as CFDictionary) {
            log("No Accessibility permission yet: text goes to history but is not pasted until it is granted")
        }
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
        }
    }

    /// The Fn key cannot be watched without Input Monitoring, so wait for it instead of crash-looping.
    private func startWhenAllowed() {
        if CGPreflightListenEventAccess() {
            startChild()
            return
        }
        log("Waiting for Input Monitoring permission (System Settings > Privacy & Security > Input Monitoring)")
        permissionTimer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] timer in
            guard CGPreflightListenEventAccess() else { return }
            timer.invalidate()
            self?.log("Input Monitoring granted")
            self?.startChild()
        }
    }

    // MARK: child process

    private func startChild() {
        let python = repo.appendingPathComponent(".venv/bin/python")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            fail("No Python environment at \(python.path). Run scripts/build-app.sh again.")
            return
        }
        let process = Process()
        process.executableURL = python
        process.arguments = ["-u", "-m", "dictation.app"]
        process.currentDirectoryURL = repo
        var env = ProcessInfo.processInfo.environment
        env["FNSPEAK_APP"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        let home = NSHomeDirectory()
        env["PATH"] = "\(home)/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        process.environment = env
        if logFD >= 0 {
            let handle = FileHandle(fileDescriptor: logFD, closeOnDealloc: false)
            process.standardOutput = handle
            process.standardError = handle
        }
        process.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async { self?.childExited(proc) }
        }
        do {
            try process.run()
            child = process
            log("Dictation started (pid \(process.processIdentifier))")
        } catch {
            fail("Could not start dictation: \(error.localizedDescription)")
        }
    }

    private func childExited(_ proc: Process) {
        guard proc === child else { return }  // an old child we already replaced
        child = nil
        if quitting { return }
        let status = proc.terminationStatus
        let crashed = proc.terminationReason == .uncaughtSignal || (status != 0 && status != restartExitCode)

        if restartRequested || status == restartExitCode {
            restartRequested = false
            startChild()
        } else if crashed {
            crashes = crashes.filter { $0.timeIntervalSinceNow > -120 } + [Date()]
            if crashes.count > 3 {
                fail("Dictation keeps crashing (exit \(status)). See logs/dictation.log, then open fnspeak again.")
                return
            }
            log("Dictation exited unexpectedly (exit \(status)): restarting in 2s")
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
                if self?.child == nil && self?.quitting == false { self?.startChild() }
            }
        } else {
            NSApp.terminate(nil)  // Quit from the menu bar
        }
    }

    private func restart() {
        guard let process = child, process.isRunning else {
            killStrays()
            if permissionTimer?.isValid != true { startChild() }
            return
        }
        restartRequested = true
        stop(process)
    }

    private func stopChild() {
        if let process = child, process.isRunning { stop(process, wait: true) }
    }

    /// SIGTERM, then SIGKILL if it is still alive after 3s (a jammed process may ignore SIGTERM).
    private func stop(_ process: Process, wait: Bool = false) {
        let pid = process.processIdentifier
        kill(pid, SIGTERM)
        let deadline = Date().addingTimeInterval(3)
        if wait {
            while process.isRunning && Date() < deadline { usleep(50_000) }
            if process.isRunning { kill(pid, SIGKILL) }
        } else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
                if process.isRunning { kill(pid, SIGKILL) }
            }
        }
    }

    /// A copy started from Terminal would compete for the Fn key.
    private func killStrays() {
        let pkill = Process()
        pkill.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
        pkill.arguments = ["-f", strayPattern]
        try? pkill.run()
        pkill.waitUntilExit()
        if pkill.terminationStatus == 0 {
            log("Stopped a copy of dictation that was already running")
            usleep(500_000)
        }
    }

    // MARK: output

    private func log(_ message: String) {
        guard logFD >= 0, let data = "[fnspeak.app] \(message)\n".data(using: .utf8) else { return }
        data.withUnsafeBytes { _ = write(logFD, $0.baseAddress, $0.count) }
    }

    private func fail(_ message: String) {
        log(message)
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "fnspeak"
        alert.informativeText = message
        alert.addButton(withTitle: "Open log")
        alert.addButton(withTitle: "Quit")
        if alert.runModal() == .alertFirstButtonReturn {
            NSWorkspace.shared.open(repo.appendingPathComponent("logs/dictation.log"))
        }
        NSApp.terminate(nil)
    }
}

guard let repoPath = Bundle.main.object(forInfoDictionaryKey: "FNSpeakRepo") as? String else {
    fatalError("Info.plist has no FNSpeakRepo. Build the app with scripts/build-app.sh.")
}
let app = NSApplication.shared
let launcher = Launcher(repo: URL(fileURLWithPath: repoPath))
app.delegate = launcher
app.setActivationPolicy(.accessory)
app.run()
