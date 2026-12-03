import SwiftUI

enum Palette {
    static let bg = Color(red: 0.082, green: 0.094, blue: 0.110)          // #15181C
    static let surface = Color(red: 0.118, green: 0.137, blue: 0.161)     // #1E2329
    static let border = Color(red: 0.184, green: 0.212, blue: 0.251)      // #2F3640
    static let ink = Color(red: 0.902, green: 0.886, blue: 0.847)         // #E6E2D8
    static let inkDim = Color(red: 0.576, green: 0.608, blue: 0.639)      // #939BA3
    static let brass = Color(red: 0.784, green: 0.635, blue: 0.322)       // #C8A252
    static let threat = Color(red: 0.769, green: 0.333, blue: 0.302)      // #C4554D
    static let progress = Color(red: 0.431, green: 0.612, blue: 0.482)    // #6E9C7B
}

struct RootView: View {
    @ObservedObject var vm: GameViewModel
    @State private var selectedTab: Int = 0
    @State private var showNewCampaign: Bool = false
    @State private var showSheetModal: Bool = false
    @State private var showNewChar: Bool = false

    var body: some View {
        TabView(selection: $selectedTab) {
            DrivingCockpitView(
                vm: vm,
                onOpenSheet: { showSheetModal = true },
                onOpenNewCampaign: { showNewCampaign = true },
                onOpenNewChar: { showNewChar = true }
            )
            .tabItem { Label("Drive", systemImage: "car.fill") }
            .tag(0)

            ChronicleView(vm: vm, onOpenSheet: { showSheetModal = true })
                .tabItem { Label("Chronicle", systemImage: "book.pages") }
                .tag(1)

            SettingsView(vm: vm, onOpenNewCampaign: { showNewCampaign = true })
                .tabItem { Label("Settings", systemImage: "slider.horizontal.3") }
                .tag(2)
        }
        .tint(Palette.brass)
        .task {
            await vm.bootstrap()
        }
        .sheet(isPresented: $showNewCampaign) {
            NewCampaignSheet(vm: vm)
        }
        .sheet(isPresented: $showSheetModal) {
            ReferenceSheetView(vm: vm)
        }
        .sheet(isPresented: $showNewChar) {
            NewCharSheet(vm: vm)
        }
    }
}

// MARK: - Driving Cockpit

private struct DrivingCockpitView: View {
    @ObservedObject var vm: GameViewModel
    let onOpenSheet: () -> Void
    let onOpenNewCampaign: () -> Void
    let onOpenNewChar: () -> Void

