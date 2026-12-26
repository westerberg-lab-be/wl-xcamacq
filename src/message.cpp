#include "xspectator/message.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstring>
#include <stdexcept>
#include <string_view>
#include <type_traits>

#include <nlohmann/json.hpp>

#include "xspectator/crc32.hpp"

// Every rule a record keeps is checked in one place, on its bytes (`record_ok`): the packer writes, then reads back
// what it wrote with the reader's check, as wl_xspectator/message.py does. So the two cannot disagree.

namespace xspectator::message {

namespace {

using Json = nlohmann::ordered_json;

constexpr std::array<std::byte, 4> kMagic{std::byte{'X'}, std::byte{'S'}, std::byte{'S'}, std::byte{'G'}};

template <class T>
void put(std::byte* p, T value) noexcept {
  using U = std::make_unsigned_t<T>;
  const auto u = static_cast<U>(value);
  for (std::size_t i = 0; i < sizeof(T); ++i) p[i] = static_cast<std::byte>(static_cast<std::uint8_t>(u >> (8 * i)));
}

template <class T>
T get(const std::byte* p) noexcept {
  using U = std::make_unsigned_t<T>;
  U u = 0;
  for (std::size_t i = 0; i < sizeof(T); ++i) u = static_cast<U>(u | (static_cast<U>(std::to_integer<std::uint8_t>(p[i])) << (8 * i)));
  return static_cast<T>(u);
}

void put_float(std::byte* p, float value) noexcept { put(p, std::bit_cast<std::uint32_t>(value)); }
float get_float(const std::byte* p) noexcept { return std::bit_cast<float>(get<std::uint32_t>(p)); }

// ---- Names and the table ----------------------------------------------------------------------------------------

// Valid UTF-8 (no overlong forms, no surrogates, nothing past U+10FFFF), no control character (U+0000 to U+001F,
// U+007F), and from 1 (or 0, if `empty` may be) to `most` bytes.
bool text_ok(std::string_view s, std::size_t most, bool empty = false) noexcept {
  if (s.size() > most || (s.empty() && !empty)) return false;
  std::size_t i = 0;
  while (i < s.size()) {
    const auto b = static_cast<std::uint8_t>(s[i]);
    std::size_t more = 0;
    std::uint8_t low = 0x80, high = 0xBF;
    if (b < 0x80) {
      if (b < 0x20 || b == 0x7F) return false;
    } else if (b >= 0xC2 && b <= 0xDF) {
      more = 1;
    } else if (b >= 0xE0 && b <= 0xEF) {
      more = 2;
      if (b == 0xE0) low = 0xA0;
      if (b == 0xED) high = 0x9F;
    } else if (b >= 0xF0 && b <= 0xF4) {
      more = 3;
      if (b == 0xF0) low = 0x90;
      if (b == 0xF4) high = 0x8F;
    } else {
      return false;
    }
    if (more > 0 && i + more >= s.size()) return false;  // cut short
    for (std::size_t k = 1; k <= more; ++k) {
      const auto c = static_cast<std::uint8_t>(s[i + k]);
      if (c < (k == 1 ? low : 0x80) || c > (k == 1 ? high : 0xBF)) return false;
    }
    i += 1 + more;
  }
  return true;
}

bool names_ok(const std::vector<std::string>& names, std::size_t most) {
  if (names.size() > most) return false;
  for (const auto& name : names)
    if (!text_ok(name, kMaxNameBytes)) return false;
  std::vector<std::string_view> sorted(names.begin(), names.end());
  std::sort(sorted.begin(), sorted.end());
  return std::adjacent_find(sorted.begin(), sorted.end()) == sorted.end();
}

bool table_ok(const Table& t) {
  for (std::size_t k = 0; k < kSlots; ++k) {
    const auto& c = t.cameras[k];
    if (c.slot != k || !text_ok(c.role, kMaxNameBytes) || !text_ok(c.model, kMaxModelBytes, true)) return false;
    if (!names_ok(c.keypoints, kMaxKeypoints) || (c.model.empty() && !c.keypoints.empty())) return false;
    for (std::size_t j = 0; j < k; ++j)
      if (t.cameras[j].role == c.role) return false;
  }
  if (t.pairs.size() > kMaxPairs) return false;
  for (std::size_t p = 0; p < t.pairs.size(); ++p) {
    const auto& pair = t.pairs[p];
    if (!text_ok(pair.name, kMaxNameBytes) || pair.slots[0] >= kSlots || pair.slots[1] >= kSlots) return false;
    if (pair.slots[0] == pair.slots[1] || !names_ok(pair.points, kMaxPoints)) return false;
    for (std::size_t q = 0; q < p; ++q)
      if (t.pairs[q].name == pair.name) return false;
  }
  return names_ok(t.signals, kMaxSignals) && names_ok(t.sound, kMaxSound) &&
         text_ok(t.head.shape, kMaxModelBytes, true) && text_ok(t.head.calibration, kMaxNameBytes, true);
}

std::uint32_t id_of(std::string_view json) noexcept {
  const auto crc = crc32(json);
  return crc == 0 ? 1 : crc;
}

// ---- Records, on their bytes -------------------------------------------------------------------------------------

constexpr std::size_t kSet = 0, kMidRig = 8, kRigError = 16, kLabError = 20, kMidLab = 24, kSkipped = 32,
                      kFlags = 34, kPresent = 35, kStatus = 36, kHead = 44, kHeadFloats = 52, kHeadNumbers = 24;

constexpr bool is(std::uint8_t value, Status status) noexcept { return value == static_cast<std::uint8_t>(status); }

constexpr bool why_ok(std::uint8_t why) noexcept {
  return why <= static_cast<std::uint8_t>(Why::likelihood) || why == static_cast<std::uint8_t>(Why::blocked) ||
         why == static_cast<std::uint8_t>(Why::too_rough);
}

bool head_ok(const Layout& layout, const std::byte* r, const std::array<std::uint8_t, kSlots>& status) noexcept {
  const auto state = get<std::uint8_t>(r + kHead), why = get<std::uint8_t>(r + kHead + 1),
             flags = get<std::uint8_t>(r + kHead + 2), cameras = get<std::uint8_t>(r + kHead + 3),
             used = get<std::uint8_t>(r + kHead + 4), left_out = get<std::uint8_t>(r + kHead + 5);
  if ((flags & ~kHeadProvisional) != 0) return false;
  if (state == 0) {
    if (why != 0 || cameras == 0 || used == 0 || (cameras >> kSlots) != 0 || !layout.head()) return false;
    for (std::size_t k = 0; k < kSlots; ++k)
      if (((cameras >> k) & 1) && !is(status[k], Status::measured)) return false;
    for (std::size_t i = 0; i < kHeadNumbers; ++i) {
      const float v = get_float(r + kHeadFloats + 4 * i);
      const std::size_t part = i / 3 % 4;  // the number, its total error, the fit's, the noise: three each, for mm and for deg
      if (!std::isfinite(v) || (part != 0 && !(v > 0))) return false;
      if (part >= 2 && v > get_float(r + kHeadFloats + 4 * (i - 3))) return false;  // each is part of the one before
    }
    return true;
  }
  if (state != static_cast<std::uint8_t>(State::not_measured) || why == 0 || !why_ok(why)) return false;
  if (!layout.head() && why != static_cast<std::uint8_t>(Why::not_calibrated) &&
      why != static_cast<std::uint8_t>(Why::not_set))
    return false;
  if (cameras != 0 || used != 0 || left_out != 0) return false;
  for (std::size_t i = 0; i < kHeadNumbers; ++i)
    if (!std::isnan(get_float(r + kHeadFloats + 4 * i))) return false;
  return true;
}

bool record_ok(const Layout& layout, const std::byte* r) noexcept {
  const auto flags = get<std::uint8_t>(r + kFlags);
  const auto present = get<std::uint8_t>(r + kPresent);
  if ((flags & ~(kArrivalTime | kSoundByArrival)) != 0 || (present >> kSlots) != 0) return false;
  std::array<std::uint8_t, kSlots> status{};
  for (std::size_t k = 0; k < kSlots; ++k) {
    status[k] = get<std::uint8_t>(r + kStatus + k);
    const bool frame = (present >> k) & 1;
    if (status[k] > static_cast<std::uint8_t>(Status::blocked)) return false;
    if (is(status[k], Status::measured) && !frame) return false;
    if ((is(status[k], Status::no_frame) || is(status[k], Status::camera_lost) || is(status[k], Status::not_due) ||
         is(status[k], Status::blocked)) && frame)
      return false;
  }
  for (std::size_t i = kStatus + kSlots; i < kHead; ++i)
    if (get<std::uint8_t>(r + i) != 0) return false;
  if (get<std::uint16_t>(r + kHead + 6) != 0 || !head_ok(layout, r, status)) return false;
  if (get<std::int64_t>(r + kMidLab) == 0 && get<std::uint32_t>(r + kLabError) != kUnknownError) return false;
  const std::byte* p = r + kRecordFixedBytes;
  for (std::size_t k = 0; k < kSlots; ++k) {
    for (std::size_t j = 0; j < layout.keypoints(k); ++j, p += 12) {
      const float x = get_float(p), y = get_float(p + 4), likelihood = get_float(p + 8);
      if (!is(status[k], Status::measured)) {
        if (!(std::isnan(x) && std::isnan(y) && likelihood == 0.0f)) return false;
      } else if (!(std::isfinite(x) && std::isfinite(y) && likelihood >= 0.0f && likelihood <= 1.0f)) {
        return false;
      }
    }
  }
  for (std::size_t q = 0; q < layout.pairs(); ++q) {
    for (std::size_t j = 0; j < layout.points(q); ++j, p += 12) {
      const float x = get_float(p), y = get_float(p + 4), z = get_float(p + 8);
      const bool all_finite = std::isfinite(x) && std::isfinite(y) && std::isfinite(z);
      const bool all_nan = std::isnan(x) && std::isnan(y) && std::isnan(z);
      if (!all_finite && !all_nan) return false;
    }
  }
  for (std::size_t i = 0; i < layout.signals(); ++i, p += 4) {
    const auto state = get<std::uint8_t>(p), why = get<std::uint8_t>(p + 1);
    if (state > static_cast<std::uint8_t>(State::not_measured) || !why_ok(why)) return false;
    if ((state == static_cast<std::uint8_t>(State::not_measured)) != (why != 0)) return false;
  }
  for (std::size_t i = 0; i < layout.sound(); ++i, p += 4)
    if (std::isinf(get_float(p))) return false;
  return true;
}

bool sizes_match(const Layout& layout, const RecordView& v) noexcept {
  for (std::size_t k = 0; k < kSlots; ++k)
    if (v.keypoints[k].size() != layout.keypoints(k)) return false;
  for (std::size_t q = 0; q < layout.pairs(); ++q)
    if (v.points[q].size() != layout.points(q)) return false;
  return v.signals.size() == layout.signals() && v.sound.size() == layout.sound();
}

void write_record(const Layout& layout, const RecordView& v, std::byte* r) noexcept {
  put(r + kSet, v.set);
  put(r + kMidRig, v.mid_rig_ns);
  put(r + kRigError, v.rig_error_ns);
  put(r + kLabError, v.lab_error_ns);
  put(r + kMidLab, v.mid_lab_ns);
  put(r + kSkipped, v.skipped);
  put(r + kFlags, v.flags);
  put(r + kPresent, v.present);
  for (std::size_t k = 0; k < kSlots; ++k) put(r + kStatus + k, v.status[k]);
  for (std::size_t i = kStatus + kSlots; i < kHead; ++i) put(r + i, std::uint8_t{0});
  const Head& h = v.head;
  put(r + kHead, h.state), put(r + kHead + 1, h.why), put(r + kHead + 2, h.flags), put(r + kHead + 3, h.cameras);
  put(r + kHead + 4, h.used), put(r + kHead + 5, h.left_out), put(r + kHead + 6, std::uint16_t{0});
  for (std::size_t i = 0; i < 3; ++i) {
    put_float(r + kHeadFloats + 4 * i, h.mm[i]), put_float(r + kHeadFloats + 12 + 4 * i, h.mm_error[i]);
    put_float(r + kHeadFloats + 24 + 4 * i, h.mm_fit[i]), put_float(r + kHeadFloats + 36 + 4 * i, h.mm_noise[i]);
    put_float(r + kHeadFloats + 48 + 4 * i, h.deg[i]), put_float(r + kHeadFloats + 60 + 4 * i, h.deg_error[i]);
    put_float(r + kHeadFloats + 72 + 4 * i, h.deg_fit[i]), put_float(r + kHeadFloats + 84 + 4 * i, h.deg_noise[i]);
  }
  std::byte* p = r + kRecordFixedBytes;
  for (std::size_t k = 0; k < kSlots; ++k)
    for (const Keypoint& kp : v.keypoints[k]) {
      put_float(p, kp.x), put_float(p + 4, kp.y), put_float(p + 8, kp.likelihood);
      p += 12;
    }
  for (std::size_t q = 0; q < layout.pairs(); ++q)
    for (const Point& pt : v.points[q]) {
      put_float(p, pt.x), put_float(p + 4, pt.y), put_float(p + 8, pt.z);
      p += 12;
    }
  for (const SignalState& s : v.signals) {
    put(p, s.state), put(p + 1, s.why), put(p + 2, s.changes);
    p += 4;
  }
  for (const float f : v.sound) {
    put_float(p, f);
    p += 4;
  }
}

void read_record(const Layout& layout, const std::byte* r, RecordView& v) noexcept {
  v.set = get<std::uint64_t>(r + kSet);
  v.mid_rig_ns = get<std::int64_t>(r + kMidRig);
  v.rig_error_ns = get<std::uint32_t>(r + kRigError);
  v.lab_error_ns = get<std::uint32_t>(r + kLabError);
  v.mid_lab_ns = get<std::int64_t>(r + kMidLab);
  v.skipped = get<std::uint16_t>(r + kSkipped);
  v.flags = get<std::uint8_t>(r + kFlags);
  v.present = get<std::uint8_t>(r + kPresent);
  for (std::size_t k = 0; k < kSlots; ++k) v.status[k] = get<std::uint8_t>(r + kStatus + k);
  Head& h = v.head;
  h.state = get<std::uint8_t>(r + kHead), h.why = get<std::uint8_t>(r + kHead + 1);
  h.flags = get<std::uint8_t>(r + kHead + 2), h.cameras = get<std::uint8_t>(r + kHead + 3);
  h.used = get<std::uint8_t>(r + kHead + 4), h.left_out = get<std::uint8_t>(r + kHead + 5);
  for (std::size_t i = 0; i < 3; ++i) {
    h.mm[i] = get_float(r + kHeadFloats + 4 * i), h.mm_error[i] = get_float(r + kHeadFloats + 12 + 4 * i);
    h.mm_fit[i] = get_float(r + kHeadFloats + 24 + 4 * i), h.mm_noise[i] = get_float(r + kHeadFloats + 36 + 4 * i);
    h.deg[i] = get_float(r + kHeadFloats + 48 + 4 * i), h.deg_error[i] = get_float(r + kHeadFloats + 60 + 4 * i);
    h.deg_fit[i] = get_float(r + kHeadFloats + 72 + 4 * i), h.deg_noise[i] = get_float(r + kHeadFloats + 84 + 4 * i);
  }
  const std::byte* p = r + kRecordFixedBytes;
  for (std::size_t k = 0; k < kSlots; ++k)
    for (Keypoint& kp : v.keypoints[k]) {
      kp = {get_float(p), get_float(p + 4), get_float(p + 8)};
      p += 12;
    }
  for (std::size_t q = 0; q < layout.pairs(); ++q)
    for (Point& pt : v.points[q]) {
      pt = {get_float(p), get_float(p + 4), get_float(p + 8)};
      p += 12;
    }
  for (SignalState& s : v.signals) {
    s = {get<std::uint8_t>(p), get<std::uint8_t>(p + 1), get<std::uint16_t>(p + 2)};
    p += 4;
  }
  for (float& f : v.sound) {
    f = get_float(p);
    p += 4;
  }
}

void write_header(const Header& h, Kind kind, std::uint8_t records, std::uint32_t bytes, std::byte* out) noexcept {
  std::memcpy(out, kMagic.data(), kMagic.size());
  put(out + 4, kVersion);
  put(out + 6, static_cast<std::uint8_t>(kind));
  put(out + 7, records);
  put(out + 8, h.run);
  put(out + 12, h.table_id);
  put(out + 16, h.sent_ns);
  put(out + 24, h.rate_hz);
  put(out + 26, h.flags);
  put(out + 28, bytes);
}

// The table's parts out of parsed JSON; nullopt where a type is wrong. The canonical check comes after.
std::optional<std::vector<std::string>> strings(const Json& j, const char* key) {
  const auto it = j.find(key);
  if (it == j.end() || !it->is_array()) return std::nullopt;
  std::vector<std::string> out;
  for (const auto& v : *it) {
    if (!v.is_string()) return std::nullopt;
    out.push_back(v.get<std::string>());
  }
  return out;
}

std::optional<std::uint8_t> small(const Json& v) {
  if (!v.is_number_unsigned() || v.get<std::uint64_t>() > 255) return std::nullopt;
  return static_cast<std::uint8_t>(v.get<std::uint64_t>());
}

std::optional<std::string> text(const Json& j, const char* key) {
  const auto it = j.find(key);
  if (it == j.end() || !it->is_string()) return std::nullopt;
  return it->get<std::string>();
}

std::optional<Table> table_from(const Json& j) {
  if (!j.is_object()) return std::nullopt;
  const auto cameras = j.find("cameras");
  const auto pairs = j.find("pairs");
  if (cameras == j.end() || !cameras->is_array() || cameras->size() != kSlots) return std::nullopt;
  if (pairs == j.end() || !pairs->is_array() || pairs->size() > kMaxPairs) return std::nullopt;
  Table t;
  for (std::size_t k = 0; k < kSlots; ++k) {
    const Json& c = (*cameras)[k];
    if (!c.is_object() || !c.contains("slot")) return std::nullopt;
    const auto slot = small(c["slot"]);
    auto role = text(c, "role"), model = text(c, "model");
    auto keypoints = strings(c, "keypoints");
    if (!slot || !role || !model || !keypoints) return std::nullopt;
    t.cameras[k] = {*slot, std::move(*role), std::move(*model), std::move(*keypoints)};
  }
  for (const Json& p : *pairs) {
    if (!p.is_object() || !p.contains("slots") || !p["slots"].is_array() || p["slots"].size() != 2)
      return std::nullopt;
    auto name = text(p, "name");
    auto points = strings(p, "points");
    const auto a = small(p["slots"][0]), b = small(p["slots"][1]);
    if (!name || !points || !a || !b) return std::nullopt;
    t.pairs.push_back({std::move(*name), {*a, *b}, std::move(*points)});
  }
  auto signals = strings(j, "signals");
  auto sound = strings(j, "sound");
  if (!signals || !sound) return std::nullopt;
  t.signals = std::move(*signals);
  t.sound = std::move(*sound);
  const auto head = j.find("head");
  if (head == j.end() || !head->is_object()) return std::nullopt;
  auto shape = text(*head, "shape"), calibration = text(*head, "calibration");
  if (!shape || !calibration) return std::nullopt;
  t.head = {std::move(*shape), std::move(*calibration)};
  return t;
}

}  // namespace

// ---- The table ---------------------------------------------------------------------------------------------------

std::string table_json(const Table& table) {
  if (!table_ok(table)) return {};
  Json cameras = Json::array();
  for (const auto& c : table.cameras) {
    Json o = Json::object();
    o["slot"] = static_cast<unsigned>(c.slot);
    o["role"] = c.role;
    o["model"] = c.model;
    o["keypoints"] = c.keypoints;
    cameras.push_back(std::move(o));
  }
  Json pairs = Json::array();
  for (const auto& p : table.pairs) {
    Json o = Json::object();
    o["name"] = p.name;
    o["slots"] = Json::array({static_cast<unsigned>(p.slots[0]), static_cast<unsigned>(p.slots[1])});
    o["points"] = p.points;
    pairs.push_back(std::move(o));
  }
  Json document = Json::object();
  document["cameras"] = std::move(cameras);
  document["pairs"] = std::move(pairs);
  document["signals"] = table.signals;
  document["sound"] = table.sound;
  document["head"] = Json::object();
  document["head"]["shape"] = table.head.shape;
  document["head"]["calibration"] = table.head.calibration;
  std::string text = document.dump(-1, ' ', true);  // no whitespace; everything outside ASCII escaped
  if (text.size() > kMaxTableBytes) return {};
  return text;
}

std::uint32_t table_id(const Table& table) {
  const std::string json = table_json(table);
  return json.empty() ? 0 : id_of(json);
}

Layout::Layout(const Table& table) : table_id_(message::table_id(table)) {
  if (table_id_ == 0) throw std::invalid_argument("the table breaks a rule of the signals message");
  record_bytes_ = kRecordFixedBytes;
  for (std::size_t k = 0; k < kSlots; ++k) {
    keypoints_[k] = table.cameras[k].keypoints.size();
    record_bytes_ += 12 * keypoints_[k];
  }
  pairs_ = table.pairs.size();
  for (std::size_t p = 0; p < pairs_; ++p) {
    points_[p] = table.pairs[p].points.size();
    record_bytes_ += 12 * points_[p];
  }
  signals_ = table.signals.size();
  sound_ = table.sound.size();
  head_ = !table.head.shape.empty() && !table.head.calibration.empty();
  record_bytes_ += 4 * signals_ + 4 * sound_;
}

RecordStorage::RecordStorage(const Layout& layout) {
  std::size_t keypoints = 0, points = 0;
  for (std::size_t k = 0; k < kSlots; ++k) keypoints += layout.keypoints(k);
  for (std::size_t p = 0; p < layout.pairs(); ++p) points += layout.points(p);
  keypoints_.resize(keypoints);
  points_.resize(points);
  signals_.resize(layout.signals());
  sound_.resize(layout.sound());
  std::size_t at = 0;
  for (std::size_t k = 0; k < kSlots; ++k) {
    view_.keypoints[k] = std::span(keypoints_).subspan(at, layout.keypoints(k));
    at += layout.keypoints(k);
  }
  at = 0;
  for (std::size_t p = 0; p < layout.pairs(); ++p) {
    view_.points[p] = std::span(points_).subspan(at, layout.points(p));
    at += layout.points(p);
  }
  view_.signals = signals_;
  view_.sound = sound_;
}

// ---- Messages ----------------------------------------------------------------------------------------------------

std::size_t pack_pulses(const Layout& layout, const Header& header, std::span<const RecordView> newest_first,
                        std::span<std::byte> out) noexcept {
  const std::size_t n = newest_first.size();
  if (header.kind != Kind::pulses || header.table_id != layout.table_id() || (header.flags & ~kRigClock) != 0)
    return 0;
  if (n < 1 || n > 2 || (n == 2 && newest_first[0].set <= newest_first[1].set)) return 0;
  const std::size_t total = kHeaderBytes + n * layout.record_bytes();
  if (total > kMaxBytes || total > out.size()) return 0;
  for (std::size_t k = 0; k < n; ++k) {
    if (!sizes_match(layout, newest_first[k])) return 0;
    std::byte* r = out.data() + kHeaderBytes + k * layout.record_bytes();
    write_record(layout, newest_first[k], r);
    if (!record_ok(layout, r)) return 0;
  }
  write_header(header, Kind::pulses, static_cast<std::uint8_t>(n), static_cast<std::uint32_t>(total - kHeaderBytes),
               out.data());
  return total;
}

std::vector<std::byte> pack_table(const Header& header, const Table& table) {
  if (header.kind != Kind::table || (header.flags & ~kRigClock) != 0) return {};
  const std::string json = table_json(table);
  if (json.empty() || header.table_id != id_of(json)) return {};
  std::vector<std::byte> out(kHeaderBytes + json.size());
  write_header(header, Kind::table, 0, static_cast<std::uint32_t>(json.size()), out.data());
  std::memcpy(out.data() + kHeaderBytes, json.data(), json.size());
  return out;
}

std::optional<Header> unpack_header(std::span<const std::byte> m) noexcept {
  if (m.size() < kHeaderBytes || m.size() > kMaxBytes) return std::nullopt;
  if (std::memcmp(m.data(), kMagic.data(), kMagic.size()) != 0) return std::nullopt;
  if (get<std::uint16_t>(m.data() + 4) != kVersion) return std::nullopt;
  const auto kind = get<std::uint8_t>(m.data() + 6);
  const auto records = get<std::uint8_t>(m.data() + 7);
  if (kind == static_cast<std::uint8_t>(Kind::table)) {
    if (records != 0) return std::nullopt;
  } else if (kind == static_cast<std::uint8_t>(Kind::pulses)) {
    if (records != 1 && records != 2) return std::nullopt;
  } else {
    return std::nullopt;
  }
  Header h;
  h.kind = static_cast<Kind>(kind);
  h.records = records;
  h.run = get<std::uint32_t>(m.data() + 8);
  h.table_id = get<std::uint32_t>(m.data() + 12);
  h.sent_ns = get<std::int64_t>(m.data() + 16);
  h.rate_hz = get<std::uint16_t>(m.data() + 24);
  h.flags = get<std::uint16_t>(m.data() + 26);
  h.bytes = get<std::uint32_t>(m.data() + 28);
  if (h.table_id == 0 || (h.flags & ~kRigClock) != 0 || h.bytes != m.size() - kHeaderBytes) return std::nullopt;
  return h;
}

std::optional<Table> unpack_table(std::span<const std::byte> m) noexcept {
  try {
    const auto h = unpack_header(m);
    if (!h || h->kind != Kind::table) return std::nullopt;
    const std::string_view body(reinterpret_cast<const char*>(m.data() + kHeaderBytes), m.size() - kHeaderBytes);
    const Json j = Json::parse(body, nullptr, false);
    if (j.is_discarded()) return std::nullopt;
    auto table = table_from(j);
    if (!table || table_json(*table) != body || id_of(body) != h->table_id) return std::nullopt;
    return table;
  } catch (...) {  // out of memory, or a type nlohmann did not expect: refused either way
    return std::nullopt;
  }
}

bool unpack_record(const Layout& layout, std::span<const std::byte> m, std::size_t k, RecordView& out) noexcept {
  const auto h = unpack_header(m);
  if (!h || h->kind != Kind::pulses || h->table_id != layout.table_id()) return false;
  const std::size_t size = layout.record_bytes();
  if (h->bytes != h->records * size || k >= h->records || !sizes_match(layout, out)) return false;
  const std::byte* first = m.data() + kHeaderBytes;
  if (h->records == 2 && get<std::uint64_t>(first + kSet) <= get<std::uint64_t>(first + size + kSet)) return false;
  for (std::size_t i = 0; i < h->records; ++i)
    if (!record_ok(layout, first + i * size)) return false;
  read_record(layout, first + k * size, out);
  return true;
}

}  // namespace xspectator::message
