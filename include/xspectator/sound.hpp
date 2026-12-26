#pragma once

// The sound features of each set, from the acquisition card's MIC (left), MIC2 (right) and ACC (design §3.4, §4.1;
// docs/contracts/signals.md, "Sound features"). wl_xspectator/signalsref.py holds the reference reading, `SoundRef`.
//
// `block` takes the card's blocks as they come and keeps the last second of samples, each placed in time; `features`
// reads one set's window from them. Neither allocates nor waits: everything is made when a `Sound` is.

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>
#include <vector>

#include "xspectator/daq.hpp"

namespace xspectator {

/// The sound's console settings (`sound.<key>`), from a signal file's `[sound]`. Nothing defaults: a band with no
/// edges is not set, and its features are not measured ("not set").
struct SoundSettings {
  double window_ms = 0;  ///< a set's window reaches this far before its exposure starts and after it ends
  std::optional<std::array<double, 2>> band1, band2;  ///< low and high edge, Hz
  double shaking_high_pass_hz = 0;
  double sentinel_tolerance_v = 0;  ///< within this of the sentinel...
  double sentinel_hold_ms = 0;      ///< ...for this long, a channel is not measured
  bool operator==(const SoundSettings&) const = default;
};

/// The features, in the order `features` writes them, and their names in the message's table.
enum class Feature : std::uint8_t {
  level_left, level_right, side, band1_left, band1_right, band2_left, band2_right, loudness, shaking
};
inline constexpr std::size_t kFeatures = 9;
inline constexpr std::array<std::string_view, kFeatures> kFeatureNames = {
    "level_left", "level_right", "side", "band1_left", "band1_right", "band2_left", "band2_right", "loudness",
    "shaking"};
/// The band a feature reads, 1 or 2; 0 for one that reads none.
int feature_band(std::string_view name) noexcept;

/// What the sync box sends for "not measured" (design §3.4).
inline constexpr double kSentinelV = -5.0;
/// A power of 0 has no dB: powers are taken as at least this, -200 dB re 1 V².
inline constexpr double kPowerFloor = 1e-20;
/// How much of the card's past is kept.
inline constexpr double kKeepMs = 1000;

class Sound {
 public:
  /// Throws std::invalid_argument naming the `sound.<key>` that this card cannot give (a band above its Nyquist
  /// frequency) or that is out of range, or `channels` when the card lacks one that sound reads.
  Sound(const daq::DaqFacts& facts, SoundSettings settings);

  /// Takes one block. A block whose first sample is not the one after the last block's starts the sentinel's count
  /// again; the samples missing between them leave any window over them not measured.
  void block(const daq::Block& block) noexcept;

  /// Set `set`'s features, `kFeatures` of them, into `out` (any other size: nothing is written), from the samples
  /// placed from `exposure_start_ns` less the window to `exposure_end_ns` plus it. NaN where not measured. True when
  /// the samples were placed by their arrival alone (the card's delay is not stated).
  bool features(std::uint64_t set, std::int64_t exposure_start_ns, std::int64_t exposure_end_ns,
                std::span<float> out) noexcept;

  /// Forgets every sample, as at the start.
  void reset() noexcept;

  const SoundSettings& settings() const noexcept { return settings_; }

 private:
  struct Window {
    std::size_t first = 0, count = 0;  // ring positions: the first in the window, and how many
    bool covered = false;
  };
  Window window(std::int64_t from_ns, std::int64_t to_ns) const noexcept;
  double mean_square(int channel, const Window& w) const noexcept;
  double bin_power(int channel, const Window& w, std::size_t k) const noexcept;  // |X_k|^2
  double band_power(int channel, const Window& w, double low_hz, double high_hz) const noexcept;
  bool measured(int channel, const Window& w) const noexcept;
  std::size_t at(std::size_t i) const noexcept { return i % capacity_; }

  daq::DaqFacts facts_;
  SoundSettings settings_;
  std::size_t width_ = 0;                    // the floats in a frame
  static constexpr std::size_t kRead = 3;    // the channels sound reads: MIC, MIC2, ACC
  std::array<std::size_t, kRead> column_{};  // where each lies in it
  std::int64_t delay_ns_ = 0, window_ns_ = 0;
  std::uint64_t hold_ = 0;  // sentinel hold, samples
  std::size_t capacity_ = 0;

  // The ring, oldest at `head_`, `size_` long; per sample: its number, its placed time, three channels and their
  // "not measured" marks (MIC, MIC2, ACC).
  std::vector<std::uint64_t> index_;
  std::vector<std::int64_t> placed_;
  std::array<std::vector<float>, 3> value_;
  std::array<std::vector<std::uint8_t>, 3> dead_;
  std::size_t head_ = 0, size_ = 0;

  struct Sentinel {
    bool dead = false;
    std::uint64_t in = 0, out = 0;  // samples in a row inside the band, and outside it while dead
  };
  std::array<Sentinel, 3> sentinel_{};
  std::optional<std::uint64_t> next_sample_;
};

}  // namespace xspectator
