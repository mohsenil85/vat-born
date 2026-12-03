import AVFoundation
import Foundation
import MediaPlayer

/// Owns iOS background-safe audio routing (CarPlay Bluetooth HFP/A2DP, AirPods, lock screen),
/// 16 kHz mono PCM WAV capture with voice-activity silence detection, Kokoro WAV playback,
/// synthesized eyes-free audio chimes, and steering-wheel remote commands.
@MainActor
final class AudioEngine: NSObject, ObservableObject, AVAudioPlayerDelegate {
    @Published private(set) var micLevel: Float = 0
    @Published private(set) var isRecording: Bool = false
    @Published private(set) var isPlaying: Bool = false

    var onAutoStopRecording: ((Data?) -> Void)?
    var onPlaybackFinished: (() -> Void)?
    var onRemotePrimaryTrigger: (() -> Void)?
    var onRemoteSkipTrigger: (() -> Void)?

    private let engine = AVAudioEngine()
    private var player: AVAudioPlayer?
    private var chimePlayer: AVAudioPlayer?

    private let pcmLock = NSLock()
    private var pcmSamples = Data()

    // VAD state (updated from audio tap callback)
    private var autoStopEnabled: Bool = false
    private var speechDetected: Bool = false
    private var recordingStartedAt: Date = .distantPast
    private var lastVoiceAt: Date = .distantPast
    private var autoStopFired: Bool = false

    // Tuned for car cabin + AirPods: speech onset above road hum, 1.6s trailing silence ends turn.
    private let speechOnsetRMS: Float = 0.022
    private let silenceDuration: TimeInterval = 1.6
    private let noSpeechTimeout: TimeInterval = 11.0
    private let maxTurnDuration: TimeInterval = 45.0

