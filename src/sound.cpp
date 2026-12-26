// The sound features of each set (docs/contracts/signals.md, "Sound features"). wl_xspectator/signalsref.py's `SoundRef`
// is the reference: the same windows, the same sentinel, the same bins; numpy's FFT there, a Goertzel filter a bin
// here, so the two agree to rounding.

#include <algorithm>
#include <cmath>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <string>

#include "xspectator/sound.hpp"

namespace xspectator {

namespace {

constexpr float kNan = std::numeric_limits<float>::quiet_NaN();
constexpr std::array<daq::Channel, 3> kSoundChannels = {daq::Channel::mic, daq::Channel::mic2, daq::Channel::acc};
enum : int { kLeft = 0, kRight = 1, kAcc = 2 };

double db(double power) noexcept { return 10.0 * std::log10(std::max(power, kPowerFloor)); }

void check(bool ok, const std::string& key, const std::string& why) {
  if (!ok) throw std::invalid_argument("sound." + key + ": " + why);
}

}  // namespace

int feature_band(std::string_view name) noexcept {
  return name.starts_with("band1_") ? 1 : name.starts_with("band2_") ? 2 : 0;
}

Sound::Sound(const daq::DaqFacts& facts, SoundSettings settings) : facts_(facts), settings_(settings) {
  const double nyquist = facts_.rate_hz / 2;
  check(facts_.rate_hz > 0, "rate_hz", "the card's rate is not above 0");
  check(std::isfinite(settings_.window_ms) && settings_.window_ms > 0, "window_ms", "is not above 0");
  check(settings_.shaking_high_pass_hz >= 0 && settings_.shaking_high_pass_hz < nyquist, "shaking_high_pass_hz",
        "is not from 0 to below the card's Nyquist frequency");
  check(settings_.sentinel_tolerance_v > 0, "sentinel_tolerance_v", "is not above 0");
  check(settings_.sentinel_hold_ms > 0, "sentinel_hold_ms", "is not above 0");
  for (int b = 1; b <= 2; ++b) {
    const auto& band = b == 1 ? settings_.band1 : settings_.band2;
    if (!band) continue;
    const std::string name = "band" + std::to_string(b);
    check((*band)[0] >= 0 && (*band)[0] < (*band)[1], name + "_high_hz", "is not above the low edge");
    check((*band)[1] <= nyquist, name + "_high_hz", "is above the card's Nyquist frequency");
  }
  width_ = facts_.width();
  for (std::size_t c = 0; c < kSoundChannels.size(); ++c) {
    const auto& place = facts_.column[static_cast<std::size_t>(kSoundChannels[c])];
    if (!place || *place >= width_) throw std::invalid_argument("channels: the card does not have MIC, MIC2 and ACC");
    column_[c] = *place;
  }
  delay_ns_ = facts_.delay_ms ? daq::ns_of_ms(*facts_.delay_ms) : 0;
  window_ns_ = daq::ns_of_ms(settings_.window_ms);
  hold_ = static_cast<std::uint64_t>(std::ceil(settings_.sentinel_hold_ms * facts_.rate_hz / 1000.0));
  capacity_ = static_cast<std::size_t>(std::ceil(facts_.rate_hz * kKeepMs / 1000.0)) + hold_ + 2;
  index_.assign(capacity_, 0);
  placed_.assign(capacity_, 0);
  for (auto& v : value_) v.assign(capacity_, 0.0f);
  for (auto& d : dead_) d.assign(capacity_, 0);
}

void Sound::reset() noexcept {
  head_ = size_ = 0;
  sentinel_ = {};
  next_sample_.reset();
}

void Sound::block(const daq::Block& b) noexcept {
  if (b.samples.size() != static_cast<std::size_t>(b.frames) * width_) return;
  if (next_sample_ && *next_sample_ != b.first_sample)
    for (auto& s : sentinel_) s.in = s.out = 0;  // samples are missing: both counts start again
  next_sample_ = b.first_sample + b.frames;
  for (std::uint32_t i = 0; i < b.frames; ++i) {
    std::int64_t placed =
        b.arrived_ns - delay_ns_ -
        static_cast<std::int64_t>(std::floor(static_cast<double>(b.frames - 1 - i) * 1e9 / facts_.rate_hz));
    if (size_ > 0) placed = std::max(placed, placed_[at(head_ + size_ - 1)] + 1);  // never back
    std::size_t pos;
    if (size_ < capacity_) {
      pos = at(head_ + size_);
      ++size_;
    } else {
      pos = head_;
      head_ = at(head_ + 1);
    }
    index_[pos] = b.first_sample + i;
    placed_[pos] = placed;
    for (int c = 0; c < 3; ++c) {
      const float v = b.samples[i * width_ + column_[static_cast<std::size_t>(c)]];
      value_[c][pos] = v;
      Sentinel& s = sentinel_[c];
      const bool in_band = std::abs(static_cast<double>(v) - kSentinelV) <= settings_.sentinel_tolerance_v;
      if (!s.dead) {
        s.in = in_band ? s.in + 1 : 0;
        if (s.in >= hold_) {  // H in a row: dead from the first of them
          s.dead = true;
          s.out = 0;
          for (std::uint64_t back = 1; back < s.in && back < size_; ++back) dead_[c][at(head_ + size_ - 1 - back)] = 1;
        }
        dead_[c][pos] = s.dead ? 1 : 0;
      } else {
        dead_[c][pos] = 1;
        s.out = in_band ? 0 : s.out + 1;
        if (s.out >= hold_) {  // H in a row out of the band, themselves still dead: the next one is measured
          s.dead = false;
          s.in = s.out = 0;
        }
      }
    }
  }
}

Sound::Window Sound::window(std::int64_t from_ns, std::int64_t to_ns) const noexcept {
  Window w;
  if (size_ < 3) return w;
  // Ring positions are counted from the oldest, 0 to size_ - 1.
  std::size_t last = size_;  // the newest at or before to_ns
  while (last > 0 && placed_[at(head_ + last - 1)] > to_ns) --last;
  if (last == 0 || last == size_) return w;  // nothing at or before it, or nothing after it yet
  --last;
  std::size_t first = last + 1;  // the oldest at or after from_ns
  while (first > 0 && placed_[at(head_ + first - 1)] >= from_ns) --first;
  if (first == 0 || first > last) return w;  // nothing before it kept, or nothing in it
  const std::uint64_t before = index_[at(head_ + first - 1)], after = index_[at(head_ + last + 1)];
  if (after - before != last - first + 2) return w;  // a sample is missing
  w.first = first;
  w.count = last - first + 1;
  w.covered = true;
  return w;
}

bool Sound::measured(int c, const Window& w) const noexcept {
  for (std::size_t i = 0; i < w.count; ++i)
    if (dead_[c][at(head_ + w.first + i)]) return false;
  return true;
}

double Sound::mean_square(int c, const Window& w) const noexcept {
  double sum = 0;
  for (std::size_t i = 0; i < w.count; ++i) {
    const double x = value_[c][at(head_ + w.first + i)];
    sum += x * x;
  }
  return sum / static_cast<double>(w.count);
}

double Sound::bin_power(int c, const Window& w, std::size_t k) const noexcept {
  const double coeff = 2.0 * std::cos(2.0 * std::numbers::pi * static_cast<double>(k) / static_cast<double>(w.count));
  double s1 = 0, s2 = 0;
  for (std::size_t i = 0; i < w.count; ++i) {
    const double s0 = static_cast<double>(value_[c][at(head_ + w.first + i)]) + coeff * s1 - s2;
    s2 = s1;
    s1 = s0;
  }
  return std::max(s1 * s1 + s2 * s2 - coeff * s1 * s2, 0.0);
}

double Sound::band_power(int c, const Window& w, double low_hz, double high_hz) const noexcept {
  const std::size_t n = w.count;
  double sum = 0;
  for (std::size_t k = 0; k <= n / 2; ++k) {
    const double f = static_cast<double>(k) * facts_.rate_hz / static_cast<double>(n);
    if (f < low_hz || f > high_hz) continue;
    const double weight = (k == 0 || (n % 2 == 0 && k == n / 2)) ? 1.0 : 2.0;
    sum += weight * bin_power(c, w, k);
  }
  return sum / (static_cast<double>(n) * static_cast<double>(n));
}

bool Sound::features(std::uint64_t, std::int64_t exposure_start_ns, std::int64_t exposure_end_ns,
                     std::span<float> out) noexcept {
  const bool by_arrival = !facts_.delay_ms.has_value();
  if (out.size() != kFeatures) return by_arrival;
  std::fill(out.begin(), out.end(), kNan);
  const Window w = window(exposure_start_ns - window_ns_, exposure_end_ns + window_ns_);
  if (!w.covered) return by_arrival;
  const auto put = [&](Feature f, double v) { out[static_cast<std::size_t>(f)] = static_cast<float>(v); };
  std::array<double, 2> level = {std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::quiet_NaN()};
  for (int c : {kLeft, kRight}) {
    if (!measured(c, w)) continue;
    const bool left = c == kLeft;
    level[static_cast<std::size_t>(c)] = db(mean_square(c, w));
    put(left ? Feature::level_left : Feature::level_right, level[static_cast<std::size_t>(c)]);
    if (settings_.band1)
      put(left ? Feature::band1_left : Feature::band1_right, db(band_power(c, w, (*settings_.band1)[0], (*settings_.band1)[1])));
    if (settings_.band2)
      put(left ? Feature::band2_left : Feature::band2_right, db(band_power(c, w, (*settings_.band2)[0], (*settings_.band2)[1])));
  }
  if (measured(kAcc, w)) {
    // Power above the high pass: all of it (Parseval) less the bins at or below it.
    const double below = band_power(kAcc, w, -1.0, settings_.shaking_high_pass_hz);
    put(Feature::shaking, db(std::max(mean_square(kAcc, w) - below, 0.0)));
  }
  if (!std::isnan(level[kLeft]) && !std::isnan(level[kRight])) {
    put(Feature::side, level[kLeft] - level[kRight]);
    put(Feature::loudness, std::max(level[kLeft], level[kRight]));
  }
  return by_arrival;
}

}  // namespace xspectator
