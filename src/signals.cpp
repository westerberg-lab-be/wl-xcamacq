// Named signals, set by set (docs/contracts/signals.md). wl_xspectator/signalsref.py's `Signals` is the reference, and
// the tests require the same states, reasons and counts from both, set by set.

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

#include "xspectator/signals.hpp"

namespace xspectator {

namespace {

using message::Keypoint;
using message::SignalState;
using message::State;

constexpr std::uint64_t kNone = std::numeric_limits<std::uint64_t>::max();

std::uint64_t sets_of(double ms, double rate_hz) noexcept {
  return static_cast<std::uint64_t>(std::ceil(ms * rate_hz / 1000.0));
}

std::uint8_t why_of_status(std::uint8_t status) noexcept {
  switch (status) {
    case 0: return 0;
    case 1:
    case 2: return 1;  // no frame, camera lost: the camera
    case 3: return 2;  // the lamp
    case 4: return 3;  // the model
    case 6: return 10;  // blocked
    default: return 1;
  }
}

double distance(double ax, double ay, double bx, double by) noexcept {
  const double dx = ax - bx, dy = ay - by;
  return std::sqrt(dx * dx + dy * dy);
}

double distance(const Keypoint& a, const Keypoint& b) noexcept { return distance(a.x, a.y, b.x, b.y); }

bool inside(double x, double y, const std::vector<std::array<double, 2>>& polygon) noexcept {
  bool in = false;
  for (std::size_t i = 0, j = polygon.size() - 1; i < polygon.size(); j = i++) {
    const double xi = polygon[i][0], yi = polygon[i][1], xj = polygon[j][0], yj = polygon[j][1];
    if (((yi > y) != (yj > y)) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) in = !in;
  }
  return in;
}

bool measured(const Keypoint& k, double floor) noexcept {
  return std::isfinite(k.x) && std::isfinite(k.y) && std::isfinite(k.likelihood) && k.likelihood >= floor;
}

std::uint8_t lower(std::uint8_t a, std::uint8_t b) noexcept { return a == 0 ? b : b == 0 ? a : std::min(a, b); }

}  // namespace

Signals::Signals(const SignalSet& signals, double rate_hz)
    : rules_(signals.rules),
      order_(signals.order),
      sound_(signals.sound),
      rate_hz_(rate_hz),
      keypoints_(signals.keypoints),
      features_(signals.features) {
  if (!(std::isfinite(rate_hz) && rate_hz > 0)) throw std::invalid_argument("Signals: rate_hz is not above 0");
  held_.resize(rules_.size());
  kept_.assign(rules_.size(), 0);
  history_.resize(rules_.size());
  std::size_t most = 0;
  for (std::size_t r = 0; r < rules_.size(); ++r) {
    Held& h = held_[r];
    h.on_sets = sets_of(rules_[r].on_after_ms, rate_hz_);
    h.off_sets = sets_of(rules_[r].off_after_ms, rate_hz_);
    if (rules_[r].kind != RuleKind::moving) continue;
    History& hist = history_[r];
    hist.sets = static_cast<std::size_t>(sets_of(rules_[r].window_ms, rate_hz_));
    hist.set.assign(hist.sets + 1, kNone);
    hist.good.assign(hist.sets + 1, 0);
    hist.xy.assign((hist.sets + 1) * rules_[r].keypoints.size() * 2, 0.0);
    most = std::max(most, rules_[r].keypoints.size());
  }
  scratch_.assign(most, 0.0);
}

void Signals::reset() noexcept {
  for (Held& h : held_) h.on = h.pending = false, h.since = 0, h.changes = 0, h.why = 1;
  for (History& hist : history_) {
    std::fill(hist.set.begin(), hist.set.end(), kNone);
    std::fill(hist.good.begin(), hist.good.end(), 0);
  }
}

void Signals::step(std::uint64_t set, std::span<const Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
                   std::span<const float> features, std::span<SignalState> out) noexcept {
  if (out.size() != rules_.size()) return;
  for (std::size_t r : order_) {
    Held& h = held_[r];
    const auto say = [&] {
      const State state = h.why ? State::not_measured : h.on ? State::on : State::off;
      out[r] = {static_cast<std::uint8_t>(state), h.why, h.changes};
    };
    kept_[r] = kept(r, keypoints, status) ? 1 : 0;
    if (kept_[r]) {
      say();
      continue;
    }
    const Raw now = raw(r, set, keypoints, status, features, out);
    h.why = now.why;
    if (now.why != 0) {
      if (h.on) ++h.changes;  // an end: the "on" stopped being known
      h.on = h.pending = false;
      say();
      continue;
    }
    if (now.on == h.on) {
      h.pending = false;
    } else {
      if (!h.pending || set < h.since) {
        h.pending = true;
        h.since = set;
      }
      if (set - h.since >= (now.on ? h.on_sets : h.off_sets)) {
        h.on = now.on;
        h.pending = false;
        ++h.changes;
      }
    }
    say();
  }
}

/// Whether nothing the signal reads was due in this set.
bool Signals::kept(std::size_t r, std::span<const Keypoint> keypoints,
                   std::span<const std::uint8_t, message::kSlots> status) const noexcept {
  const Rule& rule = rules_[r];
  if (rule.kind == RuleKind::any || rule.kind == RuleKind::all)
    return std::all_of(rule.of.begin(), rule.of.end(), [&](std::size_t i) { return kept_[i] != 0; });
  return rule.kind != RuleKind::sound && !rule.pair && keypoints.size() == keypoints_ &&
         status[static_cast<std::size_t>(rule.slot)] == static_cast<std::uint8_t>(message::Status::not_due);
}

Signals::Raw Signals::raw(std::size_t r, std::uint64_t set, std::span<const Keypoint> keypoints,
                          std::span<const std::uint8_t, message::kSlots> status, std::span<const float> features,
                          std::span<const SignalState> out) noexcept {
  const Rule& rule = rules_[r];
  const auto state = [&](std::size_t i) { return static_cast<State>(out[i].state); };
  if (rule.kind == RuleKind::any || rule.kind == RuleKind::all) {
    std::uint8_t why = 0;
    bool decided = false;
    for (std::size_t i : rule.of) {
      if (rule.kind == RuleKind::any && state(i) == State::on) decided = true;
      if (rule.kind == RuleKind::all && state(i) == State::off) decided = true;
      if (state(i) == State::not_measured) why = lower(why, out[i].why);
    }
    if (decided) return {rule.kind == RuleKind::any, 0};
    if (why) return {false, why};
    return {rule.kind == RuleKind::all, 0};
  }
  if (rule.kind == RuleKind::sound) {
    if (features.size() != features_) return {false, 4};
    const float value = features[rule.feature];
    if (std::isnan(value)) {
      const bool unset = (rule.band == 1 && !sound_.band1) || (rule.band == 2 && !sound_.band2);
      return {false, static_cast<std::uint8_t>(unset ? 6 : 4)};
    }
    return {static_cast<double>(value) > rule.above, 0};
  }
  if (rule.pair) return {false, 5};
  if (keypoints.size() != keypoints_) return {false, 3};
  std::uint8_t why = why_of_status(status[static_cast<std::size_t>(rule.slot)]);
  const bool places = rule.kind == RuleKind::inside || rule.kind == RuleKind::apart || rule.kind == RuleKind::moving;
  if (places && !why) {  // a camera not measured gives no keypoint: the reason is the camera's
    bool all_measured = true;
    for (std::size_t k : rule.keypoints) all_measured = all_measured && measured(keypoints[k], rule.floor);
    if (rule.kind != RuleKind::inside)
      for (std::size_t k : rule.reference) all_measured = all_measured && measured(keypoints[k], rule.floor);
    if (!all_measured) why = 7;
  }
  if (why) return {false, why};
  switch (rule.kind) {
    case RuleKind::inside: {
      const Keypoint& k = keypoints[rule.keypoints[0]];
      return {inside(k.x, k.y, rule.polygon), 0};
    }
    case RuleKind::apart:
      return {distance(keypoints[rule.keypoints[0]], keypoints[rule.keypoints[1]]) >
                  rule.ratio * distance(keypoints[rule.reference[0]], keypoints[rule.reference[1]]),
              0};
    case RuleKind::seen:
      return {keypoints[rule.keypoints[0]].likelihood >= rule.floor, 0};
    case RuleKind::present: {
      std::size_t seen = 0;
      for (std::size_t k : rule.keypoints) seen += keypoints[k].likelihood >= rule.floor ? 1 : 0;
      return {static_cast<double>(seen) >= rule.share * static_cast<double>(rule.keypoints.size()), 0};
    }
    case RuleKind::moving:
      return moving(r, set, keypoints);
    default:
      return {false, 0};
  }
}

Signals::Raw Signals::moving(std::size_t r, std::uint64_t set, std::span<const Keypoint> keypoints) noexcept {
  const Rule& rule = rules_[r];
  History& hist = history_[r];
  const std::size_t n = rule.keypoints.size(), slots = hist.sets + 1;
  // The oldest set of the window [set - W, set - 1] that was measured.
  std::size_t then = slots;
  for (std::size_t i = 0; i < slots; ++i) {
    const std::uint64_t s = hist.set[i];
    if (s == kNone || !hist.good[i] || s >= set || set - s > hist.sets) continue;
    if (then == slots || s < hist.set[then]) then = i;
  }
  Raw result{false, 0};
  if (then != slots) {
    const double seconds = static_cast<double>(set - hist.set[then]) / rate_hz_;
    const double* old = hist.xy.data() + then * n * 2;
    for (std::size_t i = 0; i < n; ++i) {
      const Keypoint& k = keypoints[rule.keypoints[i]];
      scratch_[i] = distance(k.x, k.y, old[2 * i], old[2 * i + 1]) / seconds;
    }
    const auto first = scratch_.begin(), end = scratch_.begin() + static_cast<std::ptrdiff_t>(n);
    std::sort(first, end);
    const double median = n % 2 ? scratch_[n / 2] : (scratch_[n / 2 - 1] + scratch_[n / 2]) / 2;
    result.on = median > rule.speed * distance(keypoints[rule.reference[0]], keypoints[rule.reference[1]]);
  }
  const std::size_t slot = static_cast<std::size_t>(set % slots);
  hist.set[slot] = set;
  hist.good[slot] = 1;
  double* now = hist.xy.data() + slot * n * 2;
  for (std::size_t i = 0; i < n; ++i) {
    now[2 * i] = keypoints[rule.keypoints[i]].x;
    now[2 * i + 1] = keypoints[rule.keypoints[i]].y;
  }
  return result;
}

}  // namespace xspectator
