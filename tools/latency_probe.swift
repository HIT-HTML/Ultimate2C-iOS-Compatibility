// Read-only latency probe for the patched 8BitDo Ultimate 2C on macOS.
//
// Measures, for one controller connected over BLE:
//   - HID input-report arrival cadence at the kernel boundary (polling rate, jitter, gaps)
//   - kernel timestamp -> user-space callback delay (IOHIDValue)
//   - GameController.framework handler delivery delay relative to HID report arrival
//
// It does NOT measure physical press-to-photon latency (that needs an external
// sensor / high-speed camera). It opens the HID device for shared read only.
//
// Build: swiftc -O -swift-version 5 tools/latency_probe.swift -o /tmp/latency_probe
// Usage: /tmp/latency_probe [seconds=12]

import Foundation
import IOKit.hid
import GameController
import QuartzCore

let timebase: mach_timebase_info_data_t = {
    var t = mach_timebase_info_data_t()
    mach_timebase_info(&t)
    return t
}()

@inline(__always) func ticksToSeconds(_ t: UInt64) -> Double {
    Double(t) * Double(timebase.numer) / Double(timebase.denom) / 1e9
}
@inline(__always) func nowTicks() -> UInt64 { mach_absolute_time() }

func pct(_ sorted: [Double], _ p: Double) -> Double {
    guard !sorted.isEmpty else { return .nan }
    let idx = min(sorted.count - 1, max(0, Int((Double(sorted.count - 1) * p).rounded())))
    return sorted[idx]
}

func fmt(_ v: Double, _ places: Int = 2) -> String {
    String(format: "%.\(places)f", v)
}

let reportBuffer = UnsafeMutablePointer<UInt8>.allocate(capacity: 128)

final class Probe {
    var recordStart: UInt64 = UInt64.max
    var reportTimes: [UInt64] = []
    var reportDispatchMs: [Double] = []
    var reportIDs: [UInt32] = []
    var valueArrivals: [UInt64] = []
    var valueDelaysMs: [Double] = []
    var gcEvents: [(t: UInt64, name: String)] = []
    var gcAttached = false
    var gcInfo = "no GCController found"
    var deviceInfo: [String] = []
    var opened = false
}

let probe = Probe()

func onMatch(context: UnsafeMutableRawPointer?, result: IOReturn, sender: UnsafeMutableRawPointer?, device: IOHIDDevice) {
    let vid = (IOHIDDeviceGetProperty(device, kIOHIDVendorIDKey as CFString) as? Int) ?? -1
    let pid = (IOHIDDeviceGetProperty(device, kIOHIDProductIDKey as CFString) as? Int) ?? -1
    guard (vid == 0x2DC8 && pid == 0x6002) || (vid == 0x045E && pid == 0x0B13) else { return }
    let product = (IOHIDDeviceGetProperty(device, kIOHIDProductKey as CFString) as? String) ?? "?"
    let transport = (IOHIDDeviceGetProperty(device, kIOHIDTransportKey as CFString) as? String) ?? "?"
    let interval = (IOHIDDeviceGetProperty(device, kIOHIDReportIntervalKey as CFString) as? Int) ?? -1
    let location = (IOHIDDeviceGetProperty(device, kIOHIDLocationIDKey as CFString) as? Int) ?? -1
    probe.deviceInfo.append("\(product) vid=0x\(String(vid, radix: 16)) pid=0x\(String(pid, radix: 16)) transport=\(transport) ReportInterval=\(interval)us location=0x\(String(location, radix: 16))")

    IOHIDDeviceRegisterInputReportWithTimeStampCallback(device, reportBuffer, 128, onReport, nil)
    IOHIDDeviceRegisterInputValueCallback(device, onValue, nil)
    let r = IOHIDDeviceOpen(device, IOOptionBits(kIOHIDOptionsTypeNone))
    probe.deviceInfo.append("IOHIDDeviceOpen -> \(r == kIOReturnSuccess ? "success" : String(format: "0x%08x", r))")
    probe.opened = (r == kIOReturnSuccess)
}

