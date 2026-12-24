#!/bin/bash
# Build LYA.app without signing it. Needs Xcode, so this runs on GitHub's Mac.
# Usage: build-app.sh iphoneos|iphonesimulator OUTPUT_FOLDER
set -euo pipefail
sdk=$1
mkdir -p "$2"
out=$(cd "$2" && pwd)
cd "$(dirname "$0")"

minimum=17.0  # Keep in step with Package.swift.
target=arm64-apple-ios$minimum
platform=iPhoneOS
if [ "$sdk" = iphonesimulator ]; then
  target+=-simulator
  platform=iPhoneSimulator
fi

app=$out/LYA.app
mkdir "$app"
xcrun --sdk "$sdk" swiftc -target "$target" -swift-version 5 -O -whole-module-optimization -gnone \
  -parse-as-library -module-name LYA Sources/LYA/*.swift -o "$app/LYA"

# Info.plist holds what the app declares. These are the keys Xcode or xtool would add.
plist=$app/Info.plist
cp Info.plist "$plist"
set_key() { plutil -replace "$1" "$2" "$3" "$plist"; }
set_key CFBundleIdentifier -string "$(sed -n 's/^bundleID: *//p' xtool.yml)"
set_key CFBundleExecutable -string LYA
set_key CFBundleName -string LYA
set_key CFBundlePackageType -string APPL
set_key CFBundleInfoDictionaryVersion -string 6.0
set_key CFBundleDevelopmentRegion -string en
set_key CFBundleShortVersionString -string 1.0
set_key CFBundleVersion -string "${GITHUB_RUN_NUMBER:-1}"
set_key CFBundleSupportedPlatforms -json "[\"$platform\"]"
set_key DTPlatformName -string "$sdk"
set_key DTSDKName -string "$sdk$(xcrun --sdk "$sdk" --show-sdk-version)"
set_key LSRequiresIPhoneOS -bool YES
set_key MinimumOSVersion -string "$minimum"
set_key UIDeviceFamily -json '[1]'
set_key UILaunchScreen -json '{}'
set_key CFBundleIcons -json '{"CFBundlePrimaryIcon":{"CFBundleIconFiles":["AppIcon60x60"]}}'

icon=../../desktop/assets/lya-phone-icon.png
cp "$icon" "$app/AppIcon60x60@3x.png"
sips --resampleHeightWidth 120 120 "$icon" --out "$app/AppIcon60x60@2x.png" >/dev/null
plutil -lint "$plist"