    var body: some View {
        ZStack {
            Palette.bg.ignoresSafeArea()

            VStack(spacing: 14) {
                headerBar

                if let st = vm.state {
                    visibleClocksRow(st.clocks.filter(\.visible))

                    // Glanceable latest turn & roll slip
                    ScrollView {
                        VStack(alignment: .leading, spacing: 10) {
                            if !vm.lastTraces.isEmpty {
                                ForEach(vm.lastTraces) { trace in
                                    TraceSlipView(trace: trace)
                                }
                            }
                            if let lastDM = st.messages.last(where: { $0.role == "assistant" }) {
                                Text(lastDM.content)
                                    .font(.system(.body, design: .serif))
                                    .foregroundStyle(Palette.ink)
                                    .lineSpacing(5)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                            }
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 6)
                    }
                    .frame(maxHeight: .infinity)

                    if let err = vm.errorMessage {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(Palette.threat)
                            .padding(.horizontal, 18)
                    }

                    if !st.character.alive {
                        Button(action: onOpenNewChar) {
                            Text("Roll new character")
                                .font(.headline)
                                .foregroundStyle(Palette.bg)
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 16)
                                .background(Palette.brass, in: RoundedRectangle(cornerRadius: 14))
                        }
                        .padding(.horizontal, 18)
                    } else {
                        giantTalkButton
                    }

                    drivingControlsBar
                } else {
                    Spacer()
                    VStack(spacing: 14) {
                        Text(vm.isConnected ? "No active campaign" : "Not connected to server")
                            .font(.system(.title3, design: .serif, weight: .semibold))
                            .foregroundStyle(Palette.ink)
                        if let err = vm.errorMessage {
                            Text(err)
                                .font(.footnote)
                                .foregroundStyle(Palette.inkDim)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal, 28)
                        }
                        HStack(spacing: 12) {
                            Button("Retry") {
                                Task { await vm.bootstrap() }
                            }
                            .buttonStyle(.bordered)
                            .tint(Palette.ink)

                            if vm.isConnected {
                                Button("New campaign", action: onOpenNewCampaign)
                                    .buttonStyle(.borderedProminent)
                                    .tint(Palette.brass)
                                    .foregroundStyle(Palette.bg)
                            }
                        }
                    }
                    Spacer()
                }
            }
            .padding(.top, 8)
            .padding(.bottom, 12)
        }
    }

    private var headerBar: some View {
        HStack(alignment: .center) {
            VStack(alignment: .leading, spacing: 2) {
                Text(vm.state?.campaign.settingTitle ?? "Solo DM")
                    .font(.system(.title3, design: .serif, weight: .semibold))
                    .foregroundStyle(Palette.ink)
                    .lineLimit(1)
                if let st = vm.state {
                    Text("\(st.character.location)  •  Day \(st.campaign.day), \(st.campaign.phase)")
                        .font(.caption)
                        .foregroundStyle(Palette.inkDim)
                        .lineLimit(1)
                }
            }
            Spacer()
            if let ch = vm.state?.character {
                HStack(spacing: 8) {
                    vitalBadge("W", "\(ch.wounds)/\(ch.maxWounds)", alert: ch.wounds >= 2)
                    vitalBadge("S", "\(ch.supply)/\(ch.maxSupply)", alert: ch.supply <= 1)
                    Button(action: onOpenSheet) {
                        Image(systemName: "doc.text")
                            .font(.subheadline)
                            .foregroundStyle(Palette.ink)
                            .frame(width: 34, height: 34)
                            .background(Palette.surface, in: RoundedRectangle(cornerRadius: 9))
                            .overlay(RoundedRectangle(cornerRadius: 9).stroke(Palette.border, lineWidth: 1))
                    }
                }
            }
        }
        .padding(.horizontal, 18)
    }

    private func vitalBadge(_ label: String, _ value: String, alert: Bool) -> some View {
        HStack(spacing: 3) {
            Text(label)
                .foregroundStyle(Palette.inkDim)
            Text(value)
                .fontWeight(.semibold)
                .monospacedDigit()
                .foregroundStyle(alert ? Palette.threat : Palette.ink)
        }
        .font(.caption)
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .background(Palette.surface, in: RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(alert ? Palette.threat : Palette.border, lineWidth: 1))
    }

    @ViewBuilder
    private func visibleClocksRow(_ clocks: [ClockState]) -> some View {
        if !clocks.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 10) {
                    ForEach(clocks) { clock in
                        Button(action: onOpenSheet) {
                            HStack(spacing: 7) {
                                Text(clock.name)
                                    .font(.caption)
                                    .foregroundStyle(Palette.ink)
                                ClockSegmentsView(clock: clock)
                            }
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(Palette.surface, in: RoundedRectangle(cornerRadius: 8))
                            .overlay(
                                RoundedRectangle(cornerRadius: 8)
                                    .stroke(
                                        clock.kind == "threat" && clock.filled >= clock.segments - 1
                                            ? Palette.threat
                                            : Palette.border,
                                        lineWidth: 1
                                    )
                            )
                        }
                    }
                }
                .padding(.horizontal, 18)
            }
        }
    }

    private var giantTalkButton: some View {
        Button(action: { vm.handlePrimaryAction() }) {
            ZStack {
                RoundedRectangle(cornerRadius: 24)
                    .fill(buttonBackground)
                    .overlay(
                        RoundedRectangle(cornerRadius: 24)
                            .stroke(buttonBorder, lineWidth: 2)
                    )

                VStack(spacing: 12) {
                    ZStack {
                        if vm.phase == .listening {
                            Circle()
                                .fill(Palette.threat.opacity(0.28))
                                .frame(
                                    width: 82 + CGFloat(vm.audio.micLevel) * 44,
                                    height: 82 + CGFloat(vm.audio.micLevel) * 44
                                )
                                .animation(.easeOut(duration: 0.08), value: vm.audio.micLevel)
                        }
                        Image(systemName: buttonIcon)
                            .font(.system(size: 38, weight: .medium))
                            .foregroundStyle(buttonForeground)
                    }
                    .frame(height: 88)

                    Text(buttonTitle)
                        .font(.title3.weight(.semibold))
                        .foregroundStyle(buttonForeground)

                    Text(buttonSubtitle)
                        .font(.caption)
                        .foregroundStyle(buttonSubtitleColor)
                        .multilineTextAlignment(.center)
                }
                .padding(20)
            }
            .frame(maxWidth: .infinity)
            .frame(height: 220)
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 18)
    }

    private var drivingControlsBar: some View {
        HStack(spacing: 10) {
            Button {
                vm.handsFreeLoop.toggle()
            } label: {
                Label(
                    vm.handsFreeLoop ? "Hands-free on" : "Hands-free off",
                    systemImage: vm.handsFreeLoop ? "infinity" : "hand.tap"
                )
                .font(.footnote.weight(.medium))
                .foregroundStyle(vm.handsFreeLoop ? Palette.brass : Palette.inkDim)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 11)
                .background(Palette.surface, in: RoundedRectangle(cornerRadius: 11))
                .overlay(
                    RoundedRectangle(cornerRadius: 11)
                        .stroke(vm.handsFreeLoop ? Palette.brass : Palette.border, lineWidth: 1)
                )
            }

            Button {
                if vm.phase == .speaking {
                    vm.stopSpeaking()
                } else {
                    vm.repeatLast()
                }
            } label: {
                Label(
                    vm.phase == .speaking ? "Mute" : "Repeat",
                    systemImage: vm.phase == .speaking ? "speaker.slash" : "arrow.counterclockwise"
                )
                .font(.footnote.weight(.medium))
                .foregroundStyle(Palette.ink)
                .padding(.horizontal, 16)
                .padding(.vertical, 11)
                .background(Palette.surface, in: RoundedRectangle(cornerRadius: 11))
                .overlay(RoundedRectangle(cornerRadius: 11).stroke(Palette.border, lineWidth: 1))
            }
        }
        .padding(.horizontal, 18)
    }

    private var buttonBackground: Color {
        switch vm.phase {
        case .listening: return Palette.threat.opacity(0.22)
        case .speaking: return Palette.brass.opacity(0.14)
        default: return Palette.surface
        }
    }

    private var buttonBorder: Color {
        switch vm.phase {
        case .listening: return Palette.threat
        case .speaking: return Palette.brass
        default: return Palette.border
        }
    }

    private var buttonForeground: Color {
        switch vm.phase {
        case .listening: return Palette.threat
        case .speaking: return Palette.brass
        default: return Palette.ink
        }
    }

    private var buttonSubtitleColor: Color {
        vm.phase == .listening ? Palette.ink : Palette.inkDim
    }

    private var buttonIcon: String {
        switch vm.phase {
        case .idle: return "mic.fill"
        case .listening: return "waveform"
        case .transcribing, .thinking: return "ellipsis"
        case .speaking: return "speaker.wave.2.fill"
        }
    }

    private var buttonTitle: String {
        switch vm.phase {
        case .idle: return "Tap to speak"
        case .listening: return "Listening…"
        case .transcribing: return "Transcribing…"
        case .thinking: return "DM is rolling…"
        case .speaking: return "DM is speaking"
        }
    }

    private var buttonSubtitle: String {
        switch vm.phase {
        case .idle:
            return "Or press steering-wheel Play/Pause"
        case .listening:
            return vm.handsFreeLoop ? "Pause to send automatically, or tap now" : "Tap again to send"
        case .transcribing:
            return "Sending audio to local Whisper"
        case .thinking:
            return vm.lastTranscript.isEmpty ? "Resolving dice & clocks" : "“\(vm.lastTranscript)”"
        case .speaking:
            return "Tap or press Play/Pause to interrupt & speak"
        }
    }
}

