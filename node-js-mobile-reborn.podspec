# The library for CocoaPods. Package.swift describes the same library for the Swift
# Package Manager. Both use the same Swift code and the same download, whose address
# and checksum are read from there, so that they can never differ.
#
# The directory of CocoaPods takes no new libraries since December 2026. That is
# why an app names this repository and a tag, see README.md.
Pod::Spec.new do |s|
  package = File.read(File.join(__dir__, 'Package.swift'))
  url, checksum = %w[releaseURL releaseChecksum].map { |name| package[/^let #{name} = "(.*)"$/, 1] }

  s.name = 'node-js-mobile-reborn'
  s.module_name = 'NodeJsMobileReborn'
  s.version = File.read(File.join(__dir__, 'VERSION')).strip
  s.summary = 'Node.js inside an iOS app.'
  s.homepage = 'https://github.com/unofficialmohit/node-js-mobile-reborn'
  s.license = { type: 'MIT', file: 'LICENSE' }
  s.author = 'unofficialmohit'
  s.source = { git: "#{s.homepage}.git", tag: s.version.to_s }

  s.platform = :ios, '16.5'
  s.swift_version = '5.0'
  s.source_files = 'platforms/ios/Sources/*.swift'
  s.vendored_frameworks = 'build/ios/NodeMobile.xcframework'

  # There is no simulator for Intel processors in the framework. Without this, Xcode
  # tries to build the app for them as well when no simulator is chosen.
  excluded = { 'EXCLUDED_ARCHS[sdk=iphonesimulator*]' => 'x86_64' }
  s.pod_target_xcconfig = excluded
  s.user_target_xcconfig = excluded

  # Between releases there is no download, and the framework built here is used.
  # CocoaPods never runs this for a pod with a :path.
  unless url.empty?
    s.prepare_command = <<-SH
      mkdir -p build/ios
      cd build/ios
      curl --fail --location --silent --show-error --retry 3 --output NodeMobile.zip '#{url}'
      echo '#{checksum}  NodeMobile.zip' | shasum --algorithm 256 --check
      ditto -x -k NodeMobile.zip .
      rm NodeMobile.zip
    SH
  end
end
