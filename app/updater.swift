// ALS Downgrade - silent automatic updates (by Carni)
//
// Every launch, and in the background at login and every few hours, the app asks GitHub
// for the latest release. If it is newer, it downloads it, checks its SHA-256 against
// SHA256SUMS.txt from the same release, and swaps the app in place. Nothing is shown on
// screen. Conversions wait for the check, so an outdated copy never converts a project
// while a newer version is available.
import Cocoa
import CryptoKit

enum Updater {
    static let bundleID = "com.carni.alsdowngrade"
    static let agentLabel = "com.carni.alsdowngrade.updater"
    static var feed: URL {
        URL(string: ProcessInfo.processInfo.environment["ALSD_FEED"]
            ?? "https://api.github.com/repos/SirAI-stack/als-downgrade/releases/latest")!
    }
    static let support = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/ALS Downgrade")

    static func log(_ m: String) {
        let f = support.appendingPathComponent("update.log")
        try? FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
        let line = "\(ISO8601DateFormatter().string(from: Date()))  \(m)\n"
        if let h = try? FileHandle(forWritingTo: f) { h.seekToEndOfFile(); h.write(Data(line.utf8)); h.closeFile() }
        else { try? line.write(to: f, atomically: true, encoding: .utf8) }
    }

    static var current: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0"
    }
    static func newer(_ a: String, than b: String) -> Bool {
        let x = a.split(separator: ".").map { Int($0) ?? 0 }, y = b.split(separator: ".").map { Int($0) ?? 0 }
        for i in 0..<max(x.count, y.count) {
            let p = i < x.count ? x[i] : 0, q = i < y.count ? y[i] : 0
            if p != q { return p > q }
        }
        return false
    }

    static func get(_ url: URL, timeout: TimeInterval) -> Data? {
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        req.setValue("ALS-Downgrade-Updater", forHTTPHeaderField: "User-Agent")
        var out: Data?
        let sem = DispatchSemaphore(value: 0)
        URLSession.shared.dataTask(with: req) { d, r, _ in
            if let h = r as? HTTPURLResponse, h.statusCode != 200 { out = nil } else { out = d }
            sem.signal()
        }.resume()
        sem.wait()
        return out
    }

    @discardableResult
    static func run(_ tool: String, _ args: [String]) -> (Int32, String) {
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: tool); p.arguments = args
        p.standardOutput = pipe; p.standardError = pipe
        do { try p.run() } catch { return (-1, "") }
        let d = pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return (p.terminationStatus, String(decoding: d, as: UTF8.self))
    }

    /// Checks and installs. Returns true if a newer version was installed in place.
    static func update() -> Bool {
        // one updater at a time (app + background agent)
        try? FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
        let lock = open(support.appendingPathComponent(".update.lock").path, O_CREAT | O_RDWR | O_EXLOCK | O_NONBLOCK, 0o644)
        guard lock >= 0 else { return false }
        defer { close(lock) }
        guard let d = get(feed, timeout: 15),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
              let tag = j["tag_name"] as? String,
              let assets = j["assets"] as? [[String: Any]] else { log("check: offline or no release"); return false }
        let latest = tag.trimmingCharacters(in: CharacterSet(charactersIn: "vV"))
        guard newer(latest, than: current) else { return false }
        func asset(_ ok: (String) -> Bool) -> URL? {
            assets.first { ok(($0["name"] as? String) ?? "") }
                .flatMap { ($0["browser_download_url"] as? String).flatMap(URL.init(string:)) }
        }
        guard let dmgURL = asset({ $0.hasSuffix(".dmg") }), let sumURL = asset({ $0 == "SHA256SUMS.txt" }) else {
            log("\(latest): release without .dmg or SHA256SUMS.txt, skipped"); return false
        }
        guard let sums = get(sumURL, timeout: 30).map({ String(decoding: $0, as: UTF8.self) }),
              let dmg = get(dmgURL, timeout: 600) else { log("\(latest): download failed"); return false }
        let hash = SHA256.hash(data: dmg).map { String(format: "%02x", $0) }.joined()
        let want = sums.split(separator: "\n").first { $0.hasSuffix(dmgURL.lastPathComponent) }?
            .split(separator: " ").first.map(String.init)?.lowercased()
        guard hash == want else { log("\(latest): checksum mismatch, not installed"); return false }

        let fm = FileManager.default
        let work = fm.temporaryDirectory.appendingPathComponent("alsd-update-\(UUID().uuidString)")
        try? fm.createDirectory(at: work, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: work) }
        let dmgFile = work.appendingPathComponent("u.dmg"), mnt = work.appendingPathComponent("mnt")
        do { try dmg.write(to: dmgFile) } catch { log("\(latest): cannot write"); return false }
        guard run("/usr/bin/hdiutil", ["attach", "-nobrowse", "-readonly", "-noautoopen", "-quiet",
                                        "-mountpoint", mnt.path, dmgFile.path]).0 == 0 else {
            log("\(latest): cannot open dmg"); return false }
        defer { run("/usr/bin/hdiutil", ["detach", "-quiet", "-force", mnt.path]) }
        let newApp = mnt.appendingPathComponent("ALS Downgrade.app")
        guard let info = NSDictionary(contentsOf: newApp.appendingPathComponent("Contents/Info.plist")),
              info["CFBundleIdentifier"] as? String == bundleID,
              (info["CFBundleShortVersionString"] as? String) == latest,
              run("/usr/bin/codesign", ["--verify", "--deep", newApp.path]).0 == 0 else {
            log("\(latest): app in dmg not valid"); return false }

        // Swap: copy next to the installed app, then two renames (never a half-installed app).
        let target = URL(fileURLWithPath: Bundle.main.bundlePath)
        let staged = target.deletingLastPathComponent().appendingPathComponent(".ALS Downgrade.update.app")
        let old = work.appendingPathComponent("old.app")
        try? fm.removeItem(at: staged)
        guard run("/usr/bin/ditto", [newApp.path, staged.path]).0 == 0 else {
            log("\(latest): no permission to write \(target.deletingLastPathComponent().path)"); return false }
        do {
            try fm.moveItem(at: target, to: old)
            do { try fm.moveItem(at: staged, to: target) } catch { try? fm.moveItem(at: old, to: target); throw error }
        } catch { log("\(latest): swap failed: \(error.localizedDescription)"); try? fm.removeItem(at: staged); return false }
        run("/usr/bin/xattr", ["-dr", "com.apple.quarantine", target.path])
        log("updated \(current) -> \(latest)")
        return true
    }

    /// Background agent: at login and every 6 hours, `ALSDowngrade --update-only`.
    static func installAgent() {
        let exe = Bundle.main.executablePath!
        let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents")
        let plist = dir.appendingPathComponent(agentLabel + ".plist")
        let want: [String: Any] = [
            "Label": agentLabel, "ProgramArguments": [exe, "--update-only"],
            "RunAtLoad": true, "StartInterval": 21600, "ProcessType": "Background",
            "LowPriorityIO": true, "Nice": 10,
        ]
        if let have = NSDictionary(contentsOf: plist), have.isEqual(to: want) { return }
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        (want as NSDictionary).write(to: plist, atomically: true)
        let uid = String(getuid())
        run("/bin/launchctl", ["bootout", "gui/\(uid)/\(agentLabel)"])
        run("/bin/launchctl", ["bootstrap", "gui/\(uid)", plist.path])
    }
}
