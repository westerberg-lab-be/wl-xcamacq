// A states file, read against the message's table, and an animal's usual.json (docs/contracts/states.md). The checks
// and their order are wl_xspectator/statesref.py's, so the two name the same setting for the same fault.

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

#include <unistd.h>

#include <nlohmann/json.hpp>
#include <toml++/toml.hpp>

#include "toml_json.hpp"
#include "xspectator/sha256.hpp"
#include "xspectator/states.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;
using Ordered = nlohmann::ordered_json;  // an object's keys in the file's order

constexpr const char* kShaking = "shaking";
constexpr std::size_t kMaxAnimalBytes = 64;

bool is_number(const auto& v) { return v.is_number() && std::isfinite(v.template get<double>()); }

std::string shown(double v) {
  std::ostringstream s;
  s << v;
  return s.str();
}

std::string hex(double v) {
  const auto bits = std::bit_cast<std::uint64_t>(v);
  std::string out;
  for (int shift = 60; shift >= 0; shift -= 4) out.push_back("0123456789abcdef"[bits >> shift & 0xF]);
  return out;
}

class Reader {
 public:
  Reader(std::string path, const message::Table& table) : path_(std::move(path)), table_(table) {}

  [[noreturn]] void fail(const std::string& key, const std::string& why) const {
    throw StatesError(path_ + ": " + key + ": " + why, key);
  }

  void check_keys(const Json& values, const std::string& where, const std::vector<std::string>& keys) const {
    if (!values.is_object()) fail(where, "is not a table");
    for (const auto& key : keys)
      if (!values.contains(key)) fail(where + "." + key, "is missing");
    for (const auto& [key, v] : values.items())  // in order of the alphabet
      if (std::find(keys.begin(), keys.end(), key) == keys.end()) fail(where + "." + key, "is unknown");
  }

  double number(const Json& values, const std::string& where, const char* key, std::optional<double> low,
                std::optional<double> above, std::optional<double> high) const {
    const Json& v = values.at(key);
    const std::string name = where + "." + key;
    if (!is_number(v)) fail(name, "is not a number");
    const double x = v.get<double>();
    if (low && x < *low) fail(name, "is below " + shown(*low));
    if (above && x <= *above) fail(name, "is not above " + shown(*above));
    if (high && x > *high) fail(name, "is above " + shown(*high));
    return x;
  }
  double above_0(const Json& values, const std::string& where, const char* key,
                 std::optional<double> high = std::nullopt) const {
    return number(values, where, key, std::nullopt, 0.0, high);
  }
  double share(const Json& values, const std::string& where, const char* key) const {
    return number(values, where, key, 0.0, std::nullopt, 1.0);
  }

  const Json& entries(const Json& values, const std::string& where, const char* key) const {
    const Json& v = values.at(key);
    if (!v.is_array() || v.empty()) fail(where + "." + key, "is not a list of one or more tables");
    return v;
  }

  std::size_t camera(const Json& values, const std::string& where) const {
    const Json& v = values.at("camera");
    for (std::size_t slot = 0; slot < table_.cameras.size(); ++slot)
      if (v.is_string() && v.get<std::string>() == table_.cameras[slot].role) return slot;
    fail(where + ".camera", "is not a camera's role in the table");
  }

  std::size_t keypoint(const Json& name, const std::string& where, std::size_t slot) const {
    const auto& names = table_.cameras[slot].keypoints;
    const auto it = name.is_string() ? std::find(names.begin(), names.end(), name.get<std::string>()) : names.end();
    if (it == names.end()) fail(where, "names no keypoint of " + table_.cameras[slot].role);
    return static_cast<std::size_t>(it - names.begin());
  }

  std::vector<std::size_t> keypoints(const Json& values, const std::string& where, const char* key, std::size_t slot,
                                     std::size_t count = 0) const {
    const Json& v = values.at(key);
    const std::string name = where + "." + key;
    if (!v.is_array() || v.empty() || (count && v.size() != count))
      fail(name, "is not a list of " + (count ? std::to_string(count) : "one or more") + " keypoint names");
    std::vector<std::size_t> out;
    for (const Json& n : v) out.push_back(keypoint(n, name, slot));
    for (std::size_t i = 0; i < out.size(); ++i)
      if (std::find(out.begin(), out.begin() + static_cast<std::ptrdiff_t>(i), out[i]) !=
          out.begin() + static_cast<std::ptrdiff_t>(i))
        fail(name, "names a keypoint twice");
    return out;
  }

