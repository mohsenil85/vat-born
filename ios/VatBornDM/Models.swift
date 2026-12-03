import Foundation

struct ConfigResponse: Codable {
    let model: String
    let settings: [SettingSummary]
    let campaigns: [CampaignSummary]
    let voice: VoiceStatus
}

struct SettingSummary: Codable, Identifiable, Hashable {
    let slug: String
    let title: String
    let tagline: String
    let defaultName: String
    let defaultBackground: String

    var id: String { slug }

    enum CodingKeys: String, CodingKey {
        case slug, title, tagline
        case defaultName = "default_name"
        case defaultBackground = "default_background"
    }
}

struct CampaignSummary: Codable, Identifiable, Hashable {
    let name: String
    let settingSlug: String
    let settingTitle: String
    let charName: String
    let location: String
    let alive: Bool
    let day: Int
    let phase: String

    var id: String { name }

    enum CodingKeys: String, CodingKey {
        case name, location, alive, day, phase
        case settingSlug = "setting_slug"
        case settingTitle = "setting_title"
        case charName = "char_name"
    }
}

struct VoiceStatus: Codable {
    let sttAvailable: Bool
    let ttsAvailable: Bool
    let defaultVoice: String
    let voices: [String]
    let ttsBackend: String

    enum CodingKeys: String, CodingKey {
        case voices
        case sttAvailable = "stt_available"
        case ttsAvailable = "tts_available"
        case defaultVoice = "default_voice"
        case ttsBackend = "tts_backend"
    }
}

struct CampaignState: Codable {
    let campaign: CampaignMeta
    let character: CharacterState
    let clocks: [ClockState]
    let places: [PlaceState]
    let npcs: [NpcState]
    let graves: [GraveState]
    let events: [EventItem]
    let messages: [ChatEntry]
}

struct CampaignMeta: Codable {
    let name: String
    let settingSlug: String
    let settingTitle: String
    let day: Int
    let phase: String

    enum CodingKeys: String, CodingKey {
        case name, day, phase
        case settingSlug = "setting_slug"
        case settingTitle = "setting_title"
    }
}

struct CharacterStats: Codable {
    let grit: Int
    let cunning: Int
    let nerve: Int
    let wit: Int
}

struct CharacterState: Codable {
    let id: Int
    let name: String
    let background: String
    let location: String
    let stats: CharacterStats
    let wounds: Int
    let maxWounds: Int
    let woundLabel: String
    let supply: Int
    let maxSupply: Int
    let inventory: [String]
    let conditions: [String]
    let alive: Bool
    let causeOfDeath: String

    enum CodingKeys: String, CodingKey {
        case id, name, background, location, stats, wounds, supply, inventory, conditions, alive
        case maxWounds = "max_wounds"
        case woundLabel = "wound_label"
        case maxSupply = "max_supply"
        case causeOfDeath = "cause_of_death"
    }
}

struct ClockState: Codable, Identifiable {
    let name: String
    let kind: String
    let filled: Int
    let segments: Int
    let visible: Bool
    let description: String
    let isFull: Bool

    var id: String { name }

    enum CodingKeys: String, CodingKey {
        case name, kind, filled, segments, visible, description
        case isFull = "is_full"
    }
}

struct PlaceState: Codable, Identifiable {
    let name: String
    let description: String
    let connections: [String]
    let notes: String

    var id: String { name }
}

struct NpcState: Codable, Identifiable {
    let name: String
    let location: String
    let disposition: String
    let description: String
    let goals: String

    var id: String { name }
}

struct GraveState: Codable, Identifiable {
    let characterName: String
    let location: String
    let causeOfDeath: String
    let day: Int
    let gear: [String]

    var id: String { "\(characterName)-\(day)-\(location)" }

    enum CodingKeys: String, CodingKey {
        case location, day, gear
        case characterName = "character_name"
        case causeOfDeath = "cause_of_death"
    }
}

struct EventItem: Codable, Identifiable {
    let id: Int
    let day: Int
    let phase: String
    let kind: String
    let summary: String
}

struct ChatEntry: Codable, Identifiable {
    let id: Int
    let role: String
    let content: String
}

struct TraceItem: Codable, Identifiable {
    let kind: String
    let text: String

    var id: String { "\(kind):\(text)" }
}

struct TurnResponse: Codable {
    let reply: String
    let spokenText: String
    let traces: [TraceItem]
    let state: CampaignState

    enum CodingKeys: String, CodingKey {
        case reply, traces, state
        case spokenText = "spoken_text"
    }
}

struct CreateCampaignResponse: Codable {
    let campaign: String
    let reply: String
    let spokenText: String
    let traces: [TraceItem]
    let state: CampaignState

    enum CodingKeys: String, CodingKey {
        case campaign, reply, traces, state
        case spokenText = "spoken_text"
    }
}

struct SttResponse: Codable {
    let text: String
}

struct APIErrorPayload: Codable {
    let detail: String
}
