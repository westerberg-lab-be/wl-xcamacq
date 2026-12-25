// The model folder's `model.json` (docs/contracts/model-folder.md). Every field is required and checked here, once,
// when a model is loaded; a field that is missing or wrong is refused by its name. wl_xspectator/poseref.py's
// `load_model` holds the same rules.

#include <cmath>
#include <filesystem>
#include <fstream>
#include <limits>
#include <set>
#include <sstream>
#include <string>
#include <utility>

#include <nlohmann/json.hpp>

#include "xspectator/message.hpp"
#include "xspectator/pose.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;

// The fields of model.json, in the contract's order. Nothing else may be in it.
constexpr const char* kFields[] = {
    "name",          "version",       "animal",       "starting_model", "dlc_version", "backbone",
    "onnx_from",     "input_width",   "input_height", "channels",       "mean",        "std",
    "stride",        "locref_scale",  "apply_sigmoid", "clip_scores",   "heatmap_width", "heatmap_height",
    "bodyparts",     "slots"};

constexpr int kMaxSide = 8192;  // pixels or heatmap cells a side: a guard against a misread number, not a camera's

class Reader {
 public:
  Reader(std::string file) : file_(std::move(file)) {}

  [[noreturn]] void refuse(const std::string& field, const std::string& why) const {
    throw PoseError(file_ + ": field '" + field + "' " + why, field);
  }

  const Json& at(const Json& j, const std::string& key, const std::string& field) const {
    if (!j.is_object() || !j.contains(key)) refuse(field, "is missing");
    return j.at(key);
  }

  std::string text(const Json& j, const std::string& key, const std::string& field, std::size_t most) const {
    return text_of(at(j, key, field), field, most);
  }

  std::string text_of(const Json& v, const std::string& field, std::size_t most) const {
    if (!v.is_string()) refuse(field, "must be a string");
    const auto s = v.get<std::string>();
    if (s.empty()) refuse(field, "must not be empty");
    if (s.size() > most) refuse(field, "is longer than " + std::to_string(most) + " bytes");
    for (unsigned char c : s)
      if (c < 0x20 || c == 0x7F) refuse(field, "holds a control character");
    return s;
  }

  int whole(const Json& j, const std::string& key, int least, int most) const {
    const Json& v = at(j, key, key);
    if (!v.is_number_integer()) refuse(key, "must be a whole number");
    const auto n = v.get<std::int64_t>();
    if (n < least || n > most)
      refuse(key, "must be from " + std::to_string(least) + " to " + std::to_string(most));
    return static_cast<int>(n);
  }

  double positive(const Json& j, const std::string& key) const {
    const Json& v = at(j, key, key);
    if (!v.is_number() || v.is_boolean()) refuse(key, "must be a number");
    const double d = v.get<double>();
    if (!std::isfinite(d) || d <= 0) refuse(key, "must be a finite number above 0");
    return d;
  }

  bool flag(const Json& j, const std::string& key) const {
    const Json& v = at(j, key, key);
    if (!v.is_boolean()) refuse(key, "must be true or false");
    return v.get<bool>();
  }

  std::vector<float> per_channel(const Json& j, const std::string& key, int channels, bool above_zero) const {
    const Json& v = at(j, key, key);
    if (!v.is_array() || v.size() != static_cast<std::size_t>(channels))
      refuse(key, "must be a list of " + std::to_string(channels) + " numbers, one per channel");
    std::vector<float> out;
    for (const Json& e : v) {
      if (!e.is_number() || e.is_boolean()) refuse(key, "must hold numbers only");
      const double d = e.get<double>();
      if (!std::isfinite(d) || (above_zero && d <= 0)) refuse(key, above_zero ? "must be above 0" : "must be finite");
      out.push_back(static_cast<float>(d));
    }
    return out;
  }

  std::vector<std::string> names(const Json& j, const std::string& key, const std::string& field,
                                 std::size_t most) const {
    const Json& v = at(j, key, field);
    if (!v.is_array()) refuse(field, "must be a list of names");
    if (v.size() > most) refuse(field, "holds more than " + std::to_string(most) + " names");
    std::vector<std::string> out;
    std::set<std::string> seen;
    for (std::size_t i = 0; i < v.size(); ++i) {
      const std::string where = field + "[" + std::to_string(i) + "]";
      auto s = text_of(v[i], where, message::kMaxNameBytes);
      if (!seen.insert(s).second) refuse(field, "names '" + s + "' twice");
      out.push_back(std::move(s));
    }
    return out;
  }

 private:
  std::string file_;
};

}  // namespace

std::size_t ModelFacts::keypoints() const noexcept {
  std::size_t n = 0;
  for (const auto& s : slots) n += s.names.size();
  return n;
}