func onReport(context: UnsafeMutableRawPointer?, result: IOReturn, sender: UnsafeMutableRawPointer?, type: IOHIDReportType, reportID: UInt32, report: UnsafeMutablePointer<UInt8>, reportLength: CFIndex, timeStamp: UInt64) {
    let t = nowTicks()
    if t >= probe.recordStart {
        probe.reportTimes.append(timeStamp)
        probe.reportDispatchMs.append(ticksToSeconds(t >= timeStamp ? t - timeStamp : 0) * 1000.0)
        probe.reportIDs.append(reportID)
    }
}

func onValue(context: UnsafeMutableRawPointer?, result: IOReturn, sender: UnsafeMutableRawPointer?, value: IOHIDValue) {
    let arrival = nowTicks()
    if arrival < probe.recordStart { return }
    let kernelTs = IOHIDValueGetTimeStamp(value)
    probe.valueArrivals.append(arrival)
    probe.valueDelaysMs.append(ticksToSeconds(arrival >= kernelTs ? arrival - kernelTs : 0) * 1000.0)
}

func recordGC(_ name: String) {
    let t = nowTicks()
    if t >= probe.recordStart { probe.gcEvents.append((t, name)) }
}

func attachGameController() {
    for c in GCController.controllers() {
        let vendor = c.vendorName ?? "?"
        let product = c.productCategory
        guard vendor.contains("8BitDo") || vendor.contains("Ultimate") || vendor.contains("SN30") || c.extendedGamepad != nil && vendor != "?" else { continue }
        // Prefer the 8BitDo pad if several controllers are attached.
        if probe.gcAttached && !(vendor.contains("8BitDo") || vendor.contains("Ultimate")) { continue }
        guard let g = c.extendedGamepad else { continue }
        probe.gcAttached = true
        probe.gcInfo = "vendor=\(vendor) category=\(product) attached=\(c.isAttachedToDevice)"

        let buttons: [(String, GCControllerButtonInput)] = [
            ("A", g.buttonA), ("B", g.buttonB), ("X", g.buttonX), ("Y", g.buttonY),
            ("L1", g.leftShoulder), ("R1", g.rightShoulder),
            ("L3", g.leftThumbstickButton ?? GCControllerButtonInput()),
            ("R3", g.rightThumbstickButton ?? GCControllerButtonInput()),
            ("Menu", g.buttonMenu), ("Options", g.buttonOptions ?? GCControllerButtonInput()),
            ("Home", g.buttonHome ?? GCControllerButtonInput()),
            ("DUp", g.dpad.up), ("DDown", g.dpad.down), ("DLeft", g.dpad.left), ("DRight", g.dpad.right),
            ("LT", g.leftTrigger), ("RT", g.rightTrigger),
        ]
        for (name, b) in buttons {
            b.pressedChangedHandler = { _, _, pressed in
                if pressed { recordGC(name) }
            }
        }
        g.leftThumbstick.xAxis.valueChangedHandler = { _, _ in recordGC("LX") }
        g.leftThumbstick.yAxis.valueChangedHandler = { _, _ in recordGC("LY") }
        g.rightThumbstick.xAxis.valueChangedHandler = { _, _ in recordGC("RX") }
        g.rightThumbstick.yAxis.valueChangedHandler = { _, _ in recordGC("RY") }
        break
    }
}

func nearestPreceding(_ t: UInt64, in arr: [UInt64]) -> UInt64? {
    guard !arr.isEmpty else { return nil }
    var lo = 0, hi = arr.count - 1
    while lo < hi {
        let mid = (lo + hi + 1) / 2
        if arr[mid] <= t { lo = mid } else { hi = mid - 1 }
    }
    return arr[lo] <= t ? arr[lo] : nil
}

