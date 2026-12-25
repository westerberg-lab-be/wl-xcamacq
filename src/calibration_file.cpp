// A calibration's file, its id, and the checks of its values (docs/contracts/calibration.md). The checks, their keys and
// their words are wl_xspectator/calibration.py's, so the two name the same key for the same fault.

#include <algorithm>
#include <array>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <initializer_list>
#include <iterator>
#include <string>
#include <string_view>
#include <vector>

#include <nlohmann/json.hpp>

#include "xspectator/calibration.hpp"
#include "xspectator/sha256.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;
using message::kSlots;

constexpr int kVersion = 1;
constexpr int kMaxSide = 65535;  // a frame record's `width` and `height` are 16 bits
constexpr std::array<const char*, 5> kRoles{"face_left", "face_right", "body_left", "body_right", "face_front"};

struct Lens {
  const char* key;
  double CalibratedCamera::* value;
};
constexpr std::array<Lens, 9> kLens{{{"fx", &CalibratedCamera::fx}, {"fy", &CalibratedCamera::fy},
                                     {"cx", &CalibratedCamera::cx}, {"cy", &CalibratedCamera::cy},
                                     {"k1", &CalibratedCamera::k1}, {"k2", &CalibratedCamera::k2},
                                     {"p1", &CalibratedCamera::p1}, {"p2", &CalibratedCamera::p2},
                                     {"k3", &CalibratedCamera::k3}}};

[[noreturn]] void fail(const std::string& key, const std::string& why) {
  throw CalibrationError(key.empty() ? why : key + ": " + why, key);
}

[[noreturn]] void fail_count(const std::string& key, std::size_t count) {
  fail(key, "is not a list that holds " + std::to_string(count));
}

std::string camera_key(std::size_t slot, const char* key) {
  return "cameras[" + std::to_string(slot) + "]." + key;
}

bool is_day(const std::string& text) {
  if (text.size() != 10 || text[4] != '-' || text[7] != '-') return false;
  std::array<int, 3> parts{};
  std::size_t part = 0;
  for (const char c : text) {
    if (c == '-') {
      if (++part > 2) return false;
      continue;
    }
    if (c < '0' || c > '9') return false;
    parts[part] = parts[part] * 10 + (c - '0');
  }
  if (part != 2) return false;
  const std::chrono::year_month_day day{std::chrono::year{parts[0]}, std::chrono::month{static_cast<unsigned>(parts[1])},
                                        std::chrono::day{static_cast<unsigned>(parts[2])}};
  return parts[0] > 0 && day.ok();
}

void check_camera(std::size_t slot, const CalibratedCamera& c) {
  if (std::find(kRoles.begin(), kRoles.end(), c.role) == kRoles.end())
    fail(camera_key(slot, "role"), "is not face_left, face_right, body_left, body_right or face_front");
  if (c.serial.size() > kMaxSerialBytes || std::any_of(c.serial.begin(), c.serial.end(), [](char ch) {
        return static_cast<unsigned char>(ch) < 0x20 || ch == 0x7F;
      }))
    fail(camera_key(slot, "serial"), "is above 64 bytes or holds a control character");
  if (c.width_px <= 0 || c.width_px > kMaxSide)
    fail(camera_key(slot, "width_px"), "is not a whole number from 1 to 65535");
  if (c.height_px <= 0 || c.height_px > kMaxSide)
    fail(camera_key(slot, "height_px"), "is not a whole number from 1 to 65535");
  for (const Lens& lens : kLens)
    if (!std::isfinite(c.*lens.value)) fail(camera_key(slot, lens.key), "is not a number");
  if (!(c.fx > 0)) fail(camera_key(slot, "fx"), "is not above 0");
  if (!(c.fy > 0)) fail(camera_key(slot, "fy"), "is not above 0");
  const Mat3& R = c.R;
  const std::string key = camera_key(slot, "R");
  for (const Vec3& row : R)
    for (const double v : row)
      if (!std::isfinite(v)) fail(key, "is not 3 rows of 3 numbers");
  const double determinant = R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1]) -
                             R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0]) +
                             R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0]);
  if (determinant < 0) fail(key, "is mirrored: its determinant is below 0, not +1");
  for (std::size_t i = 0; i < 3; ++i)
    for (std::size_t j = 0; j < 3; ++j) {
      const double product = R[i][0] * R[j][0] + R[i][1] * R[j][1] + R[i][2] * R[j][2];
      if (!(std::abs(product - (i == j ? 1.0 : 0.0)) <= kRotationOff))
        fail(key, "is not a rotation: its determinant is not +1, or its rows are not at right angles");
    }
  for (const double v : c.t)
    if (!std::isfinite(v)) fail(camera_key(slot, "t"), "is not 3 numbers");
  if (!(std::isfinite(c.rms_px) && c.rms_px >= 0)) fail(camera_key(slot, "rms_px"), "is not 0 or above");
}