// MARK: - Chronicle View (parked / reading / typing)

private struct ChronicleView: View {
    @ObservedObject var vm: GameViewModel
    let onOpenSheet: () -> Void
    @State private var draft: String = ""

    var body: some View {
        NavigationStack {
            ZStack {
                Palette.bg.ignoresSafeArea()
                VStack(spacing: 0) {
                    ScrollViewReader { proxy in
                        ScrollView {
                            LazyVStack(alignment: .leading, spacing: 18) {
                                ForEach(vm.state?.messages ?? []) { msg in
                                    if msg.role == "user" {
                                        Text(msg.content)
                                            .font(.subheadline)
                                            .foregroundStyle(Palette.ink)
                                            .padding(11)
                                            .frame(maxWidth: .infinity, alignment: .leading)
                                            .background(Palette.surface, in: RoundedRectangle(cornerRadius: 10))
                                            .overlay(
                                                Rectangle()
                                                    .fill(Palette.brass)
                                                    .frame(width: 3),
                                                alignment: .leading
                                            )
                                            .id(msg.id)
                                    } else {
                                        Text(msg.content)
                                            .font(.system(.body, design: .serif))
                                            .foregroundStyle(Palette.ink)
                                            .lineSpacing(5)
                                            .frame(maxWidth: .infinity, alignment: .leading)
                                            .id(msg.id)
                                    }
                                }
                            }
                            .padding(18)
                        }
                        .onChange(of: vm.state?.messages.count) { _, _ in
                            if let lastID = vm.state?.messages.last?.id {
                                withAnimation { proxy.scrollTo(lastID, anchor: .bottom) }
                            }
                        }
                    }

                    HStack(spacing: 8) {
                        TextField("What do you do?", text: $draft, axis: .vertical)
                            .lineLimit(1...4)
                            .padding(10)
                            .background(Palette.bg, in: RoundedRectangle(cornerRadius: 10))
                            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Palette.border, lineWidth: 1))
                            .foregroundStyle(Palette.ink)

                        Button {
                            let text = draft
                            draft = ""
                            vm.submitTypedTurn(text)
                        } label: {
                            Image(systemName: "arrow.up")
                                .fontWeight(.semibold)
                                .foregroundStyle(Palette.bg)
                                .frame(width: 40, height: 40)
                                .background(Palette.brass, in: RoundedRectangle(cornerRadius: 10))
                        }
                        .disabled(draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || vm.phase != .idle)
                    }
                    .padding(12)
                    .background(Palette.surface)
                }
            }
            .navigationTitle(vm.state?.campaign.settingTitle ?? "Chronicle")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Sheet", action: onOpenSheet)
                        .foregroundStyle(Palette.brass)
                }
            }
        }
    }
}

