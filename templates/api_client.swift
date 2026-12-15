import Foundation
import CryptoKit

// Generic skeleton: fill in framework path and exported symbols for the target app.
// Keep this helper limited to pure functions so it never reads the keychain.
let frameworkPath = ProcessInfo.processInfo.environment["APP_FRAMEWORK"]!
let canonicalSymbol = ProcessInfo.processInfo.environment["CANONICAL_SYMBOL"]!
let hmacSymbol = ProcessInfo.processInfo.environment["HMAC_SYMBOL"]!
let deviceId = ProcessInfo.processInfo.environment["DEVICE_ID"] ?? ""
let token = ProcessInfo.processInfo.environment["API_TOKEN"] ?? ""
let baseURL = ProcessInfo.processInfo.environment["API_BASE"] ?? "https://api.example.invalid/api/"

let handle = dlopen(frameworkPath, RTLD_NOW)!

// Adjust the typealias to match the target's exported function signatures.
typealias CanonicalFn = @convention(thin) (String, String, [URLQueryItem], String, String, String, String) -> String
typealias HmacFn = @convention(thin) (String) -> String?

let canonicalFn = unsafeBitCast(dlsym(handle, canonicalSymbol)!, to: CanonicalFn.self)
let hmacFn = unsafeBitCast(dlsym(handle, hmacSymbol)!, to: HmacFn.self)

let method = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "GET"
let path = CommandLine.arguments[2]
let queryString = CommandLine.arguments.count > 3 ? CommandLine.arguments[3] : ""
let bodyString = CommandLine.arguments.count > 4 ? CommandLine.arguments[4] : ""

let queryItems: [URLQueryItem] = queryString.isEmpty ? [] : queryString.split(separator: "&").map { part in
    let kv = part.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
    let value = kv.count > 1 ? String(kv[1]).removingPercentEncoding ?? String(kv[1]) : nil
    return URLQueryItem(name: String(kv[0]), value: value)
}

let timestamp = String(Int(Date().timeIntervalSince1970))
let nonce = String(Int(Date().timeIntervalSince1970 * 1000))
let body = bodyString.data(using: .utf8) ?? Data()
let bodyHash = body.isEmpty ? "" : SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()

// Adjust the path prefix rule after confirming with the target app.
let canonical = canonicalFn(method, "/api/" + path, queryItems, timestamp, nonce, deviceId, bodyHash)
guard let signature = hmacFn(canonical) else {
    FileHandle.standardError.write("HMAC failed\n".data(using: .utf8)!)
    exit(70)
}

var url = URL(string: baseURL + path)!
if !queryString.isEmpty { url = URL(string: url.absoluteString + "?" + queryString)! }
var request = URLRequest(url: url)
request.httpMethod = method
if !bodyString.isEmpty { request.httpBody = body }

// Adjust header names to match the target app.
request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
request.setValue("1.0.0", forHTTPHeaderField: "X-App-Version")
request.setValue(timestamp, forHTTPHeaderField: "X-Request-Timestamp")
request.setValue(nonce, forHTTPHeaderField: "X-Request-Nonce")
request.setValue(deviceId, forHTTPHeaderField: "X-Request-Device-Id")
request.setValue(signature, forHTTPHeaderField: "X-Request-Signature")
request.setValue("gzip", forHTTPHeaderField: "X-Payload-Accept-Comp")
if !bodyString.isEmpty { request.setValue("application/json", forHTTPHeaderField: "Content-Type") }

let semaphore = DispatchSemaphore(value: 0)
var responseData: Data?
var statusCode = -1
URLSession.shared.dataTask(with: request) { data, response, error in
    if let error = error {
        FileHandle.standardError.write("ERR \(error)\n".data(using: .utf8)!)
    }
    responseData = data
    statusCode = (response as? HTTPURLResponse)?.statusCode ?? -1
    semaphore.signal()
}.resume()
semaphore.wait()

if let data = responseData, statusCode == 200 {
    FileHandle.standardOutput.write(data)
} else {
    if let data = responseData { FileHandle.standardError.write(data) }
    FileHandle.standardError.write("\nHTTP \(statusCode)\n".data(using: .utf8)!)
    exit(2)
}
