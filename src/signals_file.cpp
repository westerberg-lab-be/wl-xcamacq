// A signal file, read against the message's table (docs/contracts/signals.md, "The signal file"). The checks, their
// order and their words are wl_xspectator/signalsref.py's `load`, so the two name the same setting for the same fault.

#include <algorithm>
#include <cmath>
#include <functional>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>
#include <toml++/toml.hpp>

#include "toml_json.hpp"
#include "xspectator/signals.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;

constexpr const char* kSoundKeys[] = {"window_ms", "shaking_high_pass_hz", "sentinel_tolerance_v", "sentinel_hold_ms"};
constexpr const char* kHeadKeys[] = {"likelihood_floor", "point_px", "points_least", "far_off", "rounds_most"};
constexpr const char* kBandKeys[] = {"band1_low_hz", "band1_high_hz", "band2_low_hz", "band2_high_hz"};

struct KindKeys {
  const char* kind;
  RuleKind value;
  std::vector<const char*> keys;
};
const std::vector<KindKeys>& kinds() {
  static const std::vector<KindKeys> k = {
      {"inside", RuleKind::inside, {"camera", "keypoint", "polygon", "floor", "on_after_ms", "off_after_ms"}},
      {"apart", RuleKind::apart, {"camera", "keypoints", "reference", "ratio", "floor", "on_after_ms", "off_after_ms"}},
      {"seen", RuleKind::seen, {"camera", "keypoint", "floor", "on_after_ms", "off_after_ms"}},
      {"present", RuleKind::present, {"camera", "keypoints", "share", "floor", "on_after_ms", "off_after_ms"}},
      {"moving", RuleKind::moving,
       {"camera", "keypoints", "reference", "window_ms", "speed", "floor", "on_after_ms", "off_after_ms"}},
      {"sound", RuleKind::sound, {"feature", "above", "on_after_ms", "off_after_ms"}},
      {"any", RuleKind::any, {"of", "on_after_ms", "off_after_ms"}},
      {"all", RuleKind::all, {"of", "on_after_ms", "off_after_ms"}},
      {"facing", RuleKind::facing, {"area", "error_most", "on_after_ms", "off_after_ms"}},
      {"head_still", RuleKind::head_still,
       {"within_mm", "within_deg", "for_ms", "error_most", "on_after_ms", "off_after_ms"}},
      {"head_in", RuleKind::head_in, {"box", "error_most", "on_after_ms", "off_after_ms"}},
      {"head_turning", RuleKind::head_turning,
       {"faster_deg_s", "window_ms", "way", "error_most", "on_after_ms", "off_after_ms"}},
      {"turned", RuleKind::turned, {"side", "from_deg", "last_ms", "error_most", "on_after_ms", "off_after_ms"}},
  };
  return k;
}

bool is_number(const Json& v) { return v.is_number() && std::isfinite(v.get<double>()); }

std::string shown(double v) {
  std::ostringstream s;
  s << v;
  return s.str();
}

std::string quoted(const Json& v) { return v.is_string() ? "'" + v.get<std::string>() + "'" : v.dump(); }

class Reader {
 public:
  Reader(std::string path, const message::Table& table) : path_(std::move(path)), table_(table) {
    std::size_t offset = 0;
    for (const auto& c : table_.cameras) {
      offsets_.push_back(offset);
      offset += c.keypoints.size();
    }
  }

  [[noreturn]] void fail(const std::string& key, const std::string& why) const {
    throw SignalsError(path_ + ": " + key + ": " + why, key);
  }

  struct Range {
    std::optional<double> low, high, above, below;
  };
  // Made by name, not by designated initializers: g++ 13 warns at those that leave a member out.
  static Range at_least(double low) {
    Range r;
    r.low = low;
    return r;
  }
  static Range more_than(double above, std::optional<double> high = std::nullopt) {
    Range r;
    r.above = above;
    r.high = high;
    return r;
  }
  static Range between(double low, double high) {
    Range r = at_least(low);
    r.high = high;
    return r;
  }
  double number(const Json& values, const std::string& where, const char* key, Range r) const {
    const Json& v = values.at(key);
    const std::string name = where + "." + key;
    if (!is_number(v)) fail(name, "is not a number");
    const double x = v.get<double>();
    if (r.low && x < *r.low) fail(name, "is below " + shown(*r.low));
    if (r.high && x > *r.high) fail(name, "is above " + shown(*r.high));
    if (r.above && x <= *r.above) fail(name, "is not above " + shown(*r.above));
    if (r.below && x >= *r.below) fail(name, "is not below " + shown(*r.below));
    return x;
  }

