// Render a MIDI file to AIFF offline using macOS's built-in DLS synth.
// usage: midirender in.mid out.aif
import AVFoundation
import Foundation

let args = CommandLine.arguments
guard args.count == 3 else { FileHandle.standardError.write("usage: midirender in.mid out.aif\n".data(using: .utf8)!); exit(2) }
let inURL = URL(fileURLWithPath: args[1])
let outURL = URL(fileURLWithPath: args[2])

let engine = AVAudioEngine()
let sampler = AVAudioUnitSampler()
engine.attach(sampler)
engine.connect(sampler, to: engine.mainMixerNode, format: nil)

let seq = AVAudioSequencer(audioEngine: engine)
do {
    try seq.load(from: inURL, options: [])
} catch {
    FileHandle.standardError.write("load failed: \(error)\n".data(using: .utf8)!); exit(1)
}

// Length + a tail so the last note decays rather than being chopped.
var length: Double = 0
for t in seq.tracks { length = max(length, t.lengthInSeconds) }
length += 2.0

let fmt = engine.mainMixerNode.outputFormat(forBus: 0)
do {
    try engine.enableManualRenderingMode(.offline, format: fmt, maximumFrameCount: 4096)
    try engine.start()
    seq.prepareToPlay()
    try seq.start()
} catch {
    FileHandle.standardError.write("engine failed: \(error)\n".data(using: .utf8)!); exit(1)
}

let settings: [String: Any] = [
    AVFormatIDKey: kAudioFormatLinearPCM,
    AVSampleRateKey: fmt.sampleRate,
    AVNumberOfChannelsKey: fmt.channelCount,
    AVLinearPCMBitDepthKey: 16,
    AVLinearPCMIsFloatKey: false,
    AVLinearPCMIsBigEndianKey: false,
]
guard let file = try? AVAudioFile(forWriting: outURL, settings: settings,
                                  commonFormat: .pcmFormatFloat32, interleaved: false) else {
    FileHandle.standardError.write("cannot open output\n".data(using: .utf8)!); exit(1)
}
guard let buf = AVAudioPCMBuffer(pcmFormat: engine.manualRenderingFormat,
                                 frameCapacity: engine.manualRenderingMaximumFrameCount) else { exit(1) }

let total = AVAudioFramePosition(length * fmt.sampleRate)
while engine.manualRenderingSampleTime < total {
    let remaining = total - engine.manualRenderingSampleTime
    let frames = AVAudioFrameCount(min(AVAudioFramePosition(buf.frameCapacity), remaining))
    do {
        let status = try engine.renderOffline(frames, to: buf)
        if status == .success { try file.write(from: buf) } else if status == .cannotDoInCurrentContext { continue } else { break }
    } catch {
        FileHandle.standardError.write("render failed: \(error)\n".data(using: .utf8)!); exit(1)
    }
}
engine.stop()
print("wrote \(outURL.path) (\(String(format: "%.1f", length))s)")
