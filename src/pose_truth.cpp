// Pose from the simulated rig's truth (docs/contracts/truth.md), with Gaussian noise: what a whole simulated session
// runs on, so that signals are judged against keypoints whose truth is known. wl_xspectator/truth.py writes the file.

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <numbers>
#include <set>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "xspectator/message.hpp"
#include "xspectator/pose.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;
constexpr float kNan = std::numeric_limits<float>::quiet_NaN();
constexpr char kMagic[4] = {'X', 'S', 'T', 'R'};
constexpr std::uint16_t kTruthVersion = 2;
constexpr std::size_t kPrefixBytes = 12;  // magic, version, reserved, header length
constexpr std::size_t kKeypointBytes = 12;  // f32 x, f32 y, u8 visible, 3 bytes 0
constexpr std::size_t kHeadFloats = 6, kHeadBytes = 24;  // after each set's keypoints: x, y, z, turn, nod, tilt

std::uint32_t u32_le(const unsigned char* p) {
  return std::uint32_t{p[0]} | std::uint32_t{p[1]} << 8 | std::uint32_t{p[2]} << 16 | std::uint32_t{p[3]} << 24;
}

float f32_le(const unsigned char* p) {
  const std::uint32_t bits = u32_le(p);
  float f;
  std::memcpy(&f, &bits, sizeof f);
  return f;
}

[[noreturn]] void refuse(const std::string& path, const std::string& field, const std::string& why) {
  throw PoseError(path + ": " + field + " " + why, field);
}

std::uint64_t splitmix64(std::uint64_t& state) noexcept {
  std::uint64_t z = (state += 0x9E3779B97F4A7C15ull);
  z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
  z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
  return z ^ (z >> 31);
}

void fill_not_measured(std::span<Keypoint> out) noexcept {
  std::fill(out.begin(), out.end(), Keypoint{kNan, kNan, 0.0f});
}

}  // namespace

std::size_t TruthFile::keypoints() const noexcept {
  std::size_t n = 0;
  for (const auto& s : slots) n += s.names.size();
  return n;
}

TruthFile read_truth_header(const std::string& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) refuse(path, "file", "cannot be read");
  unsigned char prefix[kPrefixBytes];
  if (!in.read(reinterpret_cast<char*>(prefix), kPrefixBytes)) refuse(path, "magic", "is missing: file too short");
  if (std::memcmp(prefix, kMagic, 4) != 0) refuse(path, "magic", "is not XSTR");
  const std::uint16_t version = static_cast<std::uint16_t>(prefix[4] | prefix[5] << 8);
  if (version != kTruthVersion) refuse(path, "version", "is " + std::to_string(version) + ", not " + std::to_string(kTruthVersion));
  if (prefix[6] != 0 || prefix[7] != 0) refuse(path, "reserved", "is not 0");
  const std::uint32_t json_bytes = u32_le(prefix + 8);
  std::string text(json_bytes, '\0');
  if (!in.read(text.data(), json_bytes)) refuse(path, "header", "is cut short");
  const Json j = Json::parse(text, nullptr, false);
  if (j.is_discarded() || !j.is_object()) refuse(path, "header", "is not a JSON object");

  TruthFile t;
  t.body_offset = kPrefixBytes + json_bytes;
  for (const char* key : {"first_trigger", "sets"}) {
    if (!j.contains(key)) refuse(path, key, "is missing");
    if (!j.at(key).is_number_unsigned() && !(j.at(key).is_number_integer() && j.at(key).get<std::int64_t>() >= 0))
      refuse(path, key, "must be a whole number, 0 or more");
  }
  t.first_trigger = j.at("first_trigger").get<std::uint64_t>();
  t.sets = j.at("sets").get<std::uint64_t>();
  if (!j.contains("slots")) refuse(path, "slots", "is missing");
  const Json& slots = j.at("slots");
  if (!slots.is_array() || slots.size() != kSlots)
    refuse(path, "slots", "must be a list of " + std::to_string(kSlots) + ", slot k at index k");
  std::set<std::string> roles;
  for (std::size_t k = 0; k < kSlots; ++k) {
    const std::string where = "slots[" + std::to_string(k) + "]";
    const Json& s = slots[k];
    if (!s.is_object() || !s.contains("role") || !s.at("role").is_string() || s.at("role").get<std::string>().empty())
      refuse(path, where + ".role", "is missing or not a name");
    t.slots[k].role = s.at("role").get<std::string>();
    if (!roles.insert(t.slots[k].role).second) refuse(path, where + ".role", "is another slot's role too");
    if (!s.contains("keypoints") || !s.at("keypoints").is_array())
      refuse(path, where + ".keypoints", "is missing or not a list");
    std::set<std::string> seen;
    for (const Json& name : s.at("keypoints")) {
      if (!name.is_string() || name.get<std::string>().empty() ||
          name.get<std::string>().size() > message::kMaxNameBytes || !seen.insert(name.get<std::string>()).second)
        refuse(path, where + ".keypoints", "must be distinct names of 1 to 16 bytes");
      t.slots[k].names.push_back(name.get<std::string>());
    }
    if (t.slots[k].names.size() > message::kMaxKeypoints)
      refuse(path, where + ".keypoints", "holds more than " + std::to_string(message::kMaxKeypoints));
  }
  const auto size = std::filesystem::file_size(path);
  const auto want = t.body_offset + t.sets * (t.keypoints() * kKeypointBytes + kHeadBytes);
  if (size != want)
    refuse(path, "records", "are " + std::to_string(size - std::min<std::uintmax_t>(size, t.body_offset)) +
                                " bytes; the header says " + std::to_string(want - t.body_offset));
  return t;
}

