// Named signals, set by set (docs/contracts/signals.md). wl_xspectator/signalsref.py's `Signals` is the reference, and
// the tests require the same states, reasons and counts from both, set by set.

#include <algorithm>
#include <cmath>
#include <limits>
#include <numbers>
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

/// The key of the time a kind looks back over; null for one that does not.
const char* looks_back(RuleKind kind) noexcept {
  switch (kind) {
    case RuleKind::moving:
    case RuleKind::head_turning: return "window_ms";
    case RuleKind::head_still: return "for_ms";
    case RuleKind::turned: return "last_ms";
    default: return nullptr;
  }
}
double time_back(const Rule& rule) noexcept {
  return rule.kind == RuleKind::head_still ? rule.for_ms : rule.kind == RuleKind::turned ? rule.last_ms : rule.window_ms;
}

double radians(double degrees) noexcept { return degrees * (std::numbers::pi / 180); }
double degrees(double radians) noexcept { return radians * (180 / std::numbers::pi); }
double short_way(double degrees) noexcept { return std::remainder(degrees, 360.0); }

double side_mm(const Vec3& a, const Vec3& b, const Vec3& c, const Vec3& d) noexcept {  // |b - a + c - d|
  double sum = 0;
  for (std::size_t i = 0; i < 3; ++i) sum += (b[i] - a[i] + c[i] - d[i]) * (b[i] - a[i] + c[i] - d[i]);
  return std::sqrt(sum);
}

std::uint8_t lower(std::uint8_t a, std::uint8_t b) noexcept { return a == 0 ? b : b == 0 ? a : std::min(a, b); }

/// Puts `now` in the ring and forgets every set after it: one that jumped back begins again.
void keep(auto& ring, const auto& now) noexcept {
  for (auto& seen : ring) seen.used = seen.used && seen.set < now.set;
  ring[static_cast<std::size_t>(now.set % ring.size())] = now;
}

}  // namespace

void check_every(const std::array<std::uint32_t, message::kSlots>& every) {
  if (std::find(every.begin(), every.end(), 0U) != every.end())
    throw std::invalid_argument("every is not " + std::to_string(message::kSlots) + " whole numbers from 1");
}

std::vector<std::size_t> face_slots(const message::Table& table) {
  std::vector<std::size_t> faces;
  for (std::size_t slot = 0; slot < table.cameras.size(); ++slot) {
    const std::string& role = table.cameras[slot].role;
    if (role == "face_left" || role == "face_right" || role == "face_front") faces.push_back(slot);
  }
  return faces;
}

bool no_face_due(std::span<const std::size_t> faces, std::span<const std::uint8_t, message::kSlots> status) noexcept {
  bool idle = false;
  for (std::size_t slot : faces) {
    if (status[slot] == static_cast<std::uint8_t>(message::Status::not_due))
      idle = true;
    else if (status[slot] != static_cast<std::uint8_t>(message::Status::blocked))
      return false;
  }
  return idle;
}

bool covers_screen(const std::vector<std::array<double, 2>>& area, const Calibration& calibration) {
  const auto& [a, b, c, d] = calibration.data().screen;
  const double x = side_mm(a, b, c, d) / 4 - kScreenOffMm, y = side_mm(d, a, b, c) / 4 - kScreenOffMm;
  if (!(inside(-x, -y, area) && inside(-x, y, area) && inside(x, -y, area) && inside(x, y, area))) return false;
  for (std::size_t i = 0, j = area.size() - 1; i < area.size(); j = i++) {  // and no edge of it runs through the screen
    double from = 0, to = 1;  // the part of the edge that is inside, as shares of it
    const std::array<double, 2> most{x, y};
    for (std::size_t k = 0; k < 2; ++k) {
      const double at = area[j][k], along = area[i][k] - at;
      if (along == 0) {
        if (std::abs(at) >= most[k]) to = -1;
        continue;
      }
      const double in = (-most[k] - at) / along, out = (most[k] - at) / along;
      from = std::max(from, std::min(in, out));
      to = std::min(to, std::max(in, out));
    }
    if (from < to) return false;
  }
  return true;
}

