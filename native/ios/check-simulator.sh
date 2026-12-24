#!/bin/bash
# Open the simulator build on a virtual iPhone. Fail if it closes by itself or its first page is missing.
# Usage: check-simulator.sh LYA.app SCREENSHOT.png
set -euo pipefail
bundle=$(plutil -extract CFBundleIdentifier raw "$1/Info.plist")
runtime=$(xcrun simctl list runtimes --json |
  python3 -c 'import json,sys; print([r["identifier"] for r in json.load(sys.stdin)["runtimes"] if r["isAvailable"] and r["platform"] == "iOS"][-1])')
echo "Runtime: $runtime"
for model in iPhone-11 iPhone-17 iPhone-16; do  # The owner has an iPhone 11.
  phone=$(xcrun simctl create LYA "com.apple.CoreSimulator.SimDeviceType.$model" "$runtime" 2>/dev/null) && break
done
echo "Model: $model"
trap 'xcrun simctl delete "$phone" || true' EXIT
xcrun simctl bootstatus "$phone" -b
xcrun simctl install "$phone" "$1"
process=$(xcrun simctl launch "$phone" "$bundle" | sed 's/.*: //')
sleep 15
xcrun simctl io "$phone" screenshot "$2"
kill -0 "$process" || { echo 'LYA closed by itself.'; exit 1; }
echo 'LYA opened and stayed open.'
swift "$(dirname "$0")/read-screen.swift" "$2" 'LYA Laptop' 'Laptop address' 'Connect with passkey'