TruthPose::TruthPose(const std::string& truth_path, double noise_px, std::uint64_t seed)
    : path_(truth_path), noise_px_(noise_px), seed_(seed), state_(seed) {
  if (!std::isfinite(noise_px) || noise_px < 0) throw PoseError("TruthPose: noise_px must be 0 or more", "noise_px");
  const TruthFile t = read_truth_header(truth_path);
  first_trigger_ = t.first_trigger;
  sets_ = t.sets;
  // A simulation's numbers, not a model's: the facts say so, and nothing here is a network's.
  facts_.name = "truth";
  facts_.version = "1";
  facts_.animal = "shared";
  facts_.starting_model = "none";
  facts_.dlc_version = "none";
  facts_.backbone = "none";
  facts_.onnx_from = "none";
  facts_.slots = t.slots;
}

void TruthPose::start() {
  const TruthFile t = read_truth_header(path_);
  std::ifstream in(path_, std::ios::binary);
  in.seekg(static_cast<std::streamoff>(t.body_offset));
  const std::size_t k = t.keypoints(), set_bytes = k * kKeypointBytes + kHeadBytes;
  std::vector<unsigned char> bytes(t.sets * set_bytes);
  if (!bytes.empty() && !in.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(bytes.size())))
    refuse(path_, "records", "cannot be read");
  truth_.assign(t.sets * k * 3, 0.0f);
  for (std::size_t s = 0; s < t.sets; ++s) {
    const unsigned char* const set = bytes.data() + s * set_bytes;
    for (std::size_t i = 0; i < k; ++i) {
      const unsigned char* p = set + i * kKeypointBytes;
      const unsigned char visible = p[8];
      if (visible > 1 || p[9] != 0 || p[10] != 0 || p[11] != 0)
        refuse(path_, "record " + std::to_string(s), "has a visible byte other than 0 or 1, or padding not 0");
      float* const out = truth_.data() + 3 * (s * k + i);
      out[0] = f32_le(p);
      out[1] = f32_le(p + 4);
      out[2] = visible;
    }
    // The head's true place is for the judges, which read it in Python; here it is only held to the contract.
    std::size_t finite = 0, nan = 0;
    for (std::size_t i = 0; i < kHeadFloats; ++i) {
      const float v = f32_le(set + k * kKeypointBytes + 4 * i);
      finite += std::isfinite(v) ? 1 : 0;
      nan += std::isnan(v) ? 1 : 0;
    }
    if (finite != kHeadFloats && nan != kHeadFloats)
      refuse(path_, "head", "of record " + std::to_string(s) + " is neither all numbers nor all NaN");
  }
  state_ = seed_;
  spare_ready_ = false;
  started_ = true;
}

double TruthPose::gaussian() noexcept {
  // Box-Muller on splitmix64: the same numbers on every platform but for the last bits of log and cos.
  if (spare_ready_) {
    spare_ready_ = false;
    return spare_;
  }
  const double u1 = (static_cast<double>(splitmix64(state_) >> 11) + 1.0) * 0x1.0p-53;  // (0, 1]
  const double u2 = static_cast<double>(splitmix64(state_) >> 11) * 0x1.0p-53;          // [0, 1)
  const double r = std::sqrt(-2.0 * std::log(u1));
  const double a = 2.0 * std::numbers::pi * u2;
  spare_ = r * std::sin(a);
  spare_ready_ = true;
  return r * std::cos(a);
}

bool TruthPose::run(std::uint64_t set, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept {
  const std::size_t k = facts_.keypoints();
  if (!started_ || set >= sets_ || out.size() != k) {
    fill_not_measured(out);
    return false;
  }
  for (std::size_t slot = 0; slot < kSlots; ++slot) {
    const std::size_t base = facts_.offset(static_cast<int>(slot));
    auto slot_out = out.subspan(base, facts_.slots[slot].names.size());
    if (!frames[slot].present) {
      fill_not_measured(slot_out);
      continue;
    }
    for (std::size_t i = 0; i < slot_out.size(); ++i) {
      const float* t = truth_.data() + 3 * (set * k + base + i);
      const double dx = noise_px_ * gaussian(), dy = noise_px_ * gaussian();
      slot_out[i] = {static_cast<float>(t[0] + dx), static_cast<float>(t[1] + dy), t[2] > 0 ? kVisible : kHidden};
    }
  }
  return true;
}

}  // namespace xspectator
