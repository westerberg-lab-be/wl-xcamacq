// States and the animal's usual (docs/contracts/states.md). wl_xspectator/statesref.py is the reference, and the tests
// require the same states, reasons and factors from both, set by set.

#include "xspectator/states.hpp"

#include <algorithm>
#include <cmath>

namespace xspectator {

namespace {

using message::Keypoint;
using message::State;

constexpr double kDbToLog = 0.11512925464970229;  // ln(10) / 20
constexpr double kMaxFactor = 1e10;               // well under the page message's largest number
constexpr std::uint8_t kModel = 3, kSoundInput = 4, kNotSet = 6, kLikelihood = 7;  // whys

std::uint64_t sets_of(double ms, double rate_hz) {
  if (!(std::isfinite(rate_hz) && rate_hz > 0)) throw std::invalid_argument("States: rate_hz is not above 0");
  return static_cast<std::uint64_t>(std::ceil(ms * rate_hz / 1000.0));
}

std::uint8_t why_of_status(std::uint8_t status) noexcept {
  switch (status) {
    case 0: return 0;
    case 3: return 2;   // the lamp
    case 4: return 3;   // the model
    case 6: return 10;  // blocked
    default: return 1;  // the camera
  }
}

double distance(double ax, double ay, double bx, double by) noexcept {
  const double dx = ax - bx, dy = ay - by;
  return std::sqrt(dx * dx + dy * dy);
}
double distance(const Keypoint& a, const Keypoint& b) noexcept { return distance(a.x, a.y, b.x, b.y); }

/// Of sorted values, at least one.
double middle(std::span<const double> sorted) noexcept {
  const std::size_t n = sorted.size();
  return n % 2 ? sorted[n / 2] : (sorted[n / 2 - 1] + sorted[n / 2]) / 2;
}

StateNow not_measured(std::uint8_t why) { return {static_cast<std::uint8_t>(State::not_measured), why, 0, {}}; }

/// Sets a state that nothing holds, keeping its storage; what is out stands.
void say(StateNow& now, State state, std::uint8_t why, std::int64_t since) noexcept {
  now.state = static_cast<std::uint8_t>(state);
  now.why = why;
  now.since_lab_us = since;
  now.sources.clear();
}

}  // namespace

// ---- One source's last sets ----

States::Window::Window(std::size_t sets, std::uint32_t every) : every_(every), ring_(sets) { sorted_.reserve(sets); }

std::uint64_t States::Window::never_came(std::uint64_t first, std::uint64_t last) const noexcept {
  const std::uint64_t due = last / every_ - (first ? (first - 1) / every_ : 0) + (first ? 0 : 1);
  return due - numbered_;
}

void States::Window::put(std::uint64_t set, Value value) noexcept {
  ring_[(begin_ + count_++) % ring_.size()] = {set, value};
  numbered_ += set % every_ == 0 ? 1 : 0;
  if (value.why)
    ++whys_[value.why];
  else
    sorted_.insert(std::upper_bound(sorted_.begin(), sorted_.end(), value.value), value.value);
}

void States::Window::forget_through(std::uint64_t set) noexcept {
  while (count_ && ring_[begin_].set <= set) {
    const Value& old = ring_[begin_].value;
    numbered_ -= ring_[begin_].set % every_ == 0 ? 1 : 0;
    if (old.why)
      --whys_[old.why];
    else
      sorted_.erase(std::lower_bound(sorted_.begin(), sorted_.end(), old.value));
    begin_ = (begin_ + 1) % ring_.size();
    --count_;
  }
}

double States::Window::median() const noexcept { return middle(sorted_); }

std::uint8_t States::Window::lowest_why(std::uint64_t first, std::uint64_t last) const noexcept {
  for (std::uint8_t why = 1; why < kNotDue; ++why)
    if (whys_[why] || (why == page::kWhyNoData && never_came(first, last))) return why;
  return page::kWhyNoData;  // its camera was due in none of them
}

// ---- States ----

States::States(const StateSet& set, Usual usual, double rate_hz, const SignalsRig& rig)
    : set_(set),
      usual_(std::move(usual)),
      rate_hz_(rate_hz),
      drowsy_hold_(sets_of(set.drowsy_hold_s * 1000, rate_hz)),
      hold_(sets_of(set.restless_hold_s * 1000, rate_hz)),
      today_sets_(sets_of(set.today_min * 60000, rate_hz)),
      today_minutes_(today_sets_ / hold_),
      most_minutes_(std::max<std::size_t>(kMaxMinutes, today_minutes_)),
      every_(rig.every) {
  check_every(every_);
  for (const Lids& eye : set_.lids) eye_slots_.push_back(eye.slot);
  if (set_.looking_away) {
    away_hold_ = sets_of(set_.looking_away->hold_s * 1000, rate_hz);
    if (rig.calibration && !covers_screen(set_.area, *rig.calibration))
      throw StatesError("looking_away.facing: the signal's area does not cover the whole screen", "looking_away.facing");
  }
  std::size_t most = most_minutes_;
  for (std::size_t i = 0; i < set_.movement.size(); ++i) {
    const Movement& m = set_.movement[i];
    Places places;
    places.sets = sets_of(m.window_ms, rate_hz);
    places.set.assign(places.sets + 1, 0);
    places.used.assign(places.sets + 1, 0);
    places.xy.assign((places.sets + 1) * m.keypoints.size() * 2, 0.0);
    sources_.push_back({m.name, m.settings, i, Window(hold_, every_[m.slot]), std::move(places), {}, 0, 0, false, {}, {}});
    most = std::max(most, m.keypoints.size());
  }
  if (set_.shaking)
    sources_.push_back({"shaking", set_.shaking_settings, std::nullopt, Window(hold_, 1), {}, {}, 0, 0, false, {}, {}});
  scratch_.reserve(most);
  eyes_.resize(set_.lids.size());

  const std::size_t from = usual_.sessions.size() - std::min(usual_.sessions.size(), set_.sessions);
  for (Source& source : sources_) {
    source.minutes.reserve(most_minutes_);
    std::vector<double> minutes;
    std::size_t kept = 0;
    for (std::size_t s = from; s < usual_.sessions.size(); ++s)
      for (const UsualSource& old : usual_.sessions[s].sources) {
        if (old.name != source.name || old.settings != source.settings || old.minutes.empty()) continue;
        ++kept;
        minutes.insert(minutes.end(), old.minutes.begin(), old.minutes.end());
      }
    if (kept == set_.sessions) {
      scratch_.reserve(minutes.size());
      source.sessions = limit(minutes);
    }
  }

  now_ = {not_measured(page::kWhyNoData), not_measured(page::kWhyNoData), not_measured(set_.looking_away ? page::kWhyNoData : kNotSet)};
  now_[0].sources.reserve(set_.lids.size());
  now_[0].out.reserve(set_.lids.size());
  now_[1].sources.reserve(sources_.size() * 2);
  now_[1].out.reserve(sources_.size());
  now_[2].sources.reserve(3);
  now_[2].out.reserve(3);
}

/// `scratch_` must have room for `minutes`. None for a median of 0: neither a limit nor a factor can be made of it.
std::optional<States::Limit> States::limit(std::span<const double> minutes) noexcept {
  auto& sorted = scratch_;
  sorted.assign(minutes.begin(), minutes.end());
  std::sort(sorted.begin(), sorted.end());
  const double median = middle(sorted);
  if (!(median > 0)) return std::nullopt;
  for (double& m : sorted) m = std::abs(m - median);
  std::sort(sorted.begin(), sorted.end());
  return Limit{median, median + set_.k * std::max(middle(sorted), set_.spread_least * median)};
}

Usual States::close(const std::string& day) const {
  if (!is_day(day)) throw UsualError("the day '" + day + "' is not YYYY-MM-DD");
  Usual out = usual_;
  UsualSession session{day, {}};
  for (const Source& source : sources_)
    if (!source.minutes.empty()) session.sources.push_back({source.name, source.settings, source.minutes});
  if (!session.sources.empty()) out.sessions.push_back(std::move(session));
  if (out.sessions.size() > set_.sessions)
    out.sessions.erase(out.sessions.begin(), out.sessions.end() - static_cast<std::ptrdiff_t>(set_.sessions));
  return out;
}

void States::step(const message::RecordView& record) noexcept {
  const std::uint64_t set = record.set;
  if (!first_)
    first_ = set;
  else if (set <= last_)
    return;
  keep_minutes_before(set);
  for (std::size_t i = 0; i < eyes_.size(); ++i)  // a due set of its camera that never came: what it was is no longer known
    if (const std::uint64_t every = every_[set_.lids[i].slot]; (set - 1) / every > last_ / every && set > last_ + 1)
      eyes_[i] = {page::kWhyNoData, false};
  if (run_) run_->not_due += idle_before(set, drowsy_hold_, eye_slots_);
  if (away_run_) away_run_->not_due += idle_before(set, away_hold_, set_.faces);
  last_ = set;
  const std::int64_t lab_us = std::max<std::int64_t>(record.mid_lab_ns, 0) / 1000;
  place_minute(lab_us);
  for (Source& source : sources_) {
    if (set >= hold_) source.window.forget_through(set - hold_);
    source.window.put(set, source.movement ? movement(source, record) : shaking(record));
  }
  keep_minutes_before(set + 1);
  make_today();
  judge_drowsy(record, lab_us);
  judge_restless(lab_us);
  if (set_.looking_away) judge_looking_away(record, lab_us);
}

/// Of the sets between the last one and `set`, which never came: how many none of the cameras was due in. A gap longer
/// than the hold ends every run, so it is not counted.
std::uint64_t States::idle_before(std::uint64_t set, std::uint64_t hold, std::span<const std::size_t> slots) const noexcept {
  if (set - last_ > hold) return 0;
  std::uint64_t idle = 0;
  for (std::uint64_t n = last_ + 1; n < set; ++n)
    idle += std::none_of(slots.begin(), slots.end(), [&](std::size_t slot) { return n % every_[slot] == 0; }) ? 1 : 0;
  return idle;
}

/// When the last set's minute began, told by its first set that knows lab time.
void States::place_minute(std::int64_t lab_us) noexcept {
  const std::uint64_t minute = (last_ - *first_) / hold_, into = (last_ - *first_) % hold_;
  if (minute_ != minute) {
    minute_ = minute;
    minute_lab_us_ = 0;
  }
  if (minute_lab_us_ || !lab_us) return;
  const double before = std::floor(static_cast<double>(into) * 1e6 / rate_hz_);
  minute_lab_us_ = std::max<std::int64_t>(lab_us - static_cast<std::int64_t>(before), 0);
}

/// Of each source's first kept minutes, once there are enough; made once.
void States::make_today() noexcept {
  if (last_ - *first_ + 1 < today_sets_) return;
  for (Source& source : sources_) {
    if (source.today_made || source.minutes.size() < today_minutes_) continue;
    source.today_made = true;
    source.today = limit(std::span(source.minutes).first(static_cast<std::size_t>(today_minutes_)));
  }
}

/// Keeps every minute value whose last set is before `set`. The windows hold no set past the first of those ends.
void States::keep_minutes_before(std::uint64_t set) noexcept {
  for (;;) {
    const std::uint64_t end = *first_ + (closed_minutes_ + 1) * hold_ - 1;
    if (end >= set) return;
    bool any = false;
    for (Source& source : sources_) {
      if (end >= hold_) source.window.forget_through(end - hold_);
      any = any || !source.window.empty();
      if (!source.window.half(end - hold_ + 1, end) || source.minutes.size() >= most_minutes_) continue;
      if (source.minutes.empty()) {  // a kept minute has sets, so it is the last set's
        source.start_minute = closed_minutes_;
        source.start_lab_us = minute_lab_us_;
      }
      source.minutes.push_back(source.window.median());
    }
    // After a long gap every window is empty, and so is each minute up to `set`: pass them at once.
    closed_minutes_ += any ? 1 : std::max<std::uint64_t>((set - *first_) / hold_ - closed_minutes_, 1);
  }
}

/// Whether the camera, as the rig is set, took no picture in this set.
bool States::not_due(const message::RecordView& record, std::size_t slot) const noexcept {
  return record.keypoints[slot].size() == set_.keypoints[slot] &&
         record.status[slot] == static_cast<std::uint8_t>(message::Status::not_due);
}

/// Why a camera's keypoints cannot be read; 0 when they can.
std::uint8_t States::why(const message::RecordView& record, std::size_t slot, std::span<const std::size_t> keypoints,
                         const std::array<std::size_t, 2>& reference, double floor) const noexcept {
  const auto all = record.keypoints[slot];
  if (all.size() != set_.keypoints[slot]) return kModel;
  if (const std::uint8_t why = why_of_status(record.status[slot])) return why;
  const auto measured = [&](std::size_t i) {
    const Keypoint& k = all[i];
    return std::isfinite(k.x) && std::isfinite(k.y) && std::isfinite(k.likelihood) && k.likelihood >= floor;
  };
  const bool ok = std::all_of(keypoints.begin(), keypoints.end(), measured) &&
                  std::all_of(reference.begin(), reference.end(), measured);
  return ok ? 0 : kLikelihood;
}

States::Value States::movement(Source& source, const message::RecordView& record) noexcept {
  const Movement& m = set_.movement[*source.movement];
  if (not_due(record, m.slot)) return {0, kNotDue};
  if (const std::uint8_t w = why(record, m.slot, m.keypoints, m.reference, m.floor)) return {0, w};
  const auto all = record.keypoints[m.slot];
  const double reference = distance(all[m.reference[0]], all[m.reference[1]]);
  if (!(reference > 0)) return {0, kLikelihood};
  Places& places = source.places;
  const std::size_t n = m.keypoints.size(), slots = places.sets + 1;
  std::size_t then = slots;  // the oldest measured set of the window
  for (std::size_t i = 0; i < slots; ++i)
    if (places.used[i] && record.set - places.set[i] <= places.sets &&
        (then == slots || places.set[i] < places.set[then]))
      then = i;
  Value result{0, page::kWhyNoData};
  if (then != slots) {
    const double seconds = static_cast<double>(record.set - places.set[then]) / rate_hz_;
    const double* old = places.xy.data() + then * n * 2;
    scratch_.resize(n);
    for (std::size_t i = 0; i < n; ++i) {
      const Keypoint& k = all[m.keypoints[i]];
      scratch_[i] = distance(k.x, k.y, old[2 * i], old[2 * i + 1]) / seconds;
    }
    std::sort(scratch_.begin(), scratch_.end());
    result = {middle(scratch_) / reference, 0};
  }
  const std::size_t slot = static_cast<std::size_t>(record.set % slots);
  places.set[slot] = record.set;
  places.used[slot] = 1;
  double* now = places.xy.data() + slot * n * 2;
  for (std::size_t i = 0; i < n; ++i) {
    now[2 * i] = all[m.keypoints[i]].x;
    now[2 * i + 1] = all[m.keypoints[i]].y;
  }
  return result;
}

States::Value States::shaking(const message::RecordView& record) const noexcept {
  if (record.sound.size() != set_.features) return {0, kSoundInput};
  const double level = record.sound[*set_.shaking];
  const double value = std::exp(level * kDbToLog);
  if (!std::isfinite(level) || !std::isfinite(value)) return {0, kSoundInput};
  return {value, 0};
}

void States::judge_drowsy(const message::RecordView& record, std::int64_t lab_us) noexcept {
  bool due = false;
  for (std::size_t i = 0; i < eyes_.size(); ++i) {
    const Lids& eye = set_.lids[i];
    if (not_due(record, eye.slot)) continue;
    due = true;
    const std::array<std::size_t, 2> lids{eye.upper, eye.lower};
    const auto all = record.keypoints[eye.slot];
    std::uint8_t w = why(record, eye.slot, lids, eye.reference, eye.floor);
    const double reference = w ? 0 : distance(all[eye.reference[0]], all[eye.reference[1]]);
    if (!w && !(reference > 0)) w = kLikelihood;
    eyes_[i] = {w, !w && distance(all[eye.upper], all[eye.lower]) / reference < set_.ratio};
  }
  if (!due) {  // nothing is judged; a run's share is of the sets that were due
    if (run_) ++run_->not_due;
    return;
  }
  StateNow& now = now_[0];
  now.sources.clear();
  now.out.clear();
  std::uint8_t lowest = 0;
  bool any = false, closed = true;
  for (std::size_t i = 0; i < eyes_.size(); ++i) {
    const Lids& eye = set_.lids[i];
    if (const std::uint8_t w = eyes_[i].why) {
      lowest = lowest ? std::min(lowest, w) : w;
      const auto it = std::find_if(now.out.begin(), now.out.end(), [&](const auto& o) { return o.source == eye.camera; });
      if (it == now.out.end())
        now.out.push_back({eye.camera, w});
      else
        it->why = std::min(it->why, w);
      continue;
    }
    any = true;
    closed = closed && eyes_[i].closed;
    if (std::none_of(now.sources.begin(), now.sources.end(), [&](const auto& s) { return s.source == eye.camera; }))
      now.sources.push_back({eye.camera, std::nullopt, std::nullopt});
  }
  // A camera with one eye measured judges: it is not out.
  std::erase_if(now.out, [&](const page::PageOut& o) {
    return std::any_of(now.sources.begin(), now.sources.end(), [&](const auto& s) { return s.source == o.source; });
  });
  const std::uint64_t set = record.set;
  if (last_eye_ && set - *last_eye_ > drowsy_hold_) {
    drowsy_ = false;
    run_.reset();
  }
  if (!any) return say(now, State::not_measured, lowest, 0);
  last_eye_ = set;
  const bool turning = closed != drowsy_;
  if (!turning && !drowsy_) run_.reset();  // an open eye: the closed ones start over
  if (turning) {
    if (!run_) run_ = Run{set, 0, 0};
    ++run_->count;
  }
  if (run_ && run_->count * 2 < set - run_->since + 1 - run_->not_due) {
    run_.reset();
    if (turning) run_ = Run{set, 1, 0};
  }
  if (turning && set - run_->since >= drowsy_hold_) {
    drowsy_ = closed;
    run_.reset();
    drowsy_since_ = lab_us;
  }
  if (!drowsy_) return say(now, State::off, 0, 0);
  now.state = static_cast<std::uint8_t>(State::on);  // its sources stand
  now.why = 0;
  now.since_lab_us = drowsy_since_;
}

void States::judge_restless(std::int64_t lab_us) noexcept {
  StateNow& now = now_[1];
  now.sources.clear();
  now.out.clear();
  now.usual_past = now.usual_today = false;
  now.today_from_us.reset();
  const Source* latest = nullptr;  // of those judged by a today, the one that began last
  const std::uint64_t elapsed = std::min(last_ - *first_ + 1, hold_), from = last_ - elapsed + 1;
  bool any_in = false, any_usual = false;
  std::uint8_t lowest = 0;  // of the sources lost
  for (const Source& source : sources_) {
    if (!source.window.half(from, last_)) {
      const std::uint8_t w = source.window.lowest_why(from, last_);
      lowest = lowest ? std::min(lowest, w) : w;
      now.out.push_back({source.name, w});
      continue;
    }
    any_in = true;
    const bool usual_known = source.sessions || source.today;
    any_usual = any_usual || usual_known;
    if (elapsed < hold_ || !usual_known) {
      now.out.push_back({source.name, usual_known ? page::kWhyNoData : page::kWhyLearning});
      continue;
    }
    now.usual_past = now.usual_past || source.sessions;
    now.usual_today = now.usual_today || source.today;
    if (source.today && (!latest || source.start_minute > latest->start_minute)) latest = &source;
    const double value = source.window.median();
    const auto against = [&](const std::optional<Limit>& usual, page::Against which) {
      if (!usual || !(value > usual->limit)) return;
      const double factor = value / usual->median;
      now.sources.push_back({source.name, which, factor < kMaxFactor ? std::optional(factor) : std::nullopt});
    };
    against(source.sessions, page::Against::sessions);
    against(source.today, page::Against::today);
  }
  if (latest && latest->start_lab_us) now.today_from_us = latest->start_lab_us;
  const bool on = !now.sources.empty(), judged = now.usual_past || now.usual_today;
  if (on && !restless_) restless_since_ = lab_us;
  restless_ = on;
  now.state = static_cast<std::uint8_t>(!judged ? State::not_measured : on ? State::on : State::off);
  now.why = judged ? 0 : !any_in ? lowest : any_usual ? page::kWhyNoData : page::kWhyLearning;
  now.since_lab_us = on ? restless_since_ : 0;
}

void States::judge_looking_away(const message::RecordView& record, std::int64_t lab_us) noexcept {
  const LookingAway& from = *set_.looking_away;
  StateNow& now = now_[2];
  bool whole = true;
  for (std::size_t slot = 0; slot < message::kSlots; ++slot)
    whole = whole && record.keypoints[slot].size() == set_.keypoints[slot];
  if (whole && no_face_due(set_.faces, record.status)) {
    if (away_run_) ++away_run_->not_due;
    return;
  }
  now.sources.clear();
  now.out.clear();
  std::uint8_t lowest = 0;
  bool away = false, facing = false;
  const auto read = [&](std::size_t signal, State says_away) {
    const bool there = record.signals.size() == set_.signals.size();
    const std::uint8_t state = there ? record.signals[signal].state : static_cast<std::uint8_t>(State::not_measured);
    if (state == static_cast<std::uint8_t>(State::not_measured)) {
      const std::uint8_t w = there && record.signals[signal].why ? record.signals[signal].why : page::kWhyNoData;
      lowest = lowest ? std::min(lowest, w) : w;
      now.out.push_back({set_.signals[signal], w});
      return;
    }
    if (state == static_cast<std::uint8_t>(says_away)) {
      away = true;
      now.sources.push_back({set_.signals[signal], std::nullopt, std::nullopt});
    } else if (signal == from.facing) {
      facing = true;
    }
  };
  read(from.facing, State::off);
  for (std::size_t signal : from.turned) read(signal, State::on);
  const std::uint64_t set = record.set;
  if (last_known_ && set - *last_known_ > away_hold_) {
    away_ = false;
    away_run_.reset();
  }
  if (!away && !facing) return say(now, State::not_measured, lowest, 0);
  last_known_ = set;
  if (!away) {  // facing the screen ends it at once
    away_ = false;
    away_run_.reset();
    return say(now, State::off, 0, 0);
  }
  if (!away_) {
    if (!away_run_) away_run_ = Run{set, 0, 0};
    ++away_run_->count;
    if (away_run_->count * 2 < set - away_run_->since + 1 - away_run_->not_due) away_run_ = Run{set, 1, 0};
    if (set - away_run_->since >= away_hold_) {
      away_ = true;
      away_run_.reset();
      away_since_ = lab_us;
    }
  }
  if (!away_) return say(now, State::off, 0, 0);
  now.state = static_cast<std::uint8_t>(State::on);  // its sources stand
  now.why = 0;
  now.since_lab_us = away_since_;
}

}  // namespace xspectator