 private:
  std::string path_;
  const message::Table& table_;
};

/// Whether the signal `name` is of this kind; its index.
std::optional<std::size_t> signal_of(const SignalSet& signals, const Json& name, RuleKind kind) {
  for (std::size_t r = 0; name.is_string() && r < signals.rules.size(); ++r)
    if (signals.rules[r].name == name.get<std::string>() && signals.rules[r].kind == kind) return r;
  return std::nullopt;
}

[[noreturn]] void refuse(const std::string& path, const std::string& why) { throw UsualError(path + ": " + why); }

bool is_animal(const std::string& id) {
  if (id.empty() || id.size() > kMaxAnimalBytes ||
      std::any_of(id.begin(), id.end(), [](unsigned char c) { return c < 0x20 || c == 0x7F; }))
    return false;
  try {
    return !Json(id).dump().empty();
  } catch (const Json::exception&) {  // not UTF-8
    return false;
  }
}

/// Every session of `animal`'s file; none if there is no file.
Usual read_usual(const std::string& path, const std::string& animal) {
  if (!is_animal(animal))
    refuse(path, "the animal's id asked for is not 1 to " + std::to_string(kMaxAnimalBytes) +
                     " bytes of UTF-8 without control characters");
  std::error_code error;
  const auto status = std::filesystem::symlink_status(path, error);
  if (status.type() == std::filesystem::file_type::not_found) return {};
  std::ifstream in(path, std::ios::binary);
  const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  const Ordered document = Ordered::parse(text, nullptr, false);
  if (!in || document.is_discarded()) refuse(path, "cannot be read as JSON");
  const auto need = [&](bool ok, const std::string& why) {
    if (!ok) refuse(path, why);
  };
  const auto holds = [](const Ordered& v, const char* a, const char* b) {
    return v.is_object() && v.size() == 2 && v.contains(a) && v.contains(b);
  };
  need(document.is_object() && document.size() == 3 && document.contains("v") && document.contains("animal") &&
           document.contains("sessions"),
       "does not hold v, animal and sessions alone");
  need(document["v"].is_number_integer() && document["v"] == 1, "v is not 1");
  need(document["animal"].is_string() && is_animal(document["animal"].get<std::string>()), "animal is not an id");
  need(document["animal"] == animal,
       "is of the animal '" + document["animal"].get<std::string>() + "', not of '" + animal + "'");
  need(document["sessions"].is_array(), "sessions is not a list");
  Usual usual;
  for (const Ordered& session : document["sessions"]) {
    const std::string where = "session " + std::to_string(usual.sessions.size());
    need(holds(session, "day", "sources"), where + " is not a day and its sources");
    need(session["day"].is_string() && is_day(session["day"].get<std::string>()), where + ": day is not YYYY-MM-DD");
    need(session["sources"].is_object(), where + ": sources is not an object");
    UsualSession read{session["day"].get<std::string>(), {}};
    for (const auto& [name, source] : session["sources"].items()) {
      need(holds(source, "settings", "minutes"), where + ": a source is not its settings and minutes");
      const Ordered& settings = source["settings"];
      const Ordered& minutes = source["minutes"];
      need(settings.is_string() && settings.get<std::string>().size() == 64 &&
               settings.get<std::string>().find_first_not_of("0123456789abcdef") == std::string::npos,
           where + ": settings is not 64 hex digits");
      need(minutes.is_array() && std::all_of(minutes.begin(), minutes.end(),
                                             [](const Ordered& m) { return is_number(m) && m.get<double>() >= 0; }),
           where + ": minutes are not numbers of 0 or more");
      read.sources.push_back({name, settings.get<std::string>(), minutes.get<std::vector<double>>()});
    }
    usual.sessions.push_back(std::move(read));
  }
  return usual;
}

}  // namespace

bool is_day(const std::string& text) noexcept {
  bool ok = text.size() == 10;
  for (std::size_t i = 0; ok && i < text.size(); ++i)
    ok = i == 4 || i == 7 ? text[i] == '-' : text[i] >= '0' && text[i] <= '9';
  return ok;
}