Signals::Signals(const SignalSet& signals, double rate_hz, const SignalsRig& rig)
    : rules_(signals.rules),
      order_(signals.order),
      sound_(signals.sound),
      rate_hz_(rate_hz),
      keypoints_(signals.keypoints),
      features_(signals.features) {
  if (!(std::isfinite(rate_hz) && rate_hz > 0)) throw std::invalid_argument("Signals: rate_hz is not above 0");
  check_every(rig.every);
  every_ = rig.every;
  faces_ = face_slots(signals.table);
  if (rig.calibration) {
    calibration_ = *rig.calibration;
    for (const Vec3& corner : calibration_->data().screen)
      for (std::size_t i = 0; i < 3; ++i) screen_[i] += corner[i] / 4;
  }
  if (rig.shape) shape_ = *rig.shape;
  if (signals.head) floor_ = signals.head->likelihood_floor;
  if (std::any_of(rules_.begin(), rules_.end(), [](const Rule& r) { return reads_head(r.kind); })) {
    const auto same = [](const char* key, const std::string& named, const std::string& here) {
      if (named != here)
        throw SignalsError(std::string(key) + ": in the message's table is '" + named + "', not '" + here + "'", key);
    };
    same("head.calibration", signals.table.head.calibration, calibration_ ? calibration_->id() : "");
    same("head.shape", signals.table.head.shape, shape_ ? shape_->label() : "");
  }
  std::uint32_t face_every = 0;  // between two sets that a face camera is due in lie at most this many
  for (std::size_t slot : faces_) face_every = face_every ? std::min(face_every, rig.every[slot]) : rig.every[slot];
  for (const Rule& rule : rules_) {
    const char* key = looks_back(rule.kind);
    if (!key || rule.pair) continue;
    const std::uint32_t every = rule.kind == RuleKind::moving ? rig.every[static_cast<std::size_t>(rule.slot)] : face_every;
    if (sets_of(time_back(rule), rate_hz_) >= every) continue;
    const std::string name = "signal." + rule.name + "." + key;
    throw SignalsError(name + ": does not reach the camera's picture before, " + std::to_string(every) + " sets back", name);
  }
  std::size_t from = 0;
  for (std::size_t slot = 0; slot < signals.table.cameras.size(); ++slot) {
    const message::CameraEntry& camera = signals.table.cameras[slot];
    const bool left = camera.role == "face_left", side = left || camera.role == "face_right";
    if (side) sides_[left ? 0 : 1].slot = slot;
    const bool face = std::find(faces_.begin(), faces_.end(), slot) != faces_.end();
    for (std::size_t k = 0; face && shape_ && k < camera.keypoints.size(); ++k) {
      if (std::none_of(shape_->points().begin(), shape_->points().end(),
                       [&](const HeadPoint& p) { return p.name == camera.keypoints[k]; }))
        continue;
      head_points_.push_back({slot, from + k});
      if (side) sides_[left ? 0 : 1].points.push_back(from + k);
    }
    from += camera.keypoints.size();
  }
  heads_.resize(rules_.size());
  for (std::size_t r = 0; r < rules_.size(); ++r) {
    if (!reads_head(rules_[r].kind) || !looks_back(rules_[r].kind)) continue;
    heads_[r].back = sets_of(time_back(rules_[r]), rate_hz_);
    // A head at rest is told from a picture at or before `for_ms` ago, which may lie one more `every` back.
    if (rules_[r].kind == RuleKind::head_still) heads_[r].ring.resize(static_cast<std::size_t>(2 * heads_[r].back + 1));
    if (rules_[r].kind == RuleKind::head_turning) heads_[r].ring.resize(static_cast<std::size_t>(heads_[r].back + 1));
  }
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
    hist.why.assign(hist.sets + 1, 0);
    hist.xy.assign((hist.sets + 1) * rules_[r].keypoints.size() * 2, 0.0);
    most = std::max(most, rules_[r].keypoints.size());
  }
  scratch_.assign(most, 0.0);
}