// ---- main ----
let duration = CommandLine.arguments.dropFirst().first.flatMap { Double($0) } ?? 12.0
let manager = IOHIDManagerCreate(kCFAllocatorDefault, IOOptionBits(kIOHIDOptionsTypeNone))
let match: [String: Any] = [kIOHIDVendorIDKey: 0x045E, kIOHIDProductIDKey: 0x0B13]
IOHIDManagerSetDeviceMatching(manager, match as CFDictionary)
IOHIDManagerRegisterDeviceMatchingCallback(manager, onMatch, nil)
IOHIDManagerScheduleWithRunLoop(manager, CFRunLoopGetMain(), CFRunLoopMode.defaultMode.rawValue)
let openResult = IOHIDManagerOpen(manager, IOOptionBits(kIOHIDOptionsTypeNone))
print("manager open: \(openResult == kIOReturnSuccess ? "success" : String(format: "0x%08x", openResult))")

GCController.shouldMonitorBackgroundEvents = true
RunLoop.current.run(until: Date().addingTimeInterval(1.5))
attachGameController()
let visibleControllers = GCController.controllers().count

print("--- devices ---")
for info in probe.deviceInfo { print(info) }
print("--- GameController ---")
print("controllers visible: \(visibleControllers)")
print(probe.gcInfo)
print("Recording for \(fmt(duration, 1)) s. Keep the controller awake and move the left stick / press buttons.")
fflush(stdout)

probe.recordStart = nowTicks()
let end = Date().addingTimeInterval(duration)
while Date() < end {
    RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
}

let reportTimes = probe.reportTimes
let reportIDs = probe.reportIDs
let valueDelays = probe.valueDelaysMs
print("--- results ---")
print("reports received: \(reportTimes.count)  (reportIDs: \(Dictionary(grouping: reportIDs, by: { $0 }).mapValues { $0.count }.sorted { $0.key < $1.key }.map { "id\($0.key)=\($0.value)" }.joined(separator: ", ")))")

if reportTimes.count >= 2 {
    let span = ticksToSeconds(reportTimes.last! - reportTimes.first!)
    let intervals = zip(reportTimes.dropFirst(), reportTimes).map { ticksToSeconds($0 - $1) * 1000.0 }.sorted()
    let gaps = intervals.filter { $0 > 25.0 }
    print("span: \(fmt(span, 3)) s   effective rate: \(fmt(Double(reportTimes.count - 1) / span, 2)) Hz")
    print("report interval ms: p50=\(fmt(pct(intervals, 0.50))) p90=\(fmt(pct(intervals, 0.90))) p95=\(fmt(pct(intervals, 0.95))) p99=\(fmt(pct(intervals, 0.99))) max=\(fmt(intervals.last!))")
    print("mean interval ms: \(fmt(intervals.reduce(0, +) / Double(intervals.count), 3))   intervals>25ms (quiet periods): \(gaps.count)")
    // histogram, 1 ms buckets up to 16 ms, then overflow
    var buckets = [Int](repeating: 0, count: 17)
    for v in intervals {
        let b = min(16, max(0, Int(v.rounded())))
        buckets[b] += 1
    }
    print("histogram (interval ms -> count): " + buckets.enumerated().filter { $0.element > 0 }.map { $0.offset == 16 ? ">16:\($0.element)" : "\($0.offset):\($0.element)" }.joined(separator: " "))
    // quick check for bursts within a single report interval: count intervals < 4 ms
    let fast = intervals.filter { $0 < 4.0 }.count
    print("intervals < 4 ms (bursts/coalesced BLE events): \(fast) (\(fmt(Double(fast) * 100.0 / Double(intervals.count), 1))%)")
    let mid = intervals.filter { $0 >= 4.0 && $0 < 12.0 }.count
    let slow = intervals.filter { $0 >= 12.0 }.count
    print("interval buckets: <4ms=\(fast)  4-12ms=\(mid)  >=12ms=\(slow)")

    // cluster reports into delivery events: reports within 2 ms of the previous one belong to the same burst
    var clusters: [[UInt64]] = []
    for t in reportTimes {
        if let last = clusters.last?.last, ticksToSeconds(t - last) * 1000.0 < 2.0 {
            clusters[clusters.count - 1].append(t)
        } else {
            clusters.append([t])
        }
    }
    if clusters.count >= 3 {
        let starts = clusters.map { $0[0] }
        let periods = zip(starts.dropFirst(), starts).map { ticksToSeconds($0 - $1) * 1000.0 }.sorted()
        let sizes = clusters.map { $0.count }
        let sizeHist = Dictionary(grouping: sizes, by: { $0 }).mapValues { $0.count }.sorted { $0.key < $1.key }.map { "\($0.key)report(s)=\($0.value)" }.joined(separator: " ")
        print("delivery events (bursts): \(clusters.count)  period ms: p50=\(fmt(pct(periods, 0.50), 3)) p95=\(fmt(pct(periods, 0.95), 3)) max=\(fmt(periods.last!, 3))  mean=\(fmt(periods.reduce(0,+)/Double(periods.count), 3))")
        print("reports per delivery event: mean=\(fmt(Double(sizes.reduce(0,+))/Double(sizes.count), 2))  distribution: \(sizeHist)")
    }

    if CommandLine.arguments.contains("--dump") {
        let seq = zip(reportTimes.dropFirst().prefix(60), reportTimes.prefix(60)).map { fmt(ticksToSeconds($0 - $1) * 1000.0, 2) }
        print("first intervals ms: " + seq.joined(separator: " "))
    }
}