  SoundSettings sound(const Json& document) const {
    if (!document.contains("sound")) fail("sound", "is missing");
    const Json& values = document.at("sound");
    if (!values.is_object()) fail("sound", "is not a table");
    for (const char* key : kSoundKeys)
      if (!values.contains(key)) fail(std::string("sound.") + key, "is missing");
    std::vector<std::string> unknown;
    for (const auto& [key, v] : values.items()) {
      const auto known = [&](const char* k) { return key == k; };
      if (std::none_of(std::begin(kSoundKeys), std::end(kSoundKeys), known) &&
          std::none_of(std::begin(kBandKeys), std::end(kBandKeys), known))
        unknown.push_back(key);
    }
    std::sort(unknown.begin(), unknown.end());
    if (!unknown.empty()) fail("sound." + unknown.front(), "is unknown");
    SoundSettings s;
    s.window_ms = number(values, "sound", "window_ms", more_than(0.0));
    s.shaking_high_pass_hz = number(values, "sound", "shaking_high_pass_hz", at_least(0.0));
    s.sentinel_tolerance_v = number(values, "sound", "sentinel_tolerance_v", more_than(0.0));
    s.sentinel_hold_ms = number(values, "sound", "sentinel_hold_ms", more_than(0.0));
    for (int b = 1; b <= 2; ++b) {
      const std::string low_key = "band" + std::to_string(b) + "_low_hz", high_key = "band" + std::to_string(b) + "_high_hz";
      if (values.contains(low_key) != values.contains(high_key))
        fail("sound." + (values.contains(low_key) ? high_key : low_key), "is missing: a band has both edges or none");
      if (!values.contains(low_key)) continue;
      const double low = number(values, "sound", low_key.c_str(), at_least(0.0));
      const double high = number(values, "sound", high_key.c_str(), more_than(low));
      (b == 1 ? s.band1 : s.band2) = std::array<double, 2>{low, high};
    }
    return s;
  }

  /// `[pairs]`'s `floor` and `far_off`; neither with no `[pairs]`: PairPoints refuses that when it needs them.
  void pair_settings(const Json& document, SignalSet& set) const {
    if (!document.contains("pairs")) return;
    const Json& values = document.at("pairs");
    if (!values.is_object()) fail("pairs", "is not a table");
    for (const char* key : {"floor", "far_off"})
      if (!values.contains(key)) fail(std::string("pairs.") + key, "is missing");
    for (const auto& [key, v] : values.items())  // in the order of their names
      if (key != "floor" && key != "far_off") fail("pairs." + key, "is unknown");
    set.pairs_floor = number(values, "pairs", "floor", between(0.0, 1.0));
    set.pairs_far_off = number(values, "pairs", "far_off", more_than(0.0));
  }

  /// `[head]`, or nothing without it: HeadFit then has no head.
  std::optional<HeadSettings> head_settings(const Json& document) const {
    if (!document.contains("head")) return std::nullopt;
    const Json& values = document.at("head");
    if (!values.is_object()) fail("head", "is not a table");
    for (const char* key : kHeadKeys)
      if (!values.contains(key)) fail(std::string("head.") + key, "is missing");
    for (const auto& [key, v] : values.items())  // in the order of their names
      if (std::none_of(std::begin(kHeadKeys), std::end(kHeadKeys), [&](const char* k) { return key == k; }))
        fail("head." + key, "is unknown");
    const auto whole = [&](const char* key, double low, double high) {
      const double x = number(values, "head", key, between(low, high));
      if (x != std::floor(x)) fail(std::string("head.") + key, "is not a whole number");
      return x;
    };
    HeadSettings s;
    s.likelihood_floor = number(values, "head", "likelihood_floor", between(0.0, 1.0));
    s.point_px = number(values, "head", "point_px", more_than(0.0));
    s.points_least = static_cast<std::size_t>(
        whole("points_least", static_cast<double>(kLeastHeadPoints), static_cast<double>(message::kMaxKeypoints)));
    s.far_off = number(values, "head", "far_off", more_than(kPullsLess));
    s.rounds_most = static_cast<int>(whole("rounds_most", 1, kMostRounds));
    return s;
  }

