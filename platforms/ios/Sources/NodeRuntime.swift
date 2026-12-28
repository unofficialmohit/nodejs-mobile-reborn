import Foundation
import NodeMobile
import os

/// Runs Node.js inside the app, on a thread of its own.
///
/// Add a folder named `nodejs-project` to the app target as a folder reference,
/// then:
///
///     NodeRuntime.on("greeting") { message in label.text = message }
///     try NodeRuntime.start(script: "main.js")
///     NodeRuntime.send("name", "iOS")
///
/// The script talks to the app through `require('node-js-mobile-reborn')`, which
/// has the same `on` and `send`.
public enum NodeRuntime {
    public typealias MessageListener = @MainActor @Sendable (String) -> Void
    public typealias ExitListener = @MainActor @Sendable (Int32) -> Void

    public enum StartError: Error {
        /// A process can only start Node.js once, even after the script has ended.
        case alreadyStarted
        case scriptNotFound(String)
    }

    /// Returned by `on`. Listening goes on until `cancel()` is called; letting go
    /// of the value does not end it.
    public final class Subscription: Sendable {
        fileprivate let channel: String
        fileprivate let listener: MessageListener

        fileprivate init(channel: String, listener: @escaping MessageListener) {
            self.channel = channel
            self.listener = listener
        }

        public func cancel() {
            NodeRuntime.state.withLock { state in
                state.subscriptions.removeAll { $0 === self }
            }
        }
    }

    private static let stackSize = 4 * 1024 * 1024  // V8 expects about 1 MB to itself

    private struct State {
        var started = false
        var subscriptions: [Subscription] = []
        var exitListeners: [ExitListener] = []
    }

    private static let state = OSAllocatedUnfairLock(initialState: State())

    /// Starts Node.js and returns at once.
    ///
    /// The script's working directory is the app's Application Support directory.
    /// Keep data there: the bundle that holds the project is read-only.
    ///
    /// - Parameters:
    ///   - script: the script to run, relative to `nodejs-project` in the bundle.
    ///     An absolute path is used as it is.
    ///   - arguments: what the script finds in `process.argv` from index 2.
    public static func start(
        script: String, arguments: [String] = [], in bundle: Bundle = .main
    ) throws {
        let path = script.hasPrefix("/")
            ? script
            : bundle.bundleURL.appendingPathComponent("nodejs-project/\(script)").path
        guard FileManager.default.fileExists(atPath: path) else {
            throw StartError.scriptNotFound(path)
        }
        // iOS does not create this directory by itself.
        let directory = try FileManager.default.url(
            for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true
        ).path

        try state.withLock { state in
            if state.started { throw StartError.alreadyStarted }
            state.started = true
        }
        FileManager.default.changeCurrentDirectoryPath(directory)
        node_mobile_set_listener({ channel, message, length, _ in
            guard let channel, let message else { return }
            let bytes = UnsafeRawBufferPointer(start: message, count: length)
            NodeRuntime.receive(String(cString: channel), String(decoding: bytes, as: UTF8.self))
        }, nil)

        let thread = Thread {
            let command = ([path] + arguments).map { strdup($0) }
            let code = node_mobile_start(
                Int32(command.count), command.map { UnsafePointer($0) }, directory)
            command.forEach { free($0) }
            let listeners = state.withLock { $0.exitListeners }
            DispatchQueue.main.async {
                for listener in listeners { listener(code) }
            }
        }
        thread.name = "node"
        thread.stackSize = stackSize
        thread.start()
    }

    /// Calls the listener on the main queue for every message JavaScript sends on
    /// the channel. Add listeners before `start`: a message nobody listens for is
    /// dropped.
    @discardableResult
    public static func on(
        _ channel: String, _ listener: @escaping MessageListener
    ) -> Subscription {
        let subscription = Subscription(channel: channel, listener: listener)
        state.withLock { $0.subscriptions.append(subscription) }
        return subscription
    }

    /// Calls the listener on the main queue with the exit code once Node.js has
    /// stopped. The code is -1 if it could not be started.
    public static func onExit(_ listener: @escaping ExitListener) {
        state.withLock { $0.exitListeners.append(listener) }
    }

    /// Sends a message to JavaScript, from any thread. Messages sent early wait
    /// until the script listens to the channel.
    ///
    /// - Returns: false if Node.js has stopped.
    @discardableResult
    public static func send(_ channel: String, _ message: String) -> Bool {
        node_mobile_send(channel, message, message.utf8.count)
    }

    /// Stops Node.js as if the script had called `process.exit()`, after the
    /// messages sent before. Returns at once; `onExit` tells when it has stopped.
    /// A script that never returns to the event loop is not interrupted.
    ///
    /// - Returns: false if Node.js is not running.
    @discardableResult
    public static func stop() -> Bool {
        node_mobile_stop()
    }

    /// Called on the Node.js thread.
    private static func receive(_ channel: String, _ message: String) {
        DispatchQueue.main.async {
            let matching = state.withLock { state in
                state.subscriptions.filter { $0.channel == channel }
            }
            for subscription in matching { subscription.listener(message) }
        }
    }
}
