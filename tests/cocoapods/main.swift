// The app of tests/run-cocoapods.sh. It has no window, so it can run without a
// simulator that has started.
import Foundation
import NodejsMobileReborn

NodeRuntime.on("greeting") { message in print(message) }
NodeRuntime.onExit { code in exit(code) }
try NodeRuntime.start(script: "main.js")
NodeRuntime.send("name", "CocoaPods")

DispatchQueue.main.asyncAfter(deadline: .now() + 60) { fatalError("Node.js did not answer") }
dispatchMain()