std::size_t ModelFacts::offset(int slot) const noexcept {
  std::size_t n = 0;
  for (int k = 0; k < slot && k < static_cast<int>(kSlots); ++k) n += slots[static_cast<std::size_t>(k)].names.size();
  return n;
}

ModelFacts load_model(const std::string& dir) {
  const auto path = std::filesystem::path(dir) / "model.json";
  const Reader r(path.string());
  std::ifstream in(path, std::ios::binary);
  if (!in) throw PoseError(path.string() + ": cannot be read", "model.json");
  std::stringstream text;
  text << in.rdbuf();
  const Json j = Json::parse(text.str(), nullptr, false);
  if (j.is_discarded() || !j.is_object()) throw PoseError(path.string() + ": is not a JSON object", "model.json");

  for (const auto& [key, value] : j.items()) {
    bool known = false;
    for (const char* f : kFields) known = known || key == f;
    if (!known) r.refuse(key, "is not a field of the model folder's contract");
  }

  ModelFacts m;
  m.name = r.text(j, "name", "name", message::kMaxModelBytes);
  m.version = r.text(j, "version", "version", message::kMaxModelBytes);
  if (m.model().size() > message::kMaxModelBytes)
    r.refuse("version", "makes \"<name>@<version>\" longer than " + std::to_string(message::kMaxModelBytes) + " bytes");
  m.animal = r.text(j, "animal", "animal", 64);
  m.starting_model = r.text(j, "starting_model", "starting_model", 256);
  m.dlc_version = r.text(j, "dlc_version", "dlc_version", 64);
  m.backbone = r.text(j, "backbone", "backbone", 128);
  m.onnx_from = r.text(j, "onnx_from", "onnx_from", 64);
  if (m.onnx_from != "torch.onnx" && m.onnx_from != "deeplabcut")
    r.refuse("onnx_from", "must be \"torch.onnx\" or \"deeplabcut\"");
  m.input_width = r.whole(j, "input_width", 1, kMaxSide);
  m.input_height = r.whole(j, "input_height", 1, kMaxSide);
  m.channels = r.whole(j, "channels", 1, 3);
  if (m.channels == 2) r.refuse("channels", "must be 1 or 3");
  m.mean = r.per_channel(j, "mean", m.channels, false);
  m.std = r.per_channel(j, "std", m.channels, true);
  m.stride = r.positive(j, "stride");
  m.locref_scale = r.positive(j, "locref_scale");
  m.apply_sigmoid = r.flag(j, "apply_sigmoid");
  m.clip_scores = r.flag(j, "clip_scores");
  if (!m.apply_sigmoid && !m.clip_scores)
    r.refuse("clip_scores", "must be true when apply_sigmoid is false: a likelihood is sent from 0 to 1");
  m.heatmap_width = r.whole(j, "heatmap_width", 1, kMaxSide);
  m.heatmap_height = r.whole(j, "heatmap_height", 1, kMaxSide);
  m.bodyparts = r.names(j, "bodyparts", "bodyparts", 1024);
  if (m.bodyparts.empty()) r.refuse("bodyparts", "must name at least one keypoint");

  const Json& slots = r.at(j, "slots", "slots");
  if (!slots.is_array() || slots.size() != kSlots) r.refuse("slots", "must be a list of " + std::to_string(kSlots) + ", slot k at index k");
  std::set<std::string> roles;
  for (std::size_t k = 0; k < kSlots; ++k) {
    const std::string where = "slots[" + std::to_string(k) + "]";
    const Json& s = slots[k];
    if (!s.is_object()) r.refuse(where, "must be an object with role and keypoints");
    for (const auto& [key, value] : s.items())
      if (key != "role" && key != "keypoints") r.refuse(where + "." + key, "is not a field of a slot");
    auto& out = m.slots[k];
    out.role = r.text(s, "role", where + ".role", message::kMaxNameBytes);
    if (!roles.insert(out.role).second) r.refuse(where + ".role", "is another slot's role too");
    out.names = r.names(s, "keypoints", where + ".keypoints", message::kMaxKeypoints);
    for (const auto& name : out.names) {
      int channel = -1;
      for (std::size_t c = 0; c < m.bodyparts.size(); ++c)
        if (m.bodyparts[c] == name) channel = static_cast<int>(c);
      if (channel < 0) r.refuse(where + ".keypoints", "names '" + name + "', which is not in bodyparts");
      out.channels.push_back(channel);
    }
  }

  // The names must also make a table the signals message accepts (its UTF-8 and size rules).
  message::Table table;
  for (std::size_t k = 0; k < kSlots; ++k)
    table.cameras[k] = {static_cast<std::uint8_t>(k), m.slots[k].role, m.model(), m.slots[k].names};
  if (message::table_id(table) == 0)
    r.refuse("slots", "make a table the signals message refuses (docs/contracts/signals-message.md)");
  return m;
}

}  // namespace xspectator
