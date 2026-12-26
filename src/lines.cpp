// Lines and steps (docs/contracts/page-message.md). wl_xspectator/linesref.py is the reference, and the tests require
// the same bytes from both.

#include "xspectator/lines.hpp"

#include <algorithm>
#include <cmath>
#include <functional>
#include <limits>
#include <stdexcept>

namespace xspectator {

namespace {

constexpr float kNaN = std::numeric_limits<float>::quiet_NaN();
constexpr float kInfinity = std::numeric_limits<float>::infinity();

bool reads_keypoints(RuleKind kind) noexcept {
  return kind == RuleKind::inside || kind == RuleKind::apart || kind == RuleKind::seen || kind == RuleKind::present ||
         kind == RuleKind::moving;
}

bool reads_reference(RuleKind kind) noexcept { return kind == RuleKind::apart || kind == RuleKind::moving; }

/// The least float at or above `floor`, so a likelihood is under it exactly when it is under the floor.
float at_or_above(double floor) noexcept {
  const float t = static_cast<float>(floor);
  return static_cast<double>(t) < floor ? std::nextafter(t, kInfinity) : t;
}

float finite(float v) noexcept { return std::isfinite(v) ? v : kNaN; }

double margin(const Line& line) noexcept {
  return static_cast<double>(line.value) - static_cast<double>(line.threshold);
}

/// Each signal's line: a sound's level, none for one of the head, else a confidence. An any or all has its members', those
/// with none left aside: a level if every one of the rest is.
std::vector<page::LineKind> kinds_of(const SignalSet& signals) {
  using page::LineKind;
  std::vector<LineKind> kinds(signals.rules.size(), LineKind::confidence);
  for (std::size_t r : signals.order) {
    const Rule& rule = signals.rules[r];
    if (rule.kind == RuleKind::sound) kinds[r] = LineKind::level;
    if (reads_head(rule.kind)) kinds[r] = LineKind::none;
    if (rule.kind != RuleKind::any && rule.kind != RuleKind::all) continue;
    const auto one = [&](LineKind kind) {
      return std::any_of(rule.of.begin(), rule.of.end(), [&](std::size_t i) { return kinds[i] == kind; });
    };
    kinds[r] = one(LineKind::confidence) ? LineKind::confidence : one(LineKind::level) ? LineKind::level : LineKind::none;
  }
  return kinds;
}

std::optional<double> or_none(float v) {
  return std::isnan(v) ? std::nullopt : std::optional<double>(static_cast<double>(v));
}

bool measured(const message::Head& head) noexcept {
  return head.state != static_cast<std::uint8_t>(message::State::not_measured);
}

std::int64_t floor_div(std::int64_t a, std::int64_t b) noexcept { return a / b - (a % b < 0 ? 1 : 0); }  // b > 0

}  // namespace

Lines::Lines(const SignalSet& signals)
    : rules_(signals.rules),
      order_(signals.order),
      kinds_(kinds_of(signals)),
      faces_(face_slots(signals.table)),
      keypoints_(signals.keypoints),
      features_(signals.features) {
  std::size_t most = 0;
  for (const Rule& rule : rules_)
    if (rule.kind == RuleKind::present) most = std::max(most, rule.keypoints.size());
  scratch_.assign(most, 0.0f);
  for (const Rule& rule : rules_) last_.push_back({kNaN, at_or_above(rule.floor)});
}

void Lines::step(std::span<const message::Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
                 std::span<const float> features, std::span<Line> out) noexcept {
  if (out.size() != rules_.size()) return;
  for (std::size_t r : order_) {
    out[r] = line(r, keypoints, status, features, out);
    if (!out[r].kept) last_[r] = out[r];
  }
}

Line Lines::line(std::size_t r, std::span<const message::Keypoint> keypoints,
                 std::span<const std::uint8_t, message::kSlots> status, std::span<const float> features,
                 std::span<const Line> out) noexcept {
  const Rule& rule = rules_[r];
  if (rule.kind == RuleKind::any || rule.kind == RuleKind::all) {
    // Of the members with a confidence, the one least above its floor; the first in `of` on a tie.
    const bool not_due = std::all_of(rule.of.begin(), rule.of.end(), [&](std::size_t i) { return out[i].not_due; });
    bool kept = true;
    const std::size_t none = rules_.size();
    std::size_t first = none, least = none, heard = none;
    for (std::size_t i : rule.of) {
      if (kinds_[i] == page::LineKind::level && heard == none) heard = i;
      if (kinds_[i] != page::LineKind::confidence) continue;
      if (first == none) first = i;
      kept = kept && out[i].kept;
      if (!std::isnan(out[i].value) && (least == none || margin(out[i]) < margin(out[least]))) least = i;
    }
    if (first == none && heard != none) return out[heard];  // the first sound's level
    if (first == none) return {kNaN, kNaN, false, not_due, not_due};
    if (least == none) return {kNaN, out[first].threshold, false, kept, not_due};
    Line chosen = out[least];
    chosen.not_due = not_due;
    return chosen;
  }
  if (reads_head(rule.kind)) {
    const bool not_due = keypoints.size() == keypoints_ && no_face_due(faces_, status);
    return {kNaN, kNaN, false, not_due, not_due};
  }
  if (rule.kind == RuleKind::sound) {
    const float value = features.size() == features_ ? finite(features[rule.feature]) : kNaN;
    return {value, static_cast<float>(rule.above), true};
  }
  const float threshold = at_or_above(rule.floor);
  if (rule.pair || keypoints.size() != keypoints_) return {kNaN, threshold, false};
  const auto now = static_cast<message::Status>(status[static_cast<std::size_t>(rule.slot)]);
  if (now == message::Status::not_due) {
    Line line = last_[r];
    line.kept = line.not_due = true;
    return line;
  }
  if (now != message::Status::measured) return {kNaN, threshold, false};
  if (rule.kind == RuleKind::present) {
    const std::size_t n = rule.keypoints.size();
    for (std::size_t i = 0; i < n; ++i) {
      const float l = keypoints[rule.keypoints[i]].likelihood;
      scratch_[i] = std::isnan(l) ? -kInfinity : l;
    }
    std::sort(scratch_.begin(), scratch_.begin() + static_cast<std::ptrdiff_t>(n), std::greater<float>());
    const auto k = std::max(static_cast<std::size_t>(std::ceil(rule.share * static_cast<double>(n))), std::size_t{1});
    return {finite(scratch_[k - 1]), threshold, false};
  }
  float least = kInfinity;
  bool all_finite = true;
  const auto read = [&](std::size_t k) {
    const float l = keypoints[k].likelihood;
    all_finite = all_finite && std::isfinite(l);
    least = std::min(least, l);
  };
  for (std::size_t k : rule.keypoints) read(k);
  if (reads_reference(rule.kind))
    for (std::size_t k : rule.reference) read(k);
  return {all_finite ? least : kNaN, threshold, false};
}

Steps::Steps(const SignalSet& signals, std::int64_t step_ns, const message::HeadEntry& head)
    : rows_(signals.rules.size()), step_ns_(step_ns), heads_(!head.shape.empty() || !head.calibration.empty()) {
  if (step_ns <= 0) throw std::invalid_argument("Steps: step_ns is not above 0");
  for (const Rule& rule : signals.rules)
    turned_.push_back(rule.kind == RuleKind::turned ? std::optional(rule.side) : std::nullopt);
}

std::optional<page::PageStep> Steps::add(const message::RecordView& record, std::span<const Line> lines) {
  if (record.signals.size() != rows_.size() || lines.size() != rows_.size())
    throw std::invalid_argument("Steps: the states and the lines are not one a signal");
  const std::int64_t number = floor_div(record.mid_rig_ns, step_ns_);
  std::optional<page::PageStep> done;
  if (!number_ || number > *number_) {
    if (number_) done = step();
    number_ = number;
    lab_us_ = 0;
    std::fill(rows_.begin(), rows_.end(), Row{false, 0, {kNaN, kNaN, false}, false, false});
    head_.reset();
    side_.reset();
    head_why_ = 0;
  } else if (number < *number_) {
    return std::nullopt;  // a set of an earlier step: that number is not sent twice
  }
  if (lab_us_ == 0 && record.mid_lab_ns != 0) {
    const std::int64_t start = record.mid_lab_ns - (record.mid_rig_ns - number * step_ns_);
    lab_us_ = std::max<std::int64_t>(floor_div(start, 1000), 0);
  }
  add_head(record);
  for (std::size_t r = 0; r < rows_.size(); ++r) {
    Row& row = rows_[r];
    const message::SignalState& now = record.signals[r];
    const Line& line = lines[r];
    // What an earlier set said stands only until a set of this step says it anew.
    if (!line.not_due && !row.judged) {
      row.on = false;
      row.why = 0;
      row.judged = true;
    }
    if (now.state == static_cast<std::uint8_t>(message::State::on)) row.on = true;
    if (now.state == static_cast<std::uint8_t>(message::State::not_measured))
      row.why = row.why == 0 ? now.why : std::min(row.why, now.why);
    if (!line.kept && !row.drawn) {
      row.line = {kNaN, kNaN, false};
      row.drawn = true;
    }
    if (line.kept && row.drawn) continue;
    const bool better = std::isnan(row.line.value) ||
                        (line.level ? line.value > row.line.value : line.value < row.line.value);
    if (!std::isnan(line.value) && better)
      row.line = line;
    else if (std::isnan(row.line.value) && std::isnan(row.line.threshold))
      row.line = line;
  }
  return done;
}

void Steps::add_head(const message::RecordView& record) noexcept {
  const message::Head& now = record.head;
  if (!measured(now)) head_why_ = head_why_ == 0 ? now.why : std::min(head_why_, now.why);
  // A head that was measured beats one that was not; of two alike, the later set's.
  if (head_ && (measured(*head_) != measured(now) ? measured(*head_) : record.set <= head_set_)) return;
  head_ = now;
  head_set_ = record.set;
  side_.reset();
  bool both = false;
  for (std::size_t r = 0; r < turned_.size(); ++r) {
    if (!turned_[r] || record.signals[r].state != static_cast<std::uint8_t>(message::State::on)) continue;
    both = both || (side_ && *side_ != *turned_[r]);
    side_ = turned_[r];
  }
  if (both) side_.reset();
}

page::PageStep Steps::step() const {
  page::PageStep out;
  out.step = *number_;
  out.lab_us = lab_us_;
  out.signals.reserve(rows_.size());
  for (const Row& row : rows_) {
    const auto state = row.on ? message::State::on : row.why ? message::State::not_measured : message::State::off;
    out.signals.push_back({static_cast<std::uint8_t>(state), static_cast<std::uint8_t>(row.on ? 0 : row.why),
                           or_none(row.line.value), or_none(row.line.threshold)});
  }
  if (heads_ && head_) {
    page::PageHead& head = out.head.emplace();
    head.provisional = (head_->flags & message::kHeadProvisional) != 0;
    head.state = head_->state;
    head.side = side_;
    head.why = measured(*head_) ? std::uint8_t{0} : head_why_;
    if (measured(*head_)) {
      head.deg.emplace();
      head.deg_error.emplace();
      head.deg_noise.emplace();
      std::copy(head_->deg.begin(), head_->deg.end(), head.deg->begin());
      std::copy(head_->deg_error.begin(), head_->deg_error.end(), head.deg_error->begin());
      std::copy(head_->deg_noise.begin(), head_->deg_noise.end(), head.deg_noise->begin());
    }
  }
  return out;
}

namespace page {

PageTable page_table(const SignalSet& signals, const message::Table& table, std::uint32_t run) {
  PageTable out;
  out.run = run;
  const auto kinds = kinds_of(signals);
  for (std::size_t r = 0; r < signals.rules.size(); ++r) {
    out.signals.push_back({signals.rules[r].name, kinds[r]});
    if (signals.rules[r].kind == RuleKind::head_still && !out.head_still) out.head_still = signals.rules[r].name;
  }
  std::vector<std::optional<double>> floors(signals.keypoints);
  for (const Rule& rule : signals.rules) {
    if (!reads_keypoints(rule.kind) || rule.pair) continue;
    const auto read = [&](std::size_t k) { floors[k] = floors[k] ? std::max(*floors[k], rule.floor) : rule.floor; };
    for (std::size_t k : rule.keypoints) read(k);
    if (reads_reference(rule.kind))
      for (std::size_t k : rule.reference) read(k);
  }
  std::size_t at = 0;
  for (std::size_t slot = 0; slot < message::kSlots; ++slot) {
    PageCamera& camera = out.cameras[slot];
    camera.role = table.cameras[slot].role;
    camera.keypoints = table.cameras[slot].keypoints;
    for (std::size_t i = 0; i < camera.keypoints.size(); ++i, ++at)
      camera.floors.push_back(at < floors.size() ? floors[at] : std::nullopt);
  }
  return out;
}

}  // namespace page

}  // namespace xspectator