/// A double's 16 hex digits, highest byte first; -0 as 0.
std::string hex(double value) {
  const auto bits = std::bit_cast<std::uint64_t>(value == 0 ? 0.0 : value);
  std::string out;
  for (int shift = 60; shift >= 0; shift -= 4) out.push_back("0123456789abcdef"[bits >> shift & 0xF]);
  return out;
}

// ---- Reading the file -------------------------------------------------------------------------------------------

void check_keys(const Json& value, const std::string& where, std::initializer_list<std::string_view> keys) {
  const std::string prefix = where.empty() ? "" : where + ".";
  if (!value.is_object()) fail(where, "is not an object");
  for (const std::string_view key : keys)
    if (!value.contains(key)) fail(prefix + std::string(key), "is missing");
  for (const auto& [key, v] : value.items())  // in the order of their bytes
    if (std::find(keys.begin(), keys.end(), key) == keys.end()) fail(prefix + key, "is unknown");
}

double number(const Json& value, const std::string& key, const char* why = "is not a number") {
  if (!value.is_number() || !std::isfinite(value.get<double>())) fail(key, why);
  return value.get<double>();
}

Vec3 triple(const Json& value, const std::string& key) {
  constexpr const char* kWhy = "is not 3 numbers";
  if (!value.is_array() || value.size() != 3) fail(key, kWhy);
  return {number(value[0], key, kWhy), number(value[1], key, kWhy), number(value[2], key, kWhy)};
}

std::string text(const Json& value, const std::string& key) {
  if (!value.is_string()) fail(key, "is not text");
  return value.get<std::string>();
}

int side(const Json& value, const std::string& key) {
  if (value.is_number_integer() && value >= 1 && value <= kMaxSide) return value.get<int>();
  fail(key, "is not a whole number from 1 to 65535");
}

CalibrationData parsed(const std::string& path, std::string& id) {
  std::ifstream in(path, std::ios::binary);
  const std::string bytes{std::istreambuf_iterator<char>(in), {}};
  if (!in) fail("", "cannot be read");
  const Json document = Json::parse(bytes, nullptr, false);
  if (document.is_discarded()) fail("", "is not JSON");
  if (!document.is_object()) fail("", "is not an object");
  if (document.contains("version") &&
      !(document["version"].is_number_integer() && document["version"] == kVersion))
    fail("version", "is not 1");
  check_keys(document, "", {"version", "id", "made", "cameras", "screen", "place_error_mm", "direction_error_deg"});
  const Json& cameras = document["cameras"];
  if (!cameras.is_array() || cameras.size() != kSlots) fail_count("cameras", kSlots);
  CalibrationData data;
  for (std::size_t k = 0; k < kSlots; ++k) {
    const Json& entry = cameras[k];
    check_keys(entry, "cameras[" + std::to_string(k) + "]",
               {"slot", "role", "serial", "width_px", "height_px", "fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3",
                "R", "t", "rms_px"});
    if (!(entry["slot"].is_number_integer() && entry["slot"] == k))
      fail(camera_key(k, "slot"), "is not " + std::to_string(k) + ": slot k is the list's k-th");
    CalibratedCamera& c = data.cameras[k];
    c.role = text(entry["role"], camera_key(k, "role"));
    c.serial = text(entry["serial"], camera_key(k, "serial"));
    c.width_px = side(entry["width_px"], camera_key(k, "width_px"));
    c.height_px = side(entry["height_px"], camera_key(k, "height_px"));
    for (const Lens& lens : kLens) c.*lens.value = number(entry[lens.key], camera_key(k, lens.key));
    const Json& rows = entry["R"];
    if (!rows.is_array() || rows.size() != 3) fail_count(camera_key(k, "R"), c.R.size());
    for (std::size_t i = 0; i < 3; ++i) c.R[i] = triple(rows[i], camera_key(k, "R"));
    c.t = triple(entry["t"], camera_key(k, "t"));
    c.rms_px = number(entry["rms_px"], camera_key(k, "rms_px"));
  }
  const Json& screen = document["screen"];
  if (!screen.is_array() || screen.size() != data.screen.size()) fail_count("screen", data.screen.size());
  for (std::size_t i = 0; i < data.screen.size(); ++i) data.screen[i] = triple(screen[i], "screen");
  data.place_error_mm = triple(document["place_error_mm"], "place_error_mm");
  data.direction_error_deg = triple(document["direction_error_deg"], "direction_error_deg");
  data.made = text(document["made"], "made");
  id = document["id"].is_string() ? document["id"].get<std::string>() : std::string();
  return data;
}

