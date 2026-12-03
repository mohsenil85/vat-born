import Foundation
import SwiftUI

enum TurnPhase: Equatable {
    case idle
    case listening
    case transcribing
    case thinking
    case speaking

    var label: String {
        switch self {
        case .idle: return "Ready"
        case .listening: return "Listening…"
        case .transcribing: return "Transcribing…"
        case .thinking: return "DM is rolling…"
        case .speaking: return "DM speaking"
        }
    }
}

@MainActor
final class GameViewModel: ObservableObject {
    @AppStorage("vb_server_url") var serverURL: String = "http://192.168.1.199:8765"
    @AppStorage("vb_campaign") var selectedCampaign: String = ""
    @AppStorage("vb_voice") var selectedVoice: String = "bm_george"
    @AppStorage("vb_model") var selectedModel: String = ""
    @AppStorage("vb_hands_free") var handsFreeLoop: Bool = true
    @AppStorage("vb_speak_traces") var speakTraces: Bool = true

    @Published var config: ConfigResponse?
    @Published var state: CampaignState?
    @Published var phase: TurnPhase = .idle
    @Published var lastTraces: [TraceItem] = []
    @Published var lastSpokenText: String = ""
    @Published var lastTranscript: String = ""
    @Published var errorMessage: String?
    @Published var isConnected: Bool = false

    let audio = AudioEngine()

    private var activeTask: Task<Void, Never>?

    init() {
        audio.onAutoStopRecording = { [weak self] wavData in
            Task { @MainActor in
                await self?.finishRecording(wavData: wavData)
            }
        }
        audio.onPlaybackFinished = { [weak self] in
            Task { @MainActor in
                self?.handlePlaybackFinished()
            }
        }
        audio.onRemotePrimaryTrigger = { [weak self] in
            Task { @MainActor in
                self?.handlePrimaryAction()
            }
        }
        audio.onRemoteSkipTrigger = { [weak self] in
            Task { @MainActor in
                self?.stopSpeaking()
            }
        }
    }

    private var client: APIClient {
        APIClient(baseURLString: serverURL)
    }

    func bootstrap() async {
        errorMessage = nil
        do {
            let cfg = try await client.fetchConfig()
            config = cfg
            isConnected = true
            if selectedVoice.isEmpty { selectedVoice = cfg.voice.defaultVoice }
            if selectedModel.isEmpty { selectedModel = cfg.model }
            if !selectedCampaign.isEmpty, cfg.campaigns.contains(where: { $0.name == selectedCampaign }) {
                await loadCampaign(selectedCampaign)
            } else if let first = cfg.campaigns.first {
                await loadCampaign(first.name)
            }
        } catch {
            isConnected = false
            errorMessage = error.localizedDescription
        }
    }

