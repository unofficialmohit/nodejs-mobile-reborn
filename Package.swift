// swift-tools-version:5.9
import PackageDescription

// Every release tag names its own download, so a version never changes once it
// is out. The release workflow fills these in. While they are empty, the package
// uses the framework built in this checkout.
let releaseURL = "https://github.com/unofficialmohit/nodejs-mobile-reborn/releases/download/1.0.1/NodeMobile-1.0.1.xcframework.zip"
let releaseChecksum = "3a44a3581200a9c1e92515b8662cbaf2b400cf2efdd25147e4001a90b557c8fd"

let runtime: Target = releaseURL.isEmpty
    ? .binaryTarget(name: "NodeMobile", path: "build/ios/NodeMobile.xcframework")
    : .binaryTarget(name: "NodeMobile", url: releaseURL, checksum: releaseChecksum)

let package = Package(
    name: "nodejs-mobile-reborn",
    platforms: [.iOS("16.5")],
    products: [
        .library(name: "NodejsMobileReborn", targets: ["NodejsMobileReborn"]),
    ],
    targets: [
        runtime,
        .target(
            name: "NodejsMobileReborn",
            dependencies: ["NodeMobile"],
            path: "platforms/ios/Sources"),
        .testTarget(
            name: "NodejsMobileRebornTests",
            dependencies: ["NodejsMobileReborn"],
            path: "tests",
            sources: ["ios"],
            resources: [.copy("on-device/nodejs-project")]),
    ])