  /// The names a camera (a role) or a pair offers, and where a camera's keypoints begin among all of them.
  std::pair<const std::vector<std::string>*, std::optional<std::size_t>> names_of(const std::string& camera) const {
    for (const auto& c : table_.cameras)
      if (c.role == camera) return {&c.keypoints, offsets_[c.slot]};
    for (const auto& p : table_.pairs)
      if (p.name == camera) return {&p.points, std::nullopt};
    return {nullptr, std::nullopt};
  }

  std::size_t keypoint(const std::string& where, const char* key, const Json& name, const std::string& camera) const {
    const auto [names, offset] = names_of(camera);
    const auto it = name.is_string() ? std::find(names->begin(), names->end(), name.get<std::string>()) : names->end();
    if (it == names->end()) fail(where + "." + key, "names no keypoint of " + camera + ": " + quoted(name));
    return static_cast<std::size_t>(it - names->begin()) + offset.value_or(0);
  }

  std::vector<std::size_t> keypoint_list(const std::string& where, const char* key, const Json& values,
                                         const std::string& camera, std::size_t count) const {
    const Json& v = values.at(key);
    if (!v.is_array() || v.empty() || (count && v.size() != count))
      fail(where + "." + key, "is not a list of " + (count ? std::to_string(count) : "one or more") + " keypoint names");
    std::set<std::string> seen;
    for (const Json& n : v) seen.insert(n.is_string() ? n.get<std::string>() : n.dump());
    if (seen.size() != v.size()) fail(where + "." + key, "names a keypoint twice");
    std::vector<std::size_t> out;
    for (const Json& n : v) out.push_back(keypoint(where, key, n, camera));
    return out;
  }