// MARK: - Settings View

private struct SettingsView: View {
    @ObservedObject var vm: GameViewModel
    let onOpenNewCampaign: () -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section("Server") {
                    TextField("http://192.168.1.199:8765", text: $vm.serverURL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                    Button("Reconnect & refresh") {
                        Task { await vm.bootstrap() }
                    }
                    if let cfg = vm.config {
                        LabeledContent("Whisper STT", value: cfg.voice.sttAvailable ? "Online" : "Offline")
                        LabeledContent("Kokoro TTS", value: cfg.voice.ttsAvailable ? "Online" : "Offline")
                    }
                }

                Section("Campaign") {
                    if let campaigns = vm.config?.campaigns, !campaigns.isEmpty {
                        ForEach(campaigns) { camp in
                            Button {
                                Task { await vm.loadCampaign(camp.name) }
                            } label: {
                                HStack {
                                    VStack(alignment: .leading) {
                                        Text("\(camp.name) — \(camp.settingTitle)")
                                            .foregroundStyle(Palette.ink)
                                        Text("\(camp.charName) at \(camp.location), Day \(camp.day)")
                                            .font(.caption)
                                            .foregroundStyle(Palette.inkDim)
                                    }
                                    Spacer()
                                    if camp.name == vm.selectedCampaign {
                                        Image(systemName: "checkmark")
                                            .foregroundStyle(Palette.brass)
                                    }
                                }
                            }
                        }
                    }
                    Button("New campaign…", action: onOpenNewCampaign)
                        .foregroundStyle(Palette.brass)
                }

                Section("Driving & Voice") {
                    Toggle("Hands-free auto-listen loop", isOn: $vm.handsFreeLoop)
                    Toggle("Read dice & clocks aloud", isOn: $vm.speakTraces)
                    if let voices = vm.config?.voice.voices, !voices.isEmpty {
                        Picker("Narrator voice", selection: $vm.selectedVoice) {
                            ForEach(voices, id: \.self) { voice in
                                Text(voice).tag(voice)
                            }
                        }
                    }
                    TextField("LLM model slug", text: $vm.selectedModel)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                }
            }
            .scrollContentBackground(.hidden)
            .background(Palette.bg)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
        }
    }
}