    override init() {
        super.init()
        configureRemoteCommands()
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleInterruption(_:)),
            name: AVAudioSession.interruptionNotification,
            object: nil
        )
    }

    func requestMicPermission() async -> Bool {
        await withCheckedContinuation { continuation in
            AVAudioApplication.requestRecordPermission { granted in
                continuation.resume(returning: granted)
            }
        }
    }

    func configureSessionForPlayback() {
        let session = AVAudioSession.sharedInstance()
        do {
            try session.setCategory(
                .playback,
                mode: .spokenAudio,
                options: [.allowBluetoothA2DP, .duckOthers]
            )
            try session.setActive(true)
        } catch {
            // Keep running even if route transition is momentarily busy.
        }
    }

    func configureSessionForRecording() {
        let session = AVAudioSession.sharedInstance()
        do {
            try session.setCategory(
                .playAndRecord,
                mode: .voiceChat,
                options: [.allowBluetoothHFP, .allowBluetoothA2DP, .defaultToSpeaker]
            )
            try session.setActive(true)
        } catch {
            // Fallback to default spokenAudio category.
            try? session.setCategory(
                .playAndRecord,
                mode: .spokenAudio,
                options: [.allowBluetoothHFP, .defaultToSpeaker]
            )
            try? session.setActive(true)
        }
    }

    func updateNowPlaying(title: String, subtitle: String) {
        var info: [String: Any] = [
            MPMediaItemPropertyTitle: title,
            MPMediaItemPropertyArtist: subtitle,
            MPNowPlayingInfoPropertyPlaybackRate: isPlaying ? 1.0 : 0.0,
        ]
        if let player {
            info[MPMediaItemPropertyPlaybackDuration] = player.duration
            info[MPNowPlayingInfoPropertyElapsedPlaybackTime] = player.currentTime
        }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info
    }

    func playChime(rising: Bool) {
        let wav = Self.makeToneWav(
            freq1: rising ? 520 : 660,
            freq2: rising ? 740 : 440,
            duration: 0.14
        )
        do {
            chimePlayer = try AVAudioPlayer(data: wav)
            chimePlayer?.volume = 0.35
            chimePlayer?.play()
        } catch {
            // Non-fatal cue failure.
        }
    }

    func startRecording(autoStopOnSilence: Bool) throws {
        stopPlayback(notify: false)
        configureSessionForRecording()

        pcmLock.lock()
        pcmSamples.removeAll(keepingCapacity: true)
        pcmLock.unlock()

        autoStopEnabled = autoStopOnSilence
        speechDetected = false
        autoStopFired = false
        let now = Date()
        recordingStartedAt = now
        lastVoiceAt = now

        let input = engine.inputNode
        let hwFormat = input.outputFormat(forBus: 0)
        guard let targetFormat = AVAudioFormat(
            commonFormat: .pcmFormatInt16,
            sampleRate: 16_000,
            channels: 1,
            interleaved: true
        ) else {
            throw NSError(domain: "AudioEngine", code: 1, userInfo: [NSLocalizedDescriptionKey: "Failed to create 16kHz audio format"])
        }
        guard let converter = AVAudioConverter(from: hwFormat, to: targetFormat) else {
            throw NSError(domain: "AudioEngine", code: 2, userInfo: [NSLocalizedDescriptionKey: "Failed to create audio converter"])
        }

        input.removeTap(onBus: 0)
        input.installTap(onBus: 0, bufferSize: 2048, format: hwFormat) { [weak self] buffer, _ in
            guard let self else { return }
            let rms = Self.computeRMS(buffer)

            let ratio = targetFormat.sampleRate / hwFormat.sampleRate
            let outFrames = AVAudioFrameCount(Double(buffer.frameLength) * ratio) + 16
            if let converted = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outFrames) {
                var error: NSError?
                var consumed = false
                converter.convert(to: converted, error: &error) { _, outStatus in
                    if consumed {
                        outStatus.pointee = .noDataNow
                        return nil
                    }
                    consumed = true
                    outStatus.pointee = .haveData
                    return buffer
                }
                if error == nil, let int16Ptr = converted.int16ChannelData?[0] {
                    let byteCount = Int(converted.frameLength) * 2
                    let chunk = Data(bytes: int16Ptr, count: byteCount)
                    self.pcmLock.lock()
                    self.pcmSamples.append(chunk)
                    self.pcmLock.unlock()
                }
            }

            Task { @MainActor [weak self] in
                guard let self, self.isRecording else { return }
                self.micLevel = min(1.0, rms * 14.0)
                self.evaluateVAD(rms: rms)
            }
        }

        engine.prepare()
        try engine.start()
        isRecording = true
        playChime(rising: true)
    }

    func stopRecording() -> Data? {
        guard isRecording else { return nil }
        isRecording = false
        micLevel = 0
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        playChime(rising: false)

        pcmLock.lock()
        let pcm = pcmSamples
        pcmSamples.removeAll(keepingCapacity: false)
        pcmLock.unlock()

        guard pcm.count > 1600 else { return nil } // Ignore <50ms accidental taps.
        return Self.wrapWav(pcm: pcm, sampleRate: 16_000, channels: 1, bitsPerSample: 16)
    }

    func playAudio(data: Data) throws {
        stopPlayback(notify: false)
        configureSessionForPlayback()
        let newPlayer = try AVAudioPlayer(data: data)
        newPlayer.delegate = self
        newPlayer.prepareToPlay()
        player = newPlayer
        isPlaying = true
        newPlayer.play()
    }

    func stopPlayback(notify: Bool = false) {
        player?.stop()
        player = nil
        let wasPlaying = isPlaying
        isPlaying = false
        if notify && wasPlaying {
            onPlaybackFinished?()
        }
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor [weak self] in
            guard let self else { return }
            self.isPlaying = false
            self.player = nil
            self.onPlaybackFinished?()
        }
    }

    private func evaluateVAD(rms: Float) {
        guard autoStopEnabled, !autoStopFired else { return }
        let now = Date()
        let elapsed = now.timeIntervalSince(recordingStartedAt)

        if rms >= speechOnsetRMS {
            speechDetected = true
            lastVoiceAt = now
        }

        let timedOutSilence = speechDetected && now.timeIntervalSince(lastVoiceAt) >= silenceDuration && elapsed >= 1.2
        let timedOutNoSpeech = !speechDetected && elapsed >= noSpeechTimeout
        let timedOutMax = elapsed >= maxTurnDuration

        if timedOutSilence || timedOutNoSpeech || timedOutMax {
            autoStopFired = true
            let wav = stopRecording()
            // If nobody spoke before noSpeechTimeout, pass nil so the VM pauses cleanly.
            onAutoStopRecording?(timedOutNoSpeech ? nil : wav)
        }
    }

    private func configureRemoteCommands() {
        let center = MPRemoteCommandCenter.shared()
        center.togglePlayPauseCommand.isEnabled = true
        center.togglePlayPauseCommand.addTarget { [weak self] _ in
            Task { @MainActor in self?.onRemotePrimaryTrigger?() }
            return .success
        }
        center.playCommand.isEnabled = true
        center.playCommand.addTarget { [weak self] _ in
            Task { @MainActor in self?.onRemotePrimaryTrigger?() }
            return .success
        }
        center.pauseCommand.isEnabled = true
        center.pauseCommand.addTarget { [weak self] _ in
            Task { @MainActor in self?.onRemotePrimaryTrigger?() }
            return .success
        }
        center.nextTrackCommand.isEnabled = true
        center.nextTrackCommand.addTarget { [weak self] _ in
            Task { @MainActor in self?.onRemoteSkipTrigger?() }
            return .success
        }
    }

    @objc private func handleInterruption(_ notification: Notification) {
        guard
            let info = notification.userInfo,
            let rawType = info[AVAudioSessionInterruptionTypeKey] as? UInt,
            let type = AVAudioSession.InterruptionType(rawValue: rawType)
        else { return }
        if type == .began {
            stopPlayback(notify: false)
            if isRecording {
                _ = stopRecording()
            }
        }
    }

    private nonisolated static func computeRMS(_ buffer: AVAudioPCMBuffer) -> Float {
        guard let channel = buffer.floatChannelData?[0] else { return 0 }
        let frames = Int(buffer.frameLength)
        guard frames > 0 else { return 0 }
        var sum: Float = 0
        for i in 0..<frames {
            let s = channel[i]
            sum += s * s
        }
        return sqrt(sum / Float(frames))
    }

    private nonisolated static func wrapWav(
        pcm: Data,
        sampleRate: UInt32,
        channels: UInt16,
        bitsPerSample: UInt16
    ) -> Data {
        var header = Data()
        let byteRate = sampleRate * UInt32(channels) * UInt32(bitsPerSample / 8)
        let blockAlign = channels * (bitsPerSample / 8)
        let dataSize = UInt32(pcm.count)
        let riffSize = 36 + dataSize

        header.append(contentsOf: "RIFF".utf8)
        header.append(littleEndian: riffSize)
        header.append(contentsOf: "WAVE".utf8)
        header.append(contentsOf: "fmt ".utf8)
        header.append(littleEndian: UInt32(16))
        header.append(littleEndian: UInt16(1))
        header.append(littleEndian: channels)
        header.append(littleEndian: sampleRate)
        header.append(littleEndian: byteRate)
        header.append(littleEndian: blockAlign)
        header.append(littleEndian: bitsPerSample)
        header.append(contentsOf: "data".utf8)
        header.append(littleEndian: dataSize)
        header.append(pcm)
        return header
    }

    private nonisolated static func makeToneWav(freq1: Double, freq2: Double, duration: Double) -> Data {
        let rate = 16_000.0
        let count = Int(rate * duration)
        var pcm = Data(capacity: count * 2)
        for i in 0..<count {
            let t = Double(i) / rate
            let frac = Double(i) / Double(count)
            let freq = frac < 0.5 ? freq1 : freq2
            let env = sin(.pi * frac)
            let sample = Int16(max(-1.0, min(1.0, sin(2.0 * .pi * freq * t) * env * 0.45)) * 32767.0)
            pcm.append(littleEndian: sample)
        }
        return wrapWav(pcm: pcm, sampleRate: 16_000, channels: 1, bitsPerSample: 16)
    }
}

private extension Data {
    mutating func append<T: FixedWidthInteger>(littleEndian value: T) {
        var le = value.littleEndian
        Swift.withUnsafeBytes(of: &le) { append(contentsOf: $0) }
    }
}