void check_rig(const CalibrationData& data, const RigCameras& rig) {
  const auto same = [](std::size_t k, const char* key, const std::string& held, const std::string& here) {
    if (held != here)
      fail(camera_key(k, key),
           "is '" + held + "', but this rig's is '" + here + "': the calibration is another rig's");
  };
  for (std::size_t k = 0; k < kSlots; ++k) {
    const CalibratedCamera& c = data.cameras[k];
    same(k, "role", c.role, rig[k].role);
    same(k, "serial", c.serial, rig[k].serial);
    same(k, "width_px", std::to_string(c.width_px), std::to_string(rig[k].width_px));
    same(k, "height_px", std::to_string(c.height_px), std::to_string(rig[k].height_px));
  }
}

}  // namespace

std::string calibration_id(const CalibrationData& data) {
  if (!is_day(data.made)) fail("made", "is not a day, YYYY-MM-DD");
  std::string out = "calibration 1\nmade " + data.made + "\n";
  for (std::size_t k = 0; k < kSlots; ++k) {
    const CalibratedCamera& c = data.cameras[k];
    check_camera(k, c);
    for (std::size_t other = 0; other < k; ++other)
      if (data.cameras[other].role == c.role) fail(camera_key(k, "role"), c.role + " is another camera's too");
    out += "camera " + std::to_string(k) + "\nrole " + c.role + "\nserial " + c.serial + "\nwidth_px " +
           std::to_string(c.width_px) + "\nheight_px " + std::to_string(c.height_px) + "\n";
    for (const Lens& lens : kLens) out += std::string(lens.key) + " " + hex(c.*lens.value) + "\n";
    out += "R";
    for (const Vec3& row : c.R)
      for (const double v : row) out += " " + hex(v);
    out += "\nt";
    for (const double v : c.t) out += " " + hex(v);
    out += "\nrms_px " + hex(c.rms_px) + "\n";
  }
  out += "screen";
  for (const Vec3& corner : data.screen)
    for (const double v : corner) out += " " + hex(v);
  out += "\nplace_error_mm";
  for (const double v : data.place_error_mm) out += " " + hex(v);
  out += "\ndirection_error_deg";
  for (const double v : data.direction_error_deg) out += " " + hex(v);
  return sha256_hex(out + "\n").substr(0, 16);
}

Calibration Calibration::load(const std::string& path, const RigCameras& rig) {
  try {
    std::string id;
    Calibration found(parsed(path, id));
    if (id != found.id())
      fail("id", "is not " + found.id() + ", the id of what the file holds: it was changed after it was made");
    check_rig(found.data(), rig);
    return found;
  } catch (const CalibrationError& e) {
    throw CalibrationError(path + ": " + e.what(), e.key());
  }
}

}  // namespace xspectator