    func loadCampaign(_ name: String) async {
        errorMessage = nil
        do {
            let loaded = try await client.fetchCampaign(name: name)
            selectedCampaign = name
            state = loaded
            lastTraces = []
            lastSpokenText = loaded.messages.last(where: { $0.role == "assistant" })?.content ?? ""
            refreshNowPlaying()
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    func createCampaign(campaign: String, setting: String, charName: String, charBackground: String) async -> Bool {
        errorMessage = nil
        phase = .thinking
        do {
            let res = try await client.createCampaign(
                campaign: campaign,
                setting: setting,
                charName: charName,
                charBackground: charBackground,
                model: selectedModel.isEmpty ? nil : selectedModel
            )
            selectedCampaign = res.campaign
            state = res.state
            lastTraces = res.traces
            lastSpokenText = speakTraces ? res.spokenText : res.reply
            config = try? await client.fetchConfig()
            refreshNowPlaying()
            await speak(text: lastSpokenText)
            return true
        } catch {
            phase = .idle
            errorMessage = error.localizedDescription
            return false
        }
    }

    func respawnCharacter(charName: String, charBackground: String) async {
        guard !selectedCampaign.isEmpty else { return }
        errorMessage = nil
        phase = .thinking
        do {
            let res = try await client.createNewCharacter(
                campaign: selectedCampaign,
                charName: charName,
                charBackground: charBackground,
                model: selectedModel.isEmpty ? nil : selectedModel
            )
            state = res.state
            lastTraces = res.traces
            lastSpokenText = speakTraces ? res.spokenText : res.reply
            refreshNowPlaying()
            await speak(text: lastSpokenText)
        } catch {
            phase = .idle
            errorMessage = error.localizedDescription
        }
    }

    /// Primary button & steering-wheel Play/Pause handler:
    /// - If DM is speaking -> barge in (stop audio and open mic immediately)
    /// - If listening -> finish recording and submit now
    /// - If idle -> start listening
    func handlePrimaryAction() {
        switch phase {
        case .idle:
            startListening()
        case .speaking:
            audio.stopPlayback(notify: false)
            startListening()
        case .listening:
            let wav = audio.stopRecording()
            activeTask = Task { [weak self] in
                await self?.finishRecording(wavData: wav)
            }
        case .transcribing, .thinking:
            // Cancel in-flight request if user insists.
            activeTask?.cancel()
            phase = .idle
        }
    }

    func stopSpeaking() {
        audio.stopPlayback(notify: false)
        if phase == .speaking {
            phase = .idle
        }
        refreshNowPlaying()
    }

    func repeatLast() {
        guard !lastSpokenText.isEmpty else { return }
        activeTask?.cancel()
        activeTask = Task { [weak self] in
            guard let self else { return }
            await self.speak(text: self.lastSpokenText)
        }
    }

    func startListening() {
        guard let state, state.character.alive else {
            errorMessage = state == nil ? "Select or start a campaign first." : "Your character is dead. Roll a new one."
            return
        }
        errorMessage = nil
        activeTask?.cancel()
        activeTask = Task { [weak self] in
            guard let self else { return }
            let granted = await self.audio.requestMicPermission()
            guard granted else {
                self.errorMessage = "Microphone permission denied. Enable it in iOS Settings."
                return
            }
            do {
                try self.audio.startRecording(autoStopOnSilence: self.handsFreeLoop)
                self.phase = .listening
                self.refreshNowPlaying()
            } catch {
                self.phase = .idle
                self.errorMessage = error.localizedDescription
            }
        }
    }

    func submitTypedTurn(_ text: String) {
        let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty, !selectedCampaign.isEmpty else { return }
        audio.stopPlayback(notify: false)
        activeTask?.cancel()
        activeTask = Task { [weak self] in
            await self?.runTurn(text: clean, autoSpeak: true)
        }
    }

    private func finishRecording(wavData: Data?) async {
        guard let wavData else {
            phase = .idle
            return
        }
        phase = .transcribing
        errorMessage = nil
        do {
            let transcript = try await client.transcribe(wavData: wavData)
            let clean = transcript.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !clean.isEmpty else {
                phase = .idle
                errorMessage = "Didn't catch any speech."
                return
            }
            lastTranscript = clean
            await runTurn(text: clean, autoSpeak: true)
        } catch {
            phase = .idle
            errorMessage = error.localizedDescription
        }
    }

    private func runTurn(text: String, autoSpeak: Bool) async {
        guard !selectedCampaign.isEmpty else {
            phase = .idle
            return
        }
        phase = .thinking
        errorMessage = nil
        do {
            let res = try await client.sendTurn(
                campaign: selectedCampaign,
                text: text,
                model: selectedModel.isEmpty ? nil : selectedModel
            )
            state = res.state
            lastTraces = res.traces
            lastSpokenText = speakTraces ? res.spokenText : res.reply
            refreshNowPlaying()
            if autoSpeak && !lastSpokenText.isEmpty {
                await speak(text: lastSpokenText)
            } else {
                phase = .idle
            }
        } catch {
            phase = .idle
            errorMessage = error.localizedDescription
        }
    }

    private func speak(text: String) async {
        phase = .speaking
        refreshNowPlaying()
        do {
            let wav = try await client.synthesize(
                text: text,
                voice: selectedVoice.isEmpty ? nil : selectedVoice
            )
            try audio.playAudio(data: wav)
            refreshNowPlaying()
        } catch {
            phase = .idle
            errorMessage = "TTS error: \(error.localizedDescription)"
        }
    }

    private func handlePlaybackFinished() {
        phase = .idle
        refreshNowPlaying()
        if handsFreeLoop, let state, state.character.alive {
            // Brief beat so car Bluetooth switches cleanly from A2DP playback to HFP mic.
            activeTask = Task { [weak self] in
                try? await Task.sleep(for: .milliseconds(450))
                guard !Task.isCancelled else { return }
                self?.startListening()
            }
        }
    }

    private func refreshNowPlaying() {
        guard let st = state else {
            audio.updateNowPlaying(title: "Solo DM", subtitle: phase.label)
            return
        }
        let sub = "\(st.character.location) • Wounds \(st.character.wounds)/\(st.character.maxWounds) • Supply \(st.character.supply)/\(st.character.maxSupply)"
        audio.updateNowPlaying(title: st.campaign.settingTitle, subtitle: sub)
    }
}
