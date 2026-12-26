#pragma once

// A pulse or breath sensor's file (`sensors/<name>.toml`), and whether the sync box's time code is running on the card's
// BARCODE_RAW (docs/contracts/beats-and-breaths.md). Every number of a sensor comes from its file.

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

namespace xspectator {

/// A sensor's file that cannot be used. `key` names what was wrong in it; empty when the file could not be read at all.
class SensorError : public std::runtime_error {
 public:
  explicit SensorError(const std::string& what, std::string key = {}) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

/// What a sensor's file says. Its circuit's response at f Hz, volts for one unit of what it feels, is
///   gain x the product over zeros of (1 + jf / zero) / the product over poles of (1 + jf / pole)
///        / the product over pairs [a, b] of (1 - jf / (a + jb)) (1 - jf / (a - jb)),
/// where a zero at 0 Hz gives the factor jf (f in Hz) instead.
struct SensorFacts {
  std::string name;
  double gain = 0;                              ///< above 0
  std::vector<double> zeros_hz, poles_hz;       ///< real; zeros 0 or more, poles above 0; either may be empty
  std::vector<std::array<double, 2>> pole_pairs_hz;  ///< [real below 0, imaginary above 0], each for the pair; none if left out
  double delay_ms = 0;                          ///< the constant delay from the sensor to the card's input, 0 or more
  double delay_error_ms = 0;                    ///< the whole scatter of its times against a trusted sensor, SD, 0 or more
  std::optional<double> delay_out_ms, delay_out_error_ms;  ///< a breath out's own; without them, those of a breath in
  double band_low_hz = 0, band_high_hz = 0;     ///< the band in which the circuit is to be undone, low below high
  double volts_low = 0, volts_high = 0;         ///< where its output stops, as the card reads it, low below high
  bool operator==(const SensorFacts&) const = default;
};

/// Reads `sensors/<name>.toml`. Every key is required but `pole_pairs_hz`, `delay_out_ms` and
/// `delay_out_error_ms`; none defaults to a number. Throws SensorError naming the file and the key that
/// is missing, unknown, negative or otherwise wrong.
SensorFacts load_sensor(const std::string& path);

/// The least swing of BARCODE_RAW that is taken for the time code: a line that swings less is an input with no code on
/// it. ASSUMED: the box's line is 5 V logic, and an open or grounded input is to stay well below this.
inline constexpr double kBarcodeSwingV = 1.0;

/// Whether a time code is running on a line: alive while the line has crossed the middle of its range in the last
/// `quiet_ms`. It reads no code. The range is the lowest and highest volts seen, and must span `kBarcodeSwingV`; it starts
/// afresh at each `quiet_ms` without a crossing, so one spike does not hide the code for good. Not alive until a first
/// crossing. Nothing here allocates.
class BarcodeAlive {
 public:
  /// Throws std::invalid_argument naming what is not above 0.
  BarcodeAlive(double rate_hz, double quiet_ms);

  /// The line's next samples: BARCODE_RAW's alone, not a card's whole frames. A volt that is no number counts as quiet.
  void block(std::span<const float> volts) noexcept;
  /// As of the last sample given.
  bool alive() const noexcept { return alive_; }

 private:
  std::uint64_t quiet_ = 0;  // samples
  std::uint64_t since_ = 0;  // samples since the last crossing, or since the range last started afresh
  float low_ = 0, high_ = 0, last_ = 0;
  bool started_ = false, alive_ = false;
};

}  // namespace xspectator
