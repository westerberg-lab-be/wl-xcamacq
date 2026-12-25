// A head shape's file and the checks of its values (docs/contracts/head-shape.md). The checks, their order and their
// keys are wl_xspectator/headshape.py's, so the two name the same key for the same fault.

#include <algorithm>
#include <cmath>
#include <fstream>
#include <initializer_list>
#include <iterator>
#include <string>
#include <string_view>
#include <vector>

#include <nlohmann/json.hpp>

#include "xspectator/head_shape.hpp"
#include "xspectator/message.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;

/// What moves against the skull: a name with one of these before its first "_" is no point of a head shape.
constexpr std::initializer_list<std::string_view> kMoving{"mouth", "chin", "tongue", "lid"};

[[noreturn]] void fail(const std::string& key, const std::string& why) {
  throw HeadShapeError(key.empty() ? why : key + ": " + why, key);
}

void check_keys(const Json& value, const std::string& where, std::initializer_list<std::string_view> keys) {
  const std::string prefix = where.empty() ? "" : where + ".";
  if (!value.is_object()) fail(where, "is not an object");
  for (const std::string_view key : keys)
    if (!value.contains(key)) fail(prefix + std::string(key), "is missing");
  for (const auto& [key, v] : value.items())  // in the order of their bytes
    if (std::find(keys.begin(), keys.end(), key) == keys.end()) fail(prefix + key, "is unknown");
}

bool finite(const Json& value) { return value.is_number() && std::isfinite(value.get<double>()); }

/// A name: 1 to `most` bytes of text with no control character.
bool plain(const Json& value, std::size_t most) {
  if (!value.is_string()) return false;
  const std::string& text = value.get_ref<const std::string&>();
  return !text.empty() && text.size() <= most && std::none_of(text.begin(), text.end(), [](char c) {
    return static_cast<unsigned char>(c) < 0x20 || c == 0x7F;
  });
}