StateSet load_states(const std::string& path, const message::Table& table, const SignalSet& signals) {
  const SoundSettings& sound = signals.sound;
  const Reader r(path, table);
  Json document;
  try {
    document = detail::to_json(toml::parse_file(path));
  } catch (const toml::parse_error& e) {
    throw StatesError(path + ": is not TOML: " + std::string(e.description()), "");
  }
  for (const char* key : {"drowsy", "restless"})
    if (!document.contains(key)) r.fail(key, "is missing");
  for (const auto& [key, v] : document.items())
    if (key != "drowsy" && key != "restless" && key != "looking_away")
      r.fail(key, "is unknown: a states file holds [drowsy], [restless] and [looking_away]");

  StateSet set;
  for (std::size_t slot = 0; slot < table.cameras.size(); ++slot)
    set.keypoints[slot] = table.cameras[slot].keypoints.size();
  set.features = table.sound.size();
  set.signals = table.signals;
  set.faces = face_slots(table);

  const Json& drowsy = document.at("drowsy");
  r.check_keys(drowsy, "drowsy", {"ratio", "hold_s", "lids"});
  set.ratio = r.above_0(drowsy, "drowsy", "ratio");
  set.drowsy_hold_s = r.above_0(drowsy, "drowsy", "hold_s", 3600.0);
  for (const Json& entry : r.entries(drowsy, "drowsy", "lids")) {
    const std::string where = "drowsy.lids." + std::to_string(set.lids.size());
    r.check_keys(entry, where, {"camera", "upper", "lower", "reference", "floor"});
    Lids eye;
    eye.slot = r.camera(entry, where);
    eye.camera = table.cameras[eye.slot].role;
    eye.upper = r.keypoint(entry.at("upper"), where + ".upper", eye.slot);
    eye.lower = r.keypoint(entry.at("lower"), where + ".lower", eye.slot);
    if (eye.upper == eye.lower) r.fail(where + ".lower", "is the upper lid's keypoint");
    const auto reference = r.keypoints(entry, where, "reference", eye.slot, 2);
    eye.reference = {reference[0], reference[1]};
    eye.floor = r.share(entry, where, "floor");
    set.lids.push_back(eye);
  }

  const Json& restless = document.at("restless");
  r.check_keys(restless, "restless", {"hold_s", "k", "spread_least", "today_min", "sessions", "shaking", "movement"});
  set.restless_hold_s = r.above_0(restless, "restless", "hold_s", 3600.0);
  set.k = r.above_0(restless, "restless", "k");
  set.spread_least = r.above_0(restless, "restless", "spread_least");
  set.today_min = r.above_0(restless, "restless", "today_min", 1440.0);
  if (set.today_min * 60 < set.restless_hold_s) r.fail("restless.today_min", "is shorter than one hold_s");
  const Json& sessions = restless.at("sessions");
  if (!sessions.is_number_integer() || sessions < 1 || sessions > 1000)
    r.fail("restless.sessions", "is not a whole number from 1 to 1000");
  set.sessions = sessions.get<std::size_t>();
  const Json& shaking = restless.at("shaking");
  if (!shaking.is_boolean()) r.fail("restless.shaking", "is not true or false");
  if (shaking.get<bool>()) {
    const auto it = std::find(table.sound.begin(), table.sound.end(), kShaking);
    if (it == table.sound.end()) r.fail("restless.shaking", "is true, but the table has no sound feature shaking");
    set.shaking = static_cast<std::size_t>(it - table.sound.begin());
  }
  const std::string hold_line = "hold_s " + hex(set.restless_hold_s) + "\n";
  set.shaking_settings = sha256_hex("shaking 1\n" + hold_line + "shaking_high_pass_hz " +
                                    hex(sound.shaking_high_pass_hz) + "\nwindow_ms " + hex(sound.window_ms) + "\n");
  for (const Json& entry : r.entries(restless, "restless", "movement")) {
    const std::string where = "restless.movement." + std::to_string(set.movement.size());
    r.check_keys(entry, where, {"name", "camera", "keypoints", "reference", "window_ms", "floor"});
    Movement m;
    const Json& name = entry.at("name");
    if (name.is_string()) m.name = name.get<std::string>();
    if (m.name.empty() || m.name.size() > message::kMaxNameBytes ||
        std::any_of(m.name.begin(), m.name.end(), [](unsigned char c) { return c < 0x20 || c == 0x7F; }))
      r.fail(where + ".name", "is not a name of 1 to " + std::to_string(message::kMaxNameBytes) +
                                  " bytes without control characters");
    const auto others = [&](auto same) { return std::any_of(set.movement.begin(), set.movement.end(), same); };
    if (m.name == kShaking || others([&](const Movement& o) { return o.name == m.name; }))
      r.fail(where + ".name", "is another source's name");
    m.slot = r.camera(entry, where);
    if (others([&](const Movement& o) { return o.slot == m.slot; }))
      r.fail(where + ".camera", "is another movement's camera");
    m.keypoints = r.keypoints(entry, where, "keypoints", m.slot);
    const auto reference = r.keypoints(entry, where, "reference", m.slot, 2);
    m.reference = {reference[0], reference[1]};
    m.window_ms = r.above_0(entry, where, "window_ms", 60000.0);
    m.floor = r.share(entry, where, "floor");
    const message::CameraEntry& camera = table.cameras[m.slot];
    std::string text = "movement 1\n" + hold_line + "camera " + camera.role + "\nmodel " + camera.model + "\n";
    for (std::size_t k : m.keypoints) text += "keypoint " + camera.keypoints[k] + "\n";
    for (std::size_t k : m.reference) text += "reference " + camera.keypoints[k] + "\n";
    m.settings = sha256_hex(text + "window_ms " + hex(m.window_ms) + "\nfloor " + hex(m.floor) + "\n");
    set.movement.push_back(std::move(m));
  }

  if (!document.contains("looking_away")) return set;
  const Json& away = document.at("looking_away");
  r.check_keys(away, "looking_away", {"hold_s", "facing", "turned"});
  LookingAway from;
  from.hold_s = r.above_0(away, "looking_away", "hold_s", 3600.0);
  const auto facing = signal_of(signals, away.at("facing"), RuleKind::facing);
  if (!facing) r.fail("looking_away.facing", "names no facing signal of the signal file");
  from.facing = *facing;
  const Json& turned = away.at("turned");
  std::vector<std::size_t> sides;
  for (std::size_t i = 0; turned.is_array() && i < turned.size(); ++i)
    if (const auto found = signal_of(signals, turned[i], RuleKind::turned)) sides.push_back(*found);
  if (!turned.is_array() || turned.size() != 2 || sides.size() != 2 ||
      signals.rules[sides[0]].side == signals.rules[sides[1]].side)
    r.fail("looking_away.turned", "is not two turned signals of the signal file, one a side");
  from.turned = {sides[0], sides[1]};
  set.area = signals.rules[from.facing].polygon;
  set.looking_away = from;
  return set;
}