void Signals::reset() noexcept {
  for (Held& h : held_) h.on = h.pending = false, h.since = 0, h.changes = 0, h.why = 1;
  for (History& hist : history_) std::fill(hist.set.begin(), hist.set.end(), kNone);
  for (Heads& heads : heads_) {
    for (Seen& seen : heads.ring) seen.used = false;
    heads.last.reset();
  }
}

void Signals::step(std::uint64_t set, std::span<const Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
                   const message::Head& head, std::span<const float> features, std::span<SignalState> out) noexcept {
  if (out.size() != rules_.size()) return;
  for (std::size_t r : order_) {
    Held& h = held_[r];
    const auto say = [&] {
      const State state = h.why ? State::not_measured : h.on ? State::on : State::off;
      out[r] = {static_cast<std::uint8_t>(state), h.why, h.changes};
    };
    kept_[r] = kept(r, keypoints, status) ? 1 : 0;
    if (kept_[r]) {
      if (rules_[r].kind == RuleKind::head_still) {  // a set that is no gap in its time
        Seen idle;
        idle.set = set;
        idle.used = true;
        idle.due = false;
        keep(heads_[r].ring, idle);
      }
      say();
      continue;
    }
    const Raw now = raw(r, set, keypoints, status, head, features, out);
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
  if (reads_head(rule.kind)) return keypoints.size() == keypoints_ && no_face_due(faces_, status);
  return rule.kind != RuleKind::sound && !rule.pair && keypoints.size() == keypoints_ &&
         status[static_cast<std::size_t>(rule.slot)] == static_cast<std::uint8_t>(message::Status::not_due);
}

Signals::Raw Signals::raw(std::size_t r, std::uint64_t set, std::span<const Keypoint> keypoints,
                          std::span<const std::uint8_t, message::kSlots> status, const message::Head& head,
                          std::span<const float> features, std::span<const SignalState> out) noexcept {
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
  if (reads_head(rule.kind)) return of_head(r, set, keypoints, status, head);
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
  if (rule.kind == RuleKind::moving) return moving(r, set, keypoints, why);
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
    default:
      return {false, 0};
  }
}