// MARK: - Reference Sheet, New Campaign, Respawn Sheets

private struct ReferenceSheetView: View {
    @ObservedObject var vm: GameViewModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                if let st = vm.state {
                    Section("Character") {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(st.character.name).font(.headline)
                            Text(st.character.background).font(.caption).foregroundStyle(Palette.inkDim)
                            HStack(spacing: 14) {
                                Text("Grit \(fmt(st.character.stats.grit))")
                                Text("Cunning \(fmt(st.character.stats.cunning))")
                                Text("Nerve \(fmt(st.character.stats.nerve))")
                                Text("Wit \(fmt(st.character.stats.wit))")
                            }
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(Palette.brass)
                            Text("Wounds: \(st.character.wounds)/\(st.character.maxWounds) (\(st.character.woundLabel))  •  Supply: \(st.character.supply)/\(st.character.maxSupply)")
                                .font(.caption)
                        }
                        if !st.character.inventory.isEmpty {
                            Text("Gear: \(st.character.inventory.joined(separator: ", "))")
                                .font(.footnote)
                        }
                        if !st.character.conditions.isEmpty {
                            Text("Conditions: \(st.character.conditions.joined(separator: ", "))")
                                .font(.footnote)
                                .foregroundStyle(Palette.threat)
                        }
                    }

                    Section("Clocks") {
                        let visible = st.clocks.filter(\.visible)
                        if visible.isEmpty {
                            Text("No visible clocks").foregroundStyle(Palette.inkDim)
                        } else {
                            ForEach(visible) { clock in
                                VStack(alignment: .leading, spacing: 5) {
                                    HStack {
                                        Text(clock.name).font(.subheadline.weight(.semibold))
                                        Spacer()
                                        Text("\(clock.filled)/\(clock.segments)")
                                            .font(.caption.monospacedDigit())
                                            .foregroundStyle(Palette.inkDim)
                                    }
                                    ClockSegmentsView(clock: clock)
                                    if !clock.description.isEmpty {
                                        Text(clock.description).font(.caption).foregroundStyle(Palette.inkDim)
                                    }
                                }
                            }
                        }
                    }

                    Section("Visited Places") {
                        ForEach(st.places) { place in
                            VStack(alignment: .leading, spacing: 3) {
                                Text(place.name).font(.subheadline.weight(.semibold))
                                if !place.connections.isEmpty {
                                    Text("Exits: \(place.connections.joined(separator: ", "))")
                                        .font(.caption)
                                        .foregroundStyle(Palette.inkDim)
                                }
                                if !place.notes.isEmpty {
                                    Text(place.notes).font(.caption).foregroundStyle(Palette.brass)
                                }
                            }
                        }
                    }

                    if !st.npcs.isEmpty {
                        Section("People & Factions") {
                            ForEach(st.npcs) { npc in
                                VStack(alignment: .leading, spacing: 3) {
                                    HStack {
                                        Text(npc.name).font(.subheadline.weight(.semibold))
                                        Spacer()
                                        Text(npc.disposition).font(.caption).foregroundStyle(Palette.inkDim)
                                    }
                                    Text("\(npc.location) — \(npc.description)")
                                        .font(.caption)
                                        .foregroundStyle(Palette.inkDim)
                                }
                            }
                        }
                    }
                }
            }
            .navigationTitle("Field Sheet")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Done") { dismiss() }
                }
            }
        }
    }

    private func fmt(_ n: Int) -> String { n >= 0 ? "+\(n)" : "\(n)" }
}