if !valueDelays.isEmpty {
    let d = valueDelays.sorted()
    print("IOHIDValue kernel->callback delay ms: n=\(d.count) p50=\(fmt(pct(d, 0.50), 3)) p95=\(fmt(pct(d, 0.95), 3)) p99=\(fmt(pct(d, 0.99), 3)) max=\(fmt(d.last!, 3))")
}

if probe.gcEvents.isEmpty {
    print("GameController events: 0 (no GC events observed; controller idle or framework not delivering while streaming)")
} else {
    let times = probe.gcEvents.map { $0.t }.sorted()
    let gcIntervals = zip(times.dropFirst(), times).map { ticksToSeconds($0 - $1) * 1000.0 }.sorted()
    var deltas: [Double] = []
    for e in probe.gcEvents {
        if let r = nearestPreceding(e.t, in: reportTimes) {
            deltas.append(ticksToSeconds(e.t >= r ? e.t - r : r - e.t) * 1000.0)
        }
    }
    deltas.sort()
    let names = Dictionary(grouping: probe.gcEvents, by: { $0.name }).mapValues { $0.count }.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }.joined(separator: " ")
    print("GameController events: \(probe.gcEvents.count) (\(names))")
    if gcIntervals.count >= 2 {
        print("GC event spacing ms: p50=\(fmt(pct(gcIntervals, 0.50))) p95=\(fmt(pct(gcIntervals, 0.95))) max=\(fmt(gcIntervals.last!))")
    }
    if !deltas.isEmpty {
        print("GC handler vs HID report arrival |delta| ms: p50=\(fmt(pct(deltas, 0.50), 3)) p95=\(fmt(pct(deltas, 0.95), 3)) max=\(fmt(deltas.last!, 3))")
    }
}

if !probe.reportDispatchMs.isEmpty {
    let d = probe.reportDispatchMs.sorted()
    print("HID report kernel->callback delay ms: n=\(d.count) p50=\(fmt(pct(d, 0.50), 3)) p95=\(fmt(pct(d, 0.95), 3)) p99=\(fmt(pct(d, 0.99), 3)) max=\(fmt(d.last!, 3))")
}

IOHIDManagerClose(manager, IOOptionBits(kIOHIDOptionsTypeNone))