Vec3 minus(const Vec3& a, const Vec3& b) { return {a[0] - b[0], a[1] - b[1], a[2] - b[2]}; }
Vec3 cross(const Vec3& a, const Vec3& b) {
  return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
double dot(const Vec3& a, const Vec3& b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

/// Whether some plane through three of the points has all of them within kFlatMm; also when all are on one line.
bool flat(const std::vector<HeadPoint>& points) {
  bool on_one_line = true;
  for (std::size_t a = 0; a < points.size(); ++a)
    for (std::size_t b = a + 1; b < points.size(); ++b)
      for (std::size_t c = b + 1; c < points.size(); ++c) {
        const Vec3 normal = cross(minus(points[b].mm, points[a].mm), minus(points[c].mm, points[a].mm));
        const double length = std::sqrt(dot(normal, normal));
        if (length <= 1e-6) continue;  // these three are on one line, and fix no plane
        on_one_line = false;
        double farthest = 0;
        for (const HeadPoint& p : points)
          farthest = std::max(farthest, std::abs(dot(minus(p.mm, points[a].mm), normal)) / length);
        if (farthest <= kFlatMm) return true;
      }
  return on_one_line;
}

/// The points' places, once every entry has its keys; `check_points` fills in the rest.
std::vector<HeadPoint> read_places(const Json& list) {
  if (!list.is_array()) fail("points", "is not a list");
  std::vector<HeadPoint> points;
  for (std::size_t i = 0; i < list.size(); ++i) {
    const std::string where = "points[" + std::to_string(i) + "]";
    check_keys(list[i], where, {"name", "mm", "error_mm"});
    const Json& mm = list[i]["mm"];
    if (!mm.is_array() || mm.size() != 3 || !std::all_of(mm.begin(), mm.end(), finite))
      fail(where + ".mm", "is not 3 numbers");
    HeadPoint p;
    p.mm = {mm[0].get<double>(), mm[1].get<double>(), mm[2].get<double>()};
    points.push_back(std::move(p));
  }
  return points;
}

void check_points(const Json& list, std::vector<HeadPoint>& points) {
  if (points.size() < kLeastHeadPoints || points.size() > message::kMaxKeypoints)
    fail("points", "holds " + std::to_string(points.size()) + ", not 4 to 36");
  for (std::size_t i = 0; i < points.size(); ++i) {
    const std::string where = "points[" + std::to_string(i) + "]";
    const Json &name = list[i]["name"], &error = list[i]["error_mm"];
    if (!plain(name, message::kMaxNameBytes)) fail(where + ".name", "is not a name of 1 to 16 bytes");
    points[i].name = name.get<std::string>();
    const std::string& text = points[i].name;
    if (std::find(kMoving.begin(), kMoving.end(), std::string_view(text).substr(0, text.find('_'))) != kMoving.end())
      fail(where + ".name", text + " moves against the skull: no mouth, chin, tongue or lid in a head shape");
    for (std::size_t other = 0; other < i; ++other)
      if (points[other].name == text) fail(where + ".name", text + " is there twice");
    if (!finite(error) || !(error.get<double>() > 0)) fail(where + ".error_mm", "is not a number above 0");
    points[i].error_mm = error.get<double>();
  }
}

}  // namespace

Shape Shape::load(const std::string& path) {
  try {
    std::ifstream in(path, std::ios::binary);
    const std::string bytes{std::istreambuf_iterator<char>(in), {}};
    if (!in) fail("", "cannot be read");
    const Json d = Json::parse(bytes, nullptr, false);
    if (d.is_discarded()) fail("", "is not JSON");
    check_keys(d, "", {"version", "name", "made_from", "provisional", "accepted_by_person", "zero_error_deg",
                       "zero_error_mm", "points"});
    Shape shape;
    shape.points_ = read_places(d["points"]);
    const Json &version = d["version"], &made_from = d["made_from"];
    if (!d["provisional"].is_boolean() || d["provisional"].get<bool>() != (made_from == "video"))
      fail("provisional", "is not true for a shape from video and false for one from a scan");
    if (!version.is_number_integer() || version < 1 || version > kMaxShapeVersion)
      fail("version", "is not a whole number from 1 to 999999");
    const std::string number = std::to_string(version.get<int>());
    if (!plain(d["name"], kMaxLabelBytes - 1 - number.size()))
      fail("name", "is empty, holds a control character, or makes name@version longer than 64 bytes");
    if (made_from != "scan" && made_from != "video") fail("made_from", "is not scan or video");
    if (!d["accepted_by_person"].is_boolean()) fail("accepted_by_person", "is not true or false");
    const Json& zero = d["zero_error_deg"];
    if (!zero.is_array() || zero.size() != 3 ||
        !std::all_of(zero.begin(), zero.end(), [](const Json& v) { return finite(v) && v.get<double>() > 0; }))
      fail("zero_error_deg", "is not 3 numbers above 0");
    shape.zero_error_deg_ = {zero[0].get<double>(), zero[1].get<double>(), zero[2].get<double>()};
    const Json& zero_mm = d["zero_error_mm"];
    if (!finite(zero_mm) || !(zero_mm.get<double>() > 0)) fail("zero_error_mm", "is not a number above 0");
    shape.zero_error_mm_ = zero_mm.get<double>();
    check_points(d["points"], shape.points_);
    if (flat(shape.points_)) fail("points", "lie in one plane within 2 mm: such points fit two poses alike");
    if (!d["accepted_by_person"].get<bool>())
      fail("accepted_by_person", "is false: a person accepts a head shape before use");
    shape.label_ = d["name"].get<std::string>() + "@" + number;
    shape.provisional_ = d["provisional"].get<bool>();
    return shape;
  } catch (const HeadShapeError& e) {
    throw HeadShapeError(path + ": " + e.what(), e.key());
  }
}

}  // namespace xspectator