Usual load_usual(const std::string& path, const StateSet& set, const std::string& animal) {
  Usual usual = read_usual(path, animal);
  const std::size_t more = usual.sessions.size() - std::min(usual.sessions.size(), set.sessions);
  usual.sessions.erase(usual.sessions.begin(), usual.sessions.begin() + static_cast<std::ptrdiff_t>(more));
  return usual;
}

void save_usual(const std::string& path, const Usual& usual, const std::string& animal) {
  read_usual(path, animal);  // throws rather than let a broken file, or another animal's, be replaced
  Ordered document = {{"v", 1}, {"animal", animal}, {"sessions", Ordered::array()}};
  for (const UsualSession& session : usual.sessions) {
    Ordered sources = Ordered::object();
    for (const UsualSource& source : session.sources)
      sources[source.name] = {{"settings", source.settings}, {"minutes", source.minutes}};
    document["sessions"].push_back({{"day", session.day}, {"sources", std::move(sources)}});
  }
  const std::string text = document.dump() + "\n";
  const std::string beside = path + ".new";
  std::FILE* file = std::fopen(beside.c_str(), "wb");
  if (!file) refuse(beside, "cannot be written");
  bool ok = std::fwrite(text.data(), 1, text.size(), file) == text.size();
  ok = std::fflush(file) == 0 && ok;
  ok = ::fsync(::fileno(file)) == 0 && ok;  // on the disk before it takes the old one's place
  ok = std::fclose(file) == 0 && ok;
  if (!ok) refuse(beside, "cannot be written");
  std::error_code error;
  std::filesystem::rename(beside, path, error);
  if (error) refuse(path, "cannot be replaced: " + error.message());
}

}  // namespace xspectator
