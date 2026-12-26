// §4.39: суставы людей, кошек и собак по кадрам видео через встроенный Apple Vision.
//
// Модель встроена в macOS (14+ для животных): ни весов, ни сети, ни облака.
//
// Сборка: swiftc -O -o ~/.mary-studio/bin/mary-pose scripts/mac_pose.swift
// Запуск: mary-pose human|animal ВИДЕО [шаг_кадров]
// Вывод: JSON {"frames": N, "samples": [{"frame": 0, "poses": [{"сустав": [x, y, уверенность]}]}]},
//        x и y — доли кадра от левого верхнего угла.

import AVFoundation
import Foundation
import Vision

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

let arguments = CommandLine.arguments
guard arguments.count >= 3, ["human", "animal"].contains(arguments[1]) else {
    fail("usage: mary-pose human|animal VIDEO [STEP]")
}
let human = arguments[1] == "human"
let step = max(1, arguments.count > 3 ? Int(arguments[3]) ?? 1 : 1)

let humanNames: [VNHumanBodyPoseObservation.JointName: String] = [
    .leftShoulder: "shoulder_l", .rightShoulder: "shoulder_r",
    .leftElbow: "elbow_l", .rightElbow: "elbow_r",
    .leftWrist: "wrist_l", .rightWrist: "wrist_r",
    .leftHip: "hip_l", .rightHip: "hip_r",
    .leftKnee: "knee_l", .rightKnee: "knee_r",
    .leftAnkle: "ankle_l", .rightAnkle: "ankle_r",
]

// «animal_joint_left_front_paw» → «front_paw_l»: так же суставы зовёт черновик. Морда и хвост не нужны.
func animalName(_ raw: String) -> String? {
    let parts = raw.split(separator: "_").map(String.init)
    guard parts.count == 5, ["left", "right"].contains(parts[2]), ["front", "back"].contains(parts[3]) else { return nil }
    return "\(parts[3])_\(parts[4])_\(parts[2].prefix(1))"
}

func rounded(_ point: VNRecognizedPoint) -> [Double] {
    [Double(point.location.x), 1 - Double(point.location.y), Double(point.confidence)]
        .map { ($0 * 10000).rounded() / 10000 }
}

func poses(_ buffer: CVPixelBuffer) throws -> [[String: [Double]]] {
    let handler = VNImageRequestHandler(cvPixelBuffer: buffer, orientation: .up)
    var result: [[String: [Double]]] = []
    if human {
        let request = VNDetectHumanBodyPoseRequest()
        try handler.perform([request])
        for observation in request.results ?? [] {
            var joints: [String: [Double]] = [:]
            for (joint, point) in try observation.recognizedPoints(.all) where point.confidence > 0 {
                if let name = humanNames[joint] { joints[name] = rounded(point) }
            }
            if !joints.isEmpty { result.append(joints) }
        }
    } else {
        let request = VNDetectAnimalBodyPoseRequest()
        try handler.perform([request])
        for observation in request.results ?? [] {
            var joints: [String: [Double]] = [:]
            for (joint, point) in try observation.recognizedPoints(.all) where point.confidence > 0 {
                if let name = animalName(joint.rawValue.rawValue) { joints[name] = rounded(point) }
            }
            if !joints.isEmpty { result.append(joints) }
        }
    }
    return result
}

func run() async throws {
    let asset = AVURLAsset(url: URL(fileURLWithPath: arguments[2]))
    guard let track = try await asset.loadTracks(withMediaType: .video).first else { fail("в файле нет видео") }
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(
        track: track,
        outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
    )
    reader.add(output)
    guard reader.startReading() else { fail(reader.error?.localizedDescription ?? "видео не читается") }
    var frame = 0
    var samples: [[String: Any]] = []
    while let sample = output.copyNextSampleBuffer() {
        guard let buffer = CMSampleBufferGetImageBuffer(sample) else { continue }
        if frame % step == 0 {
            let found = try autoreleasepool { try poses(buffer) }
            samples.append(["frame": frame, "poses": found])
        }
        frame += 1
    }
    guard reader.status == .completed else { fail(reader.error?.localizedDescription ?? "видео оборвалось") }
    let data = try JSONSerialization.data(withJSONObject: ["frames": frame, "samples": samples])
    print(String(data: data, encoding: .utf8)!)
}

do { try await run() } catch { fail("\(error)") }
