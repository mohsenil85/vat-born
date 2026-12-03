import Foundation

enum APIClientError: LocalizedError {
    case invalidURL
    case server(String)
    case emptyAudio

    var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "Invalid server URL. Check Settings."
        case .server(let msg):
            return msg
        case .emptyAudio:
            return "No audio recorded."
        }
    }
}

struct APIClient {
    let baseURLString: String

    private var session: URLSession {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 60
        cfg.timeoutIntervalForResource = 120
        return URLSession(configuration: cfg)
    }

    private func endpoint(_ path: String) throws -> URL {
        let trimmed = baseURLString.trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: trimmed + path) else {
            throw APIClientError.invalidURL
        }
        return url
    }

    private func validate(_ data: Data, _ response: URLResponse) throws {
        guard let http = response as? HTTPURLResponse else { return }
        guard (200..<300).contains(http.statusCode) else {
            if let decoded = try? JSONDecoder().decode(APIErrorPayload.self, from: data) {
                throw APIClientError.server(decoded.detail)
            }
            throw APIClientError.server("Server returned HTTP \(http.statusCode)")
        }
    }

    func fetchConfig() async throws -> ConfigResponse {
        let url = try endpoint("/api/config")
        let (data, resp) = try await session.data(from: url)
        try validate(data, resp)
        return try JSONDecoder().decode(ConfigResponse.self, from: data)
    }

    func fetchCampaign(name: String) async throws -> CampaignState {
        let encoded = name.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? name
        let url = try endpoint("/api/campaigns/\(encoded)")
        let (data, resp) = try await session.data(from: url)
        try validate(data, resp)
        return try JSONDecoder().decode(CampaignState.self, from: data)
    }

    func createCampaign(
        campaign: String,
        setting: String,
        charName: String,
        charBackground: String,
        model: String?
    ) async throws -> CreateCampaignResponse {
        let url = try endpoint("/api/campaigns")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: Any] = [
            "campaign": campaign,
            "setting": setting,
            "char_name": charName,
            "char_background": charBackground,
        ]
        if let model, !model.isEmpty { body["model"] = model }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, resp) = try await session.data(for: req)
        try validate(data, resp)
        return try JSONDecoder().decode(CreateCampaignResponse.self, from: data)
    }

    func sendTurn(campaign: String, text: String, model: String?) async throws -> TurnResponse {
        let encoded = campaign.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? campaign
        let url = try endpoint("/api/campaigns/\(encoded)/turn")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: Any] = ["text": text]
        if let model, !model.isEmpty { body["model"] = model }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, resp) = try await session.data(for: req)
        try validate(data, resp)
        return try JSONDecoder().decode(TurnResponse.self, from: data)
    }

    func createNewCharacter(
        campaign: String,
        charName: String,
        charBackground: String,
        model: String?
    ) async throws -> TurnResponse {
        let encoded = campaign.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? campaign
        let url = try endpoint("/api/campaigns/\(encoded)/newchar")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: Any] = [
            "char_name": charName,
            "char_background": charBackground,
        ]
        if let model, !model.isEmpty { body["model"] = model }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, resp) = try await session.data(for: req)
        try validate(data, resp)
        return try JSONDecoder().decode(TurnResponse.self, from: data)
    }

    func transcribe(wavData: Data) async throws -> String {
        guard !wavData.isEmpty else { throw APIClientError.emptyAudio }
        let url = try endpoint("/api/stt")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("audio/wav", forHTTPHeaderField: "Content-Type")
        req.httpBody = wavData
        let (data, resp) = try await session.data(for: req)
        try validate(data, resp)
        return try JSONDecoder().decode(SttResponse.self, from: data).text
    }

    func synthesize(text: String, voice: String?) async throws -> Data {
        let url = try endpoint("/api/tts")
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: Any] = ["text": text]
        if let voice, !voice.isEmpty { body["voice"] = voice }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, resp) = try await session.data(for: req)
        try validate(data, resp)
        return data
    }
}
