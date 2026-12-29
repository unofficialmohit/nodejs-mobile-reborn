import XCTest

import NodejsMobileReborn

/// What nodejs-project/run.js reports.
private struct Step: Decodable {
    let step: String
    let area, name, error: String?
}

/// One test, because a process can only start Node.js once.
final class NodeRuntimeTests: XCTestCase {
    @MainActor
    func testRunsNodeInsideTheApp() throws {
        let environment = ProcessInfo.processInfo.environment
        let arguments = [
            environment["NODE_VERSION"] ?? "", environment["LIBRARY_VERSION"] ?? "",
            TimeZone.current.identifier,
        ]
        let ending = environment["ENDING"] ?? "stop"

        // tests/report.py reads the results from this file.
        let file = environment["RESULTS_FILE"] ?? "/dev/null"
        FileManager.default.createFile(atPath: file, contents: nil)
        let results = try XCTUnwrap(FileHandle(forWritingAtPath: file))

        var last: Step?
        var failures: [String] = []
        var deadline = Date()
        var stopped = false
        let echoed = expectation(description: "a message sent before the start comes back")
        let exited = expectation(description: "Node.js stops")

        // Sent before the script exists, so it has to wait for its listener.
        let text = "héllo 😀 \0 after NUL"
        NodeRuntime.on("echo") { message in
            XCTAssertEqual(message, text)
            echoed.fulfill()
        }
        XCTAssertFalse(NodeRuntime.stop())
        XCTAssertTrue(NodeRuntime.send("echo", text))

        let cancelled = NodeRuntime.on("test") { _ in XCTFail("this listener was cancelled") }
        cancelled.cancel()
        NodeRuntime.on("test") { message in
            XCTAssertTrue(Thread.isMainThread)
            results.write(Data("\(message)\n".utf8))
            NodeRuntime.send("noted", "")
            last = try? JSONDecoder().decode(Step.self, from: Data(message.utf8))
            if last?.step == "fail" {
                failures.append("\(last?.area ?? ""): \(last?.name ?? "")\n\(last?.error ?? "")")
            }
            deadline = Date() + 120
        }
        NodeRuntime.onExit { code in
            stopped = true
            XCTAssertEqual(code, ending == "stop" ? 42 : 1)
            exited.fulfill()
        }

        XCTAssertThrowsError(try NodeRuntime.start(script: "missing.js", in: .module))
        try NodeRuntime.start(script: "main.js", arguments: arguments, in: .module)
        XCTAssertThrowsError(try NodeRuntime.start(script: "main.js", in: .module))
        wait(for: [echoed], timeout: 60)

        // Once is enough. The second run is about the other way to end.
        if ending == "stop" {
            NodeRuntime.send("run", "")
            deadline = Date() + 120
            while last?.step != "end", !stopped, Date() < deadline {
                RunLoop.main.run(until: Date() + 0.05)
            }
            XCTAssertEqual(
                last?.step, "end", "Node.js stopped or hung during: \(last?.name ?? "the first test")")
            XCTAssertEqual(failures, [])
        }

        // Stopping, and an error in the script, end Node.js and leave the app running.
        NodeRuntime.send("end", ending)
        if ending == "stop" { XCTAssertTrue(NodeRuntime.stop()) }
        wait(for: [exited], timeout: 30)
        XCTAssertFalse(NodeRuntime.send("echo", "too late"))
        XCTAssertFalse(NodeRuntime.stop())
    }
}
