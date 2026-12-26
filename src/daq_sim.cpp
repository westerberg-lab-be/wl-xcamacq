// The card's interface (`Daq`) and its simulated back end (docs/contracts/signals.md, "The acquisition card").

#include <cmath>
#include <string>
#include <utility>

#include "xspectator/daq.hpp"

namespace xspectator::daq {

std::int64_t sample_ns(std::uint64_t j, double rate_hz) noexcept {
  return static_cast<std::int64_t>(std::floor(static_cast<double>(j) * 1e9 / rate_hz));
}

std::int64_t ns_of_ms(double ms) noexcept { return static_cast<std::int64_t>(std::floor(ms * 1e6 + 0.5)); }

std::size_t DaqFacts::width() const noexcept {
  std::size_t n = ground.has_value() ? 1 : 0;
  for (const auto& c : column) n += c.has_value() ? 1 : 0;
  return n;
}

std::optional<std::int64_t> DaqFacts::offset_ns(Channel c) const noexcept {
  const auto& place = column[static_cast<std::size_t>(c)];
  if (!place) return std::nullopt;
  return static_cast<std::int64_t>(std::floor(static_cast<double>(*place) * 1e9 / (rate_hz * static_cast<double>(width()))));
}

Daq::Daq(DaqFacts facts) : facts_(std::move(facts)) {}

void Daq::open() {
  if (state_ != State::closed) throw DaqError(facts_.name + ": already open");
  do_open();
  state_ = State::open;
  over_ = Ended{"ended: not armed"};
}

void Daq::arm() {
  if (state_ == State::closed) throw DaqError(facts_.name + ": not open");
  if (state_ == State::armed) throw DaqError(facts_.name + ": already armed");
  do_arm();
  state_ = State::armed;
  over_now_ = false;
}

Next Daq::next(std::chrono::nanoseconds wait) noexcept {
  if (state_ != State::armed || over_now_) return over_;
  Next next = do_next(wait);
  if (std::holds_alternative<Lost>(next) || std::holds_alternative<Ended>(next)) {
    over_ = next;  // what it said, it says again, until `stop`
    over_now_ = true;
  }
  return next;
}

void Daq::stop() noexcept {
  if (state_ != State::closed) do_stop();
  state_ = State::closed;
  over_ = Ended{"ended: stopped"};
}

SimDaq::SimDaq(DaqFacts facts, std::vector<std::vector<float>> blocks, Faults faults)
    : Daq(std::move(facts)), blocks_(std::move(blocks)), faults_(faults) {
  if (blocks_.empty()) throw DaqError(facts_.name + ": a simulated card needs one block or more", "blocks");
  const std::size_t width = facts_.width();
  if (width == 0) throw DaqError(facts_.name + ": channels: has none", "channels");
  for (const auto& b : blocks_)
    if (b.empty() || b.size() % width != 0)
      throw DaqError(facts_.name + ": a block is not one or more frames of " + std::to_string(width) + " samples", "blocks");
  if (!(facts_.rate_hz > 0)) throw DaqError(facts_.name + ": rate_hz is not above 0", "rate_hz");
}

void SimDaq::do_arm() {
  block_ = 0;
  sample_ = 0;
}

Next SimDaq::do_next(std::chrono::nanoseconds) noexcept {
  while (true) {
    if (faults_.die_at && block_ >= *faults_.die_at) return Lost{"lost: the simulated card died, as asked"};
    if (faults_.freeze_at && block_ >= *faults_.freeze_at) return Waited{};
    const auto& b = blocks_[block_ % blocks_.size()];
    const auto frames = static_cast<std::uint32_t>(b.size() / facts_.width());
    Block out{block_, sample_, 0, frames, std::span<const float>(b)};
    out.arrived_ns = sample_ns(sample_ + frames - 1, facts_.rate_hz) + (facts_.delay_ms ? ns_of_ms(*facts_.delay_ms) : 0);
    const bool dropped = faults_.drops(block_);
    ++block_;
    sample_ += frames;
    if (!dropped) return out;
  }
}

}  // namespace xspectator::daq