  Rule rule(const std::string& name, const Json& values, const std::vector<std::string>& names) const {
    const std::string where = "signal." + name;
    if (!values.is_object()) fail(where, "is not a table");
    if (!values.contains("kind")) fail(where + ".kind", "is missing");
    const Json& kind_value = values.at("kind");
    const auto& all = kinds();
    const auto found = std::find_if(all.begin(), all.end(), [&](const KindKeys& k) {
      return kind_value.is_string() && kind_value.get<std::string>() == k.kind;
    });
    if (found == all.end()) {
      std::string known;
      for (const KindKeys& k : all) known += (known.empty() ? "" : ", ") + std::string(k.kind);
      fail(where + ".kind", "is not one of " + known + ": " + quoted(kind_value));
    }
    const auto has = [&](const char* role) {
      return std::any_of(table_.cameras.begin(), table_.cameras.end(), [&](const auto& c) { return c.role == role; });
    };
    if (found->value == RuleKind::turned && !(has("face_left") && has("face_right")))
      fail(where + ".kind", "needs both side face cameras in the table");
    if (reads_head(found->value) && face_slots(table_).empty()) fail(where + ".kind", "needs a face camera in the table");
    for (const char* key : found->keys)
      if (!values.contains(key)) fail(where + "." + key, "is missing");
    std::vector<std::string> unknown;
    for (const auto& [key, v] : values.items())
      if (key != "kind" && std::none_of(found->keys.begin(), found->keys.end(), [&](const char* k) { return key == k; }))
        unknown.push_back(key);
    std::sort(unknown.begin(), unknown.end());
    if (!unknown.empty()) fail(where + "." + unknown.front(), "is unknown");

    Rule r;
    r.name = name;
    r.kind = found->value;
    std::string camera;
    for (const char* key_c : found->keys) {
      const std::string key = key_c;
      const Json& v = values.at(key);
      if (key == "camera") {
        camera = v.is_string() ? v.get<std::string>() : std::string();
        if (!v.is_string() || !names_of(camera).first)
          fail(where + ".camera", "is not a camera's role or a pair's name in the table: " + quoted(v));
        r.pair = !names_of(camera).second.has_value();
        r.slot = -1;
        for (const auto& c : table_.cameras)
          if (c.role == camera) r.slot = c.slot;
      } else if (key == "keypoint") {
        r.keypoints.assign(1, keypoint(where, key_c, v, camera));  // g++ 13 misreads = {one} with the sanitizers on
      } else if (key == "keypoints") {
        r.keypoints = keypoint_list(where, key_c, values, camera, r.kind == RuleKind::apart ? 2 : 0);
      } else if (key == "reference") {
        const auto ref = keypoint_list(where, key_c, values, camera, 2);
        r.reference = {ref[0], ref[1]};
      } else if (key == "polygon" || key == "area") {
        bool ok = v.is_array() && v.size() >= 3;
        for (std::size_t i = 0; ok && i < v.size(); ++i)
          ok = v[i].is_array() && v[i].size() == 2 && is_number(v[i][0]) && is_number(v[i][1]);
        if (!ok) fail(where + "." + key, "is not a list of three or more [x, y] corners");
        for (const Json& p : v) r.polygon.push_back({p[0].get<double>(), p[1].get<double>()});
      } else if (key == "feature") {
        const auto it = v.is_string() ? std::find(table_.sound.begin(), table_.sound.end(), v.get<std::string>())
                                      : table_.sound.end();
        if (it == table_.sound.end()) fail(where + ".feature", "is not a sound feature of the table: " + quoted(v));
        r.feature = static_cast<std::size_t>(it - table_.sound.begin());
        r.band = feature_band(*it);
      } else if (key == "of") {
        bool ok = v.is_array() && !v.empty();
        for (std::size_t i = 0; ok && i < v.size(); ++i) ok = v[i].is_string();
        if (!ok) fail(where + ".of", "is not a list of one or more signal names");
        std::set<std::string> seen;
        for (const Json& n : v) seen.insert(n.get<std::string>());
        if (seen.size() != v.size()) fail(where + ".of", "names a signal twice");
        for (const Json& n : v) {
          const std::string other = n.get<std::string>();
          const auto it = std::find(names.begin(), names.end(), other);
          if (other == name || it == names.end()) fail(where + ".of", "names no other signal of the file: '" + other + "'");
          r.of.push_back(static_cast<std::size_t>(it - names.begin()));
        }
      } else if (key == "floor") {
        r.floor = number(values, where, key_c, between(0.0, 1.0));
      } else if (key == "on_after_ms") {
        r.on_after_ms = number(values, where, key_c, at_least(0.0));
      } else if (key == "off_after_ms") {
        r.off_after_ms = number(values, where, key_c, at_least(0.0));
      } else if (key == "ratio") {
        r.ratio = number(values, where, key_c, at_least(0.0));
      } else if (key == "speed") {
        r.speed = number(values, where, key_c, at_least(0.0));
      } else if (key == "share") {
        r.share = number(values, where, key_c, more_than(0.0, 1.0));
      } else if (key == "window_ms" && r.kind == RuleKind::head_turning) {
        r.window_ms = number(values, where, key_c, more_than(0.0, kMostWindowMs));
      } else if (key == "for_ms" || key == "last_ms") {
        (key == "for_ms" ? r.for_ms : r.last_ms) = number(values, where, key_c, more_than(0.0, kMostWindowMs));
      } else if (key == "error_most") {
        r.error_most = number(values, where, key_c, more_than(0.0));
      } else if (key == "within_mm") {
        r.within_mm = number(values, where, key_c, more_than(0.0));
      } else if (key == "within_deg") {
        r.within_deg = number(values, where, key_c, more_than(0.0));
      } else if (key == "faster_deg_s") {
        r.faster_deg_s = number(values, where, key_c, more_than(0.0));
      } else if (key == "from_deg") {
        r.from_deg = number(values, where, key_c, more_than(0.0, 180.0));
      } else if (key == "way") {
        if (v == "any") r.way = Way::any;
        else if (v == "toward") r.way = Way::toward;
        else if (v == "away") r.way = Way::away;
        else fail(where + ".way", "is not one of any, toward, away: " + quoted(v));
      } else if (key == "side") {
        if (v == "left") r.side = page::Side::left;
        else if (v == "right") r.side = page::Side::right;
        else fail(where + ".side", "is not one of left, right: " + quoted(v));
      } else if (key == "box") {
        bool ok = v.is_array() && v.size() == 2;
        for (std::size_t i = 0; ok && i < 2; ++i)
          ok = v[i].is_array() && v[i].size() == 3 && std::all_of(v[i].begin(), v[i].end(), is_number);
        for (std::size_t i = 0; ok && i < 3; ++i) {
          const double a = v[0][i].get<double>(), b = v[1][i].get<double>();
          ok = a != b;
          r.box[0][i] = std::min(a, b);
          r.box[1][i] = std::max(a, b);
        }
        if (!ok) fail(where + ".box", "is not two [x, y, z] corners that differ in x, y and z");
      } else if (key == "window_ms") {
        r.window_ms = number(values, where, key_c, more_than(0.0));
      } else if (key == "above") {
        r.above = number(values, where, key_c, {});
      }
    }
    return r;
  }