Signals::Raw Signals::moving(std::size_t r, std::uint64_t set, std::span<const Keypoint> keypoints,
                             std::uint8_t why) noexcept {
  const Rule& rule = rules_[r];
  History& hist = history_[r];
  const std::size_t n = rule.keypoints.size(), slots = hist.sets + 1;
  // The oldest set of the window [set - W, set - 1] that was measured, and the lowest reason of those that were not.
  std::size_t then = slots;
  std::uint8_t gap = 0;
  for (std::size_t i = 0; i < slots; ++i) {
    if (hist.set[i] == kNone) continue;
    if (hist.set[i] >= set) {  // the sets jumped back: it begins again
      hist.set[i] = kNone;
      continue;
    }
    if (set - hist.set[i] > hist.sets) continue;
    if (hist.why[i])
      gap = lower(gap, hist.why[i]);
    else if (then == slots || hist.set[i] < hist.set[then])
      then = i;
  }
  Raw result{false, why};
  if (!why && then == slots) result.why = gap ? gap : std::uint8_t{1};  // with no place before, no speed is known
  if (!why && then != slots) {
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
  hist.why[slot] = why;
  double* now = hist.xy.data() + slot * n * 2;
  for (std::size_t i = 0; i < n; ++i) {
    now[2 * i] = keypoints[rule.keypoints[i]].x;
    now[2 * i + 1] = keypoints[rule.keypoints[i]].y;
  }
  return result;
}

// ---- The head ----

Signals::Raw Signals::of_head(std::size_t r, std::uint64_t set, std::span<const Keypoint> keypoints,
                              std::span<const std::uint8_t, message::kSlots> status, const message::Head& head) noexcept {
  const Rule& rule = rules_[r];
  Seen now;
  now.set = set;
  now.used = true;
  bool measured = head.state == static_cast<std::uint8_t>(State::off);
  for (std::size_t i = 0; i < 3; ++i) {
    now.at[i] = head.mm[i];
    now.at[i + 3] = head.deg[i];
    // Between two heads on the same points every fixed error cancels, and the noise is left; against the world all of it counts.
    const bool change = rule.kind == RuleKind::head_still || rule.kind == RuleKind::head_turning;
    now.error[i] = change ? head.mm_noise[i] : head.mm_error[i];
    now.error[i + 3] = change ? head.deg_noise[i] : head.deg_error[i];
    now.fit[i] = head.mm_fit[i];
    now.fit[i + 3] = head.deg_fit[i];
  }
  for (std::size_t i = 0; i < 6; ++i)
    measured = measured && std::isfinite(now.at[i]) && std::isfinite(now.error[i]) && std::isfinite(now.fit[i]);
  bool lost = false;  // no head was found, with the pictures there
  if (keypoints.size() != keypoints_) {
    now.why = 3;
  } else if (std::all_of(faces_.begin(), faces_.end(), [&](std::size_t slot) {
               return status[slot] == static_cast<std::uint8_t>(message::Status::blocked);
             })) {
    now.why = 10;
  } else if (!calibration_) {
    now.why = 5;
  } else if (!shape_ || !floor_) {
    now.why = 6;
  } else if (!measured) {
    now.why = head.why ? head.why : std::uint8_t{7};
    lost = true;
  } else {
    now.why = error_of(rule, now) <= rule.error_most ? 0 : 11;
    rests_on(keypoints, status, head, now);
  }
  if (rule.kind == RuleKind::head_still) return still(r, now, status);
  if (rule.kind == RuleKind::head_turning) return turning(r, now);
  if (rule.kind == RuleKind::turned && lost) return face_lost(r, set, keypoints, status, now.why);
  if (now.why) return {false, now.why};
  if (rule.kind == RuleKind::head_in) {
    bool in = true;
    for (std::size_t i = 0; i < 3; ++i) in = in && rule.box[0][i] <= now.at[i] && now.at[i] <= rule.box[1][i];
    return {in, 0};
  }
  if (rule.kind == RuleKind::turned) {
    heads_[r].last = set;
    heads_[r].turn = now.at[3];
    return {rule.side == page::Side::left ? now.at[3] >= rule.from_deg : now.at[3] <= -rule.from_deg, 0};
  }
  // The skull's z axis, R (0, 0, 1); a tilt does not move it.
  const double turn = radians(now.at[3]), nod = radians(now.at[4]);
  const Vec3 from{now.at[0], now.at[1], now.at[2]};
  const Vec3 to{from[0] + std::sin(turn) * std::cos(nod), from[1] + std::sin(nod), from[2] + std::cos(turn) * std::cos(nod)};
  Vec2 met{};
  return {calibration_->meet_screen(from, to, met) && inside(met[0], met[1], rule.polygon), 0};
}

void Signals::rests_on(std::span<const Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
                       const message::Head& head, Seen& now) const noexcept {
  const std::size_t most = std::min(head_points_.size(), now.on.size());
  for (std::size_t i = 0; i < most; ++i) {
    const HeadPointSeen& p = head_points_[i];
    now.on[i] = status[p.slot] == static_cast<std::uint8_t>(message::Status::measured) && measured(keypoints[p.keypoint], *floor_);
  }
  now.known = head.left_out == 0 && now.on.count() == head.used;
}

/// What is held against `error_most`: degrees or mm.
double Signals::error_of(const Rule& rule, const Seen& now) const noexcept {
  const auto& e = now.error;
  const double place = std::max({e[0], e[1], e[2]});
  if (rule.kind == RuleKind::head_in) return place;
  if (rule.kind == RuleKind::head_still) return *std::max_element(e.begin(), e.end());
  if (rule.kind != RuleKind::facing) return e[3];
  double far = 0;
  for (std::size_t i = 0; i < 3; ++i) far += (screen_[i] - now.at[i]) * (screen_[i] - now.at[i]);
  const double by_place = degrees(std::atan2(place, std::sqrt(far)));
  const double angle = std::max(e[3], e[4]);
  return std::sqrt(angle * angle + by_place * by_place);
}

namespace {

/// Why no head of the window is known: the lowest reason in it, or the camera's, with no picture yet.
std::uint8_t gap_why(const auto& ring, std::uint64_t set, std::uint64_t back) noexcept {
  std::uint8_t why = 0;
  for (const auto& seen : ring)
    if (seen.used && seen.set < set && set - seen.set <= back) why = lower(why, seen.why);
  return why ? why : std::uint8_t{1};
}

}  // namespace

/// Whether a face camera takes a picture in a set of this number: for the sets that never came.
bool Signals::face_due(std::uint64_t set, std::span<const std::uint8_t, message::kSlots> status) const noexcept {
  return std::any_of(faces_.begin(), faces_.end(), [&](std::size_t slot) {
    return status[slot] != static_cast<std::uint8_t>(message::Status::blocked) && set % every_[slot] == 0;
  });
}

Signals::Raw Signals::still(std::size_t r, const Seen& now, std::span<const std::uint8_t, message::kSlots> status) noexcept {
  const Rule& rule = rules_[r];
  auto& ring = heads_[r].ring;
  const std::uint64_t back = heads_[r].back;
  keep(ring, now);
  if (now.why) return {false, now.why};
  // Back over every set a face camera was due in, to the first at or before `for_ms` ago.
  std::array<double, 6> low{}, high{}, fit = now.fit;  // from now's
  // The same of the heads that rest on the points now's rests on: those show a movement by their noise, whatever the others do.
  std::array<double, 6> low_same{}, high_same{}, noise = now.error;
  std::uint8_t gap = 0;
  bool whole = false, cancels = now.same_points(now);
  for (std::uint64_t ago = 1; ago < ring.size() && ago <= now.set && !whole; ++ago) {
    const std::uint64_t set = now.set - ago;
    const Seen& seen = ring[static_cast<std::size_t>(set % ring.size())];
    const bool came = seen.used && seen.set == set;
    if (came ? !seen.due : !face_due(set, status)) continue;
    whole = ago >= back;
    if (!came || seen.why) {
      gap = lower(gap, came ? seen.why : std::uint8_t{1});
      continue;
    }
    const bool same = now.same_points(seen);
    cancels = cancels && same;
    for (std::size_t i = 0; i < 6; ++i) {
      const double off = i < 3 ? seen.at[i] - now.at[i] : short_way(seen.at[i] - now.at[i]);
      low[i] = std::min(low[i], off);
      high[i] = std::max(high[i], off);
      fit[i] = std::max(fit[i], seen.fit[i]);
      if (!same) continue;
      low_same[i] = std::min(low_same[i], off);
      high_same[i] = std::max(high_same[i], off);
      noise[i] = std::max(noise[i], seen.error[i]);
    }
  }
  if (!whole) gap = lower(gap, 1);  // the run is not that old
  const auto moved = [&](std::size_t i, double apart, double e) {
    return apart > (i < 3 ? rule.within_mm : rule.within_deg) + kBeyondNoise * std::sqrt(2.0) * e;
  };
  for (std::size_t i = 0; i < 6; ++i)
    if (moved(i, high_same[i] - low_same[i], noise[i])) return {false, 0};  // it moved, whatever the gaps hide
  const std::array<double, 6>& error = cancels ? noise : fit;
  if (!cancels && *std::max_element(fit.begin(), fit.end()) > rule.error_most)  // one head on other points is enough
    return {false, lower(gap, 11)};
  bool unsure = false;
  for (std::size_t i = 0; i < 6; ++i) {
    const double apart = high[i] - low[i];
    if (moved(i, apart, error[i])) return {false, 0};
    unsure = unsure || apart > (i < 3 ? rule.within_mm : rule.within_deg);
  }
  const std::uint8_t why = lower(gap, unsure ? std::uint8_t{11} : std::uint8_t{0});
  return {why == 0, why};
}

Signals::Raw Signals::turning(std::size_t r, const Seen& now) noexcept {
  const Rule& rule = rules_[r];
  auto& ring = heads_[r].ring;
  const std::uint64_t back = heads_[r].back;
  keep(ring, now);
  if (now.why) return {false, now.why};
  const Seen* then = nullptr;  // the oldest head of the window
  const Seen* same = nullptr;  // the oldest that rests on the points now's rests on
  for (const Seen& seen : ring) {
    if (!seen.used || seen.why || seen.set >= now.set || now.set - seen.set > back) continue;
    if (!then || seen.set < then->set) then = &seen;
    if (now.same_points(seen) && (!same || seen.set < same->set)) same = &seen;
  }
  if (!then) return {false, gap_why(ring, now.set, back)};
  // How far it turned since `old` beyond the rule's own speed, the way asked.
  const auto beyond = [&](const Seen& old) {
    double turned = std::abs(short_way(now.at[3] - old.at[3]));
    if (rule.way != Way::any) {  // by how much it is nearer the screen's center, seen from where the head is now
      const double middle = degrees(std::atan2(screen_[0] - now.at[0], screen_[2] - now.at[2]));
      turned = std::abs(short_way(old.at[3] - middle)) - std::abs(short_way(now.at[3] - middle));
      if (rule.way == Way::away) turned = -turned;
    }
    return turned - rule.faster_deg_s * (static_cast<double>(now.set - old.set) / rate_hz_);
  };
  const auto noise = [](double a, double b) { return kBeyondNoise * std::sqrt(a * a + b * b); };
  const double over = beyond(*then);
  // Over the whole window it is faster, and heads on the same points show that it is no jump between points.
  if (over > 0 && same && beyond(*same) > noise(now.error[3], same->error[3])) return {true, 0};
  if (same != then) {
    if (std::max(now.fit[3], then->fit[3]) > rule.error_most) return {false, 11};
    if (over > noise(now.fit[3], then->fit[3])) return {true, 0};
  }
  return {false, static_cast<std::uint8_t>(over > 0 ? 11 : 0)};
}

/// By the last direction and by the side camera that sees more of the head; not measured where they do not agree, nor without
/// a picture of both: a camera that gave none does not see less.
Signals::Raw Signals::face_lost(std::size_t r, std::uint64_t set, std::span<const Keypoint> keypoints,
                                std::span<const std::uint8_t, message::kSlots> status, std::uint8_t why) const noexcept {
  const Rule& rule = rules_[r];
  const Heads& heads = heads_[r];
  std::array<std::size_t, 2> seen{};
  bool pictures = true;
  std::uint8_t out = 0;  // why a side camera is
  for (std::size_t s = 0; s < sides_.size(); ++s) {
    const std::uint8_t now = status[sides_[s].slot];
    if (now != static_cast<std::uint8_t>(message::Status::measured)) {
      pictures = false;
      if (now != static_cast<std::uint8_t>(message::Status::not_due)) out = lower(out, why_of_status(now));
      continue;
    }
    for (std::size_t k : sides_[s].points) seen[s] += measured(keypoints[k], *floor_) ? 1 : 0;
  }
  if (!pictures) return {false, out ? out : why};
  if (!heads.last || set < *heads.last || set - *heads.last > heads.back) return {false, why};
  if (std::abs(heads.turn) < rule.from_deg || seen[0] == seen[1]) return {false, why};
  const bool left = heads.turn > 0;
  if (left != (seen[0] > seen[1])) return {false, why};
  return {left == (rule.side == page::Side::left), 0};
}

}  // namespace xspectator
