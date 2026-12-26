#pragma once

// Where the acquisition card's samples lie on the program's clock (docs/contracts/beats-and-breaths.md, "The card's clock").
// The card counts its samples evenly; a block's arrival only says where that count lies, and it can be late but never early.
// So the least late block is believed, and one that is held up moves nothing.
//
// Nothing here allocates, waits or locks. One thread at a time.

#include <cmath>
#include <cstdint>

#include "xspectator/daq.hpp"

namespace xspectator {

class SampleClock {
 public:
  static constexpr std::int64_t kDrift = 10'000;           ///< the two clocks may differ by one part in this: 100 ppm (ASSUMED)
  static constexpr std::int64_t kWrongNs = 5'000'000;      ///< arrivals further than this from what is believed: it was wrong
  static constexpr std::int64_t kSettleNs = 1'000'000'000; ///< for how long it is then, and at a start, not to be believed
  static constexpr int kLateBlocks = 10;                   ///< and at least so many blocks in a row must be late to say so

  explicit SampleClock(const daq::DaqFacts& card)
      : rate_hz_(card.rate_hz), delay_ns_(card.delay_ms ? daq::ns_of_ms(*card.delay_ms) : 0) {}

  /// The next block, which has at least one frame. Gives its last frame's time, the card's stated delay taken off. A frame's
  /// number that goes back starts afresh; one that leaves some out changes nothing.
  std::int64_t place(const daq::Block& block) noexcept {
    if (block.first_sample < next_) restart();
    if (!running_) first_ = block.first_sample;
    anew_ = false;
    next_ = block.first_sample + block.frames;
    const std::int64_t start = daq::sample_ns(block.first_sample - first_, rate_hz_);
    const std::int64_t end = daq::sample_ns(next_ - 1 - first_, rate_hz_);
    const std::int64_t seen = block.arrived_ns - delay_ns_ - end;  // where this block alone puts the count's start
    const std::int64_t most = least_ + (end - least_at_) / kDrift;  // from the least one on, and not block by block: no rounding adds up
    if (!running_) {
      anew(seen, end, start);
    } else if (seen < most - kWrongNs) {
      anew(seen, end, start);
    } else if (seen <= most) {
      believe(seen, end);
    } else {
      kept_ = most;
      if (seen - most <= kWrongNs) {
        late_ = 0;
      } else {
        if (late_++ == 0) late_from_ = start;
        if (late_ >= kLateBlocks && end - late_from_ >= kSettleNs) anew(seen, end, start);
      }
    }
    running_ = true;
    last_ns_ = kept_ + end;
    return last_ns_;
  }

  /// The time of a frame, or of a place between two, by all that is known now; near the last block's.
  std::int64_t time_of(double frame) const noexcept {
    return last_ns_ + std::llround((frame - static_cast<double>(next_ - 1)) * 1e9 / rate_hz_);
  }

  /// Whether the last block's times are by a new belief, at a start or because the old one was wrong: they may lie before those of
  /// the blocks ahead of it.
  bool begins_anew() const noexcept { return anew_; }

  /// Whether at this frame the times have been believed for long enough.
  bool settled(std::uint64_t frame) const noexcept {
    return running_ && frame >= first_ && daq::sample_ns(frame - first_, rate_hz_) - unsure_from_ >= kSettleNs;
  }

  /// The card was gone: what is known of its count holds no longer.
  void restart() noexcept {
    running_ = false;
    next_ = 0;
  }

 private:
  void believe(std::int64_t seen, std::int64_t at) noexcept {
    kept_ = least_ = seen;
    least_at_ = at;
    late_ = 0;
  }
  void anew(std::int64_t seen, std::int64_t at, std::int64_t unsure_from) noexcept {
    believe(seen, at);
    unsure_from_ = unsure_from;
    anew_ = true;
  }

  double rate_hz_;
  std::int64_t delay_ns_;
  bool running_ = false, anew_ = false;
  std::uint64_t first_ = 0, next_ = 0;  // the frame it counts from, and the one to come
  // By the count, ns since the first frame:
  std::int64_t least_at_ = 0, unsure_from_ = 0, late_from_ = 0;
  // On the program's clock, where the count starts: by the least late block, and as believed now.
  std::int64_t least_ = 0, kept_ = 0;
  std::int64_t last_ns_ = 0;
  int late_ = 0;  // blocks in a row that came too late
};

}  // namespace xspectator
