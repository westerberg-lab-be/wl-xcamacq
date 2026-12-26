// The card's file (`daq/<model>.toml`) and its data file, played by `FileDaq` (docs/contracts/signals.md, "The
// acquisition card"). wl_xspectator/simsound.py reads and writes the same files.

#include <fcntl.h>
#include <unistd.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <set>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>
#include <toml++/toml.hpp>

#include "toml_json.hpp"
#include "xspectator/daq.hpp"

namespace xspectator::daq {

namespace {

using Json = nlohmann::json;
constexpr char kMagic[4] = {'X', 'S', 'D', 'Q'};
constexpr std::uint16_t kVersion = 2;
constexpr std::size_t kPrefixBytes = 12;
constexpr const char* kFactKeys[] = {"name", "rate_hz", "volts", "channels"};

[[noreturn]] void fail(const std::string& where, const std::string& key, const std::string& why) {
  throw DaqError(where + ": " + key + ": " + why, key);
}

bool finite_number(const Json& v) { return v.is_number() && std::isfinite(v.get<double>()); }

DaqFacts facts_from(const Json& values, const std::string& where, std::initializer_list<const char*> extra) {
  if (!values.is_object()) fail(where, "header", "is not a JSON object");
  std::set<std::string> known{"delay_ms"};
  for (const char* key : kFactKeys) known.insert(key);
  for (const char* key : extra) known.insert(key);
  for (const char* key : kFactKeys)
    if (!values.contains(key)) fail(where, key, "is missing");
  for (const char* key : extra)
    if (!values.contains(key)) fail(where, key, "is missing");
  std::vector<std::string> unknown;
  for (const auto& [key, value] : values.items())
    if (!known.count(key)) unknown.push_back(key);
  std::sort(unknown.begin(), unknown.end());
  if (!unknown.empty()) fail(where, unknown.front(), "is unknown");

  DaqFacts f;
  const Json& name = values.at("name");
  if (!name.is_string() || name.get<std::string>().empty()) fail(where, "name", "is not a name");
  f.name = name.get<std::string>();
  const Json& rate = values.at("rate_hz");
  if (!finite_number(rate) || rate.get<double>() <= 0) fail(where, "rate_hz", "is not a number above 0");
  f.rate_hz = rate.get<double>();
  const Json& volts = values.at("volts");
  if (!volts.is_array() || volts.size() != 2 || !finite_number(volts[0]) || !finite_number(volts[1]) ||
      !(volts[0].get<double>() < volts[1].get<double>()))
    fail(where, "volts", "is not [least, most] with least below most");
  f.volts_min = volts[0].get<double>();
  f.volts_max = volts[1].get<double>();
  const Json& channels = values.at("channels");
  bool ok = channels.is_array() && channels.size() <= kChannels + 1;
  for (std::size_t i = 0; ok && i < channels.size(); ++i) {
    ok = channels[i].is_string();
    if (!ok) break;
    const std::string channel = channels[i].get<std::string>();
    const auto it = std::find(kChannelNames.begin(), kChannelNames.end(), channel);
    ok = it != kChannelNames.end() || channel == kGroundName;
    if (!ok) break;
    auto& place = it == kChannelNames.end() ? f.ground : f.column[static_cast<std::size_t>(it - kChannelNames.begin())];
    ok = !place.has_value();  // each once
    place = static_cast<std::uint8_t>(i);
  }
  for (std::size_t c = 0; c < kAlways; ++c) ok = ok && f.column[c].has_value();
  if (!ok)
    fail(where, "channels",
         "is not MIC, MIC2, ACC, BARCODE_RAW, and PULSE, BREATH and GROUND where the card has them, each once, in the "
         "card's order");
  const auto pulse = f.column[static_cast<std::size_t>(Channel::pulse)];
  if (f.ground && (!pulse || *f.ground + 1 != *pulse)) fail(where, "channels", "has GROUND, but not right before PULSE");
  if ((pulse || f.column[static_cast<std::size_t>(Channel::breath)]) && !(f.volts_min < kNotMeasuredV))
    fail(where, "volts", "does not reach below -5.0 V, which on PULSE and BREATH says \"not measured\"");
  if (values.contains("delay_ms")) {
    const Json& delay = values.at("delay_ms");
    if (!finite_number(delay) || delay.get<double>() < 0) fail(where, "delay_ms", "is not a number, 0 or more");
    f.delay_ms = delay.get<double>();
  }
  return f;
}

}  // namespace

DaqFacts load_daq(const std::string& path) {
  toml::table table;
  try {
    table = toml::parse_file(path);
  } catch (const toml::parse_error& e) {
    throw DaqError(path + ": is not TOML: " + std::string(e.description()));
  }
  return facts_from(detail::to_json(table), path, {});
}

FileDaq::FileDaq(std::string path) : Daq(DaqFacts{}), path_(std::move(path)) {
  std::ifstream in(path_, std::ios::binary);
  if (!in) throw DaqError(path_ + ": cannot be read");
  unsigned char prefix[kPrefixBytes];
  if (!in.read(reinterpret_cast<char*>(prefix), kPrefixBytes)) fail(path_, "magic", "is missing: the file is too short");
  if (std::memcmp(prefix, kMagic, 4) != 0) fail(path_, "magic", "is not XSDQ");
  const auto version = static_cast<std::uint16_t>(prefix[4] | prefix[5] << 8);
  if (version != kVersion) fail(path_, "version", "is " + std::to_string(version) + ", not " + std::to_string(kVersion));
  if (prefix[6] != 0 || prefix[7] != 0) fail(path_, "reserved", "is not 0");
  std::uint32_t length = 0;
  std::memcpy(&length, prefix + 8, 4);
  std::string text(length, '\0');
  if (!in.read(text.data(), length)) fail(path_, "header", "is cut short");
  const Json header = Json::parse(text, nullptr, false);
  if (header.is_discarded()) fail(path_, "header", "is not JSON");
  facts_ = facts_from(header, path_, {"block_frames", "start_ns", "lag_ns"});
  const auto whole = [&](const char* key, std::int64_t least) {
    const Json& v = header.at(key);
    if (!v.is_number_integer() || v.get<std::int64_t>() < least) fail(path_, key, "is not a whole number in range");
    return v.get<std::int64_t>();
  };
  const std::int64_t block = whole("block_frames", 1);
  if (block > 0xFFFFFFFF) fail(path_, "block_frames", "is not a whole number in range");
  block_frames_ = static_cast<std::uint32_t>(block);
  start_ns_ = whole("start_ns", INT64_MIN);
  lag_ns_ = whole("lag_ns", 0);
  body_offset_ = kPrefixBytes + length;
  const auto size = std::filesystem::file_size(path_);
  const std::size_t frame_bytes = facts_.width() * sizeof(float);
  if ((size - body_offset_) % frame_bytes != 0)
    fail(path_, "samples", "are " + std::to_string(size - body_offset_) + " bytes: not a whole number of frames");
  frames_ = (size - body_offset_) / frame_bytes;
}

FileDaq::~FileDaq() { do_stop(); }

void FileDaq::do_open() {
  buffer_.assign(static_cast<std::size_t>(block_frames_) * facts_.width(), 0.0f);
  fd_ = ::open(path_.c_str(), O_RDONLY);
  if (fd_ < 0) throw DaqError(path_ + ": cannot be opened");
}

void FileDaq::do_arm() {
  if (::lseek(fd_, static_cast<off_t>(body_offset_), SEEK_SET) < 0) throw DaqError(path_ + ": cannot be read");
  block_ = 0;
}

Next FileDaq::do_next(std::chrono::nanoseconds) noexcept {
  const std::uint64_t first = block_ * block_frames_;
  if (first >= frames_) return Ended{"ended: the end of the file"};
  const auto frames = static_cast<std::uint32_t>(std::min<std::uint64_t>(block_frames_, frames_ - first));
  auto* bytes = reinterpret_cast<char*>(buffer_.data());
  std::size_t want = frames * facts_.width() * sizeof(float), got = 0;
  while (got < want) {
    const ssize_t n = ::read(fd_, bytes + got, want - got);
    if (n <= 0) return Lost{"lost: the file could not be read"};
    got += static_cast<std::size_t>(n);
  }
  Block out{block_, first, start_ns_ + lag_ns_ + sample_ns(first + frames - 1, facts_.rate_hz), frames,
            std::span<const float>(buffer_.data(), static_cast<std::size_t>(frames) * facts_.width())};
  ++block_;
  return out;
}

void FileDaq::do_stop() noexcept {
  if (fd_ >= 0) ::close(fd_);
  fd_ = -1;
}

}  // namespace xspectator::daq