 private:
  std::string path_;
  const message::Table& table_;
  std::vector<std::size_t> offsets_;
};

std::vector<std::size_t> evaluation_order(const Reader& reader, const std::vector<Rule>& rules) {
  for (std::size_t start = 0; start < rules.size(); ++start) {
    std::set<std::size_t> seen;
    std::vector<std::size_t> stack(rules[start].of.begin(), rules[start].of.end());
    while (!stack.empty()) {
      const std::size_t r = stack.back();
      stack.pop_back();
      if (r == start) reader.fail("signal." + rules[start].name + ".of", "goes round in a circle");
      if (seen.insert(r).second) stack.insert(stack.end(), rules[r].of.begin(), rules[r].of.end());
    }
  }
  std::vector<std::size_t> order;
  std::vector<bool> placed(rules.size(), false);
  std::function<void(std::size_t)> place = [&](std::size_t r) {
    if (placed[r]) return;
    for (std::size_t other : rules[r].of) place(other);
    placed[r] = true;
    order.push_back(r);
  };
  for (std::size_t r = 0; r < rules.size(); ++r) place(r);
  return order;
}

}  // namespace

SignalSet load_signals(const std::string& path, const message::Table& table) {
  Reader reader(path, table);
  Json document;
  try {
    document = detail::to_json(toml::parse_file(path));
  } catch (const toml::parse_error& e) {
    throw SignalsError(path + ": is not TOML: " + std::string(e.description()), "");
  }
  std::vector<std::string> unknown;
  for (const auto& [key, v] : document.items())
    if (key != "sound" && key != "signal" && key != "pairs" && key != "head") unknown.push_back(key);
  std::sort(unknown.begin(), unknown.end());
  if (!unknown.empty()) reader.fail(unknown.front(), "is unknown: a signal file holds [sound], [pairs], [head] and [signal.<name>]");
  SignalSet set;
  set.sound = reader.sound(document);
  reader.pair_settings(document, set);
  set.head = reader.head_settings(document);
  const Json defined = document.contains("signal") ? document.at("signal") : Json::object();
  if (!defined.is_object()) reader.fail("signal", "is not a table of signals");
  const std::vector<std::string>& names = table.signals;
  for (const auto& name : names)
    if (!defined.contains(name)) reader.fail("signal." + name, "is in the table but not in the file");
  std::vector<std::string> extra;
  for (const auto& [key, v] : defined.items())
    if (std::find(names.begin(), names.end(), key) == names.end()) extra.push_back(key);
  std::sort(extra.begin(), extra.end());
  if (!extra.empty()) reader.fail("signal." + extra.front(), "is not in the table");
  for (const auto& name : names) set.rules.push_back(reader.rule(name, defined.at(name), names));
  set.order = evaluation_order(reader, set.rules);
  for (const auto& c : table.cameras) set.keypoints += c.keypoints.size();
  set.features = table.sound.size();
  set.table = table;
  return set;
}

}  // namespace xspectator