private struct NewCampaignSheet: View {
    @ObservedObject var vm: GameViewModel
    @Environment(\.dismiss) private var dismiss

    @State private var selectedSlug: String = "frontier-osr"
    @State private var campaignName: String = "drive-1"
    @State private var charName: String = ""
    @State private var charBackground: String = ""
    @State private var creating: Bool = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Setting") {
                    ForEach(vm.config?.settings ?? []) { setting in
                        Button {
                            selectedSlug = setting.slug
                            campaignName = "\(setting.slug)-\(Int.random(in: 10...99))"
                            charName = setting.defaultName
                            charBackground = setting.defaultBackground
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(setting.title).font(.headline).foregroundStyle(Palette.ink)
                                    Text(setting.tagline).font(.caption).foregroundStyle(Palette.inkDim)
                                }
                                Spacer()
                                if selectedSlug == setting.slug {
                                    Image(systemName: "checkmark.circle.fill").foregroundStyle(Palette.brass)
                                }
                            }
                        }
                    }
                }
                Section("Details") {
                    TextField("Campaign name", text: $campaignName)
                        .textInputAutocapitalization(.never)
                    TextField("Character name", text: $charName)
                    TextField("Background", text: $charBackground)
                }
            }
            .navigationTitle("New Campaign")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(creating ? "Starting…" : "Start") {
                        creating = true
                        Task {
                            let ok = await vm.createCampaign(
                                campaign: campaignName,
                                setting: selectedSlug,
                                charName: charName,
                                charBackground: charBackground
                            )
                            creating = false
                            if ok { dismiss() }
                        }
                    }
                    .disabled(creating || campaignName.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .onAppear {
                if let first = vm.config?.settings.first {
                    selectedSlug = first.slug
                    campaignName = "\(first.slug)-\(Int.random(in: 10...99))"
                    charName = first.defaultName
                    charBackground = first.defaultBackground
                }
            }
        }
    }
}

private struct NewCharSheet: View {
    @ObservedObject var vm: GameViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var name: String = ""
    @State private var background: String = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("Two days pass. The world, clocks, and your previous character's bones stay where they fell.")
                        .font(.footnote)
                        .foregroundStyle(Palette.inkDim)
                }
                Section("New character") {
                    TextField("Name (optional)", text: $name)
                    TextField("Background (optional)", text: $background)
                }
            }
            .navigationTitle("New Character")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Enter world") {
                        dismiss()
                        Task { await vm.respawnCharacter(charName: name, charBackground: background) }
                    }
                }
            }
        }
    }
}

// MARK: - Small Reusable Views

private struct ClockSegmentsView: View {
    let clock: ClockState

    var body: some View {
        HStack(spacing: 3) {
            ForEach(0..<clock.segments, id: \.self) { idx in
                RoundedRectangle(cornerRadius: 2)
                    .fill(idx < clock.filled ? (clock.kind == "threat" ? Palette.threat : Palette.progress) : Palette.border)
                    .frame(width: 8, height: 11)
            }
        }
    }
}

private struct TraceSlipView: View {
    let trace: TraceItem

    var body: some View {
        Text(trace.text)
            .font(.caption.monospacedDigit())
            .foregroundStyle(Palette.ink)
            .padding(.horizontal, 10)
            .padding(.vertical, 7)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Palette.surface, in: RoundedRectangle(cornerRadius: 8))
            .overlay(
                Rectangle()
                    .fill(accent)
                    .frame(width: 3),
                alignment: .leading
            )
            .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    private var accent: Color {
        switch trace.kind {
        case "roll": return Palette.brass
        case "clock_full", "death": return Palette.threat
        case "clock": return Palette.progress
        default: return Palette.inkDim
        }
    }
}
