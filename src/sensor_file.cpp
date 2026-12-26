// A sensor's file (`sensors/<name>.toml`), and the time code's test (docs/contracts/beats-and-breaths.md).

#include "xspectator/sensor.hpp"

#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>
#include <toml++/toml.hpp>

#include "toml_json.hpp"

namespace xspectator {

namespace {

using Json = nlohmann::json;
constexpr const char* kKeys[] = {"name",        "gain",         "zeros_hz",  "poles_hz",
                                 "delay_ms",    "delay_error_ms", "band_low_hz", "band_high_hz",
                                 "volts_low",   "volts_high"};
constexpr const char* kPairs = "pole_pairs_hz";  // these three may be left out
constexpr const char* kDelayOut = "delay_out_ms";
constexpr const char* kDelayOutError = "delay_out_error_ms";

[[noreturn]] void fail(const std::string& where, const std::string& key, const std::string& why) {
  throw SensorError(where + ": " + key + ": " + why, key);
}

bool from_0(const Json& v) { return v.is_number() && std::isfinite(v.get<double>()) && v.get<double>() >= 0; }

}  // namespace

SensorFacts load_sensor(const std::string& path) {
  toml::table table;
  try {
    table = toml::parse_file(path);
  } catch (const toml::parse_error& e) {
    throw SensorError(path + ": cannot be read as TOML: " + std::string(e.description()));
  }
  const Json values = detail::to_json(table);
  for (const char* key : kKeys)
    if (!values.contains(key)) fail(path, key, "is missing");
  for (const auto& [key, value] : values.items())  // in the order of their bytes
    if (key != kPairs && key != kDelayOut && key != kDelayOutError &&
        std::find(std::begin(kKeys), std::end(kKeys), key) == std::end(kKeys)) fail(path, key, "is unknown");

  const auto number = [&](const char* key) {
    const Json& v = values.at(key);
    if (!from_0(v)) fail(path, key, "is not a number, 0 or more");
    return v.get<double>();
  };
  const auto above_0 = [&](const char* key) {
    const double v = number(key);
    if (!(v > 0)) fail(path, key, "is not above 0");
    return v;
  };
  const auto list = [&](const char* key) {
    const Json& v = values.at(key);
    if (!v.is_array() || !std::all_of(v.begin(), v.end(), from_0)) fail(path, key, "is not a list of numbers, 0 or more");
    std::vector<double> out;
    for (const Json& x : v) out.push_back(x.get<double>());
    return out;
  };

  SensorFacts f;
  const Json& name = values.at("name");
  if (!name.is_string() || name.get<std::string>().empty()) fail(path, "name", "is not a name");
  f.name = name.get<std::string>();
  f.gain = above_0("gain");
  f.zeros_hz = list("zeros_hz");
  f.poles_hz = list("poles_hz");
  if (std::find(f.poles_hz.begin(), f.poles_hz.end(), 0.0) != f.poles_hz.end())
    fail(path, "poles_hz", "has a pole at 0 Hz: its output would never settle");
  if (values.contains(kPairs)) {
    const Json& pairs = values.at(kPairs);
    const auto good = [](const Json& p) {
      return p.is_array() && p.size() == 2 && p[0].is_number() && p[1].is_number() && std::isfinite(p[0].get<double>()) &&
             std::isfinite(p[1].get<double>()) && p[0].get<double>() < 0 && p[1].get<double>() > 0;
    };
    if (!pairs.is_array() || !std::all_of(pairs.begin(), pairs.end(), good))
      fail(path, kPairs, "is not a list of [real below 0, imaginary above 0]");
    for (const Json& p : pairs) f.pole_pairs_hz.push_back({p[0].get<double>(), p[1].get<double>()});
  }
  f.delay_ms = number("delay_ms");
  f.delay_error_ms = above_0("delay_error_ms");
  if (values.contains(kDelayOut)) f.delay_out_ms = number(kDelayOut);
  if (values.contains(kDelayOutError)) f.delay_out_error_ms = above_0(kDelayOutError);
  f.band_low_hz = number("band_low_hz");
  f.band_high_hz = number("band_high_hz");
  if (!(f.band_low_hz < f.band_high_hz)) fail(path, "band_high_hz", "is not above band_low_hz");
  f.volts_low = number("volts_low");
  f.volts_high = number("volts_high");
  if (!(f.volts_low < f.volts_high)) fail(path, "volts_high", "is not above volts_low");
  return f;
}

BarcodeAlive::BarcodeAlive(double rate_hz, double quiet_ms) {
  if (!(std::isfinite(rate_hz) && rate_hz > 0)) throw std::invalid_argument("rate_hz: is not above 0");
  if (!(std::isfinite(quiet_ms) && quiet_ms > 0)) throw std::invalid_argument("quiet_ms: is not above 0");
  quiet_ = static_cast<std::uint64_t>(std::ceil(quiet_ms * rate_hz / 1000.0));
}

void BarcodeAlive::block(std::span<const float> volts) noexcept {
  for (const float v : volts) {
    bool crossed = false;
    if (std::isfinite(v)) {
      if (!started_) {
        low_ = high_ = last_ = v;
        started_ = true;
      }
      low_ = std::min(low_, v);
      high_ = std::max(high_, v);
      const double middle = (static_cast<double>(low_) + static_cast<double>(high_)) / 2;
      crossed = static_cast<double>(high_) - static_cast<double>(low_) >= kBarcodeSwingV && (last_ > middle) != (v > middle);
      last_ = v;
    }
    if (crossed) {
      alive_ = true;
      since_ = 0;
    } else if (++since_ >= quiet_) {
      alive_ = false;
      since_ = 0;
      low_ = high_ = last_;
    }
  }
}

}  // namespace xspectator
