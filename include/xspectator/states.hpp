#pragma once

// Drowsy, restless and looking away; restless against the animal's own usual (docs/contracts/states.md).
// wl_xspectator/statesref.py is the reference reading and the judge. It only informs a
// person: no state acts on anything.
//
// `States::step` runs once a set off the path from image to signal. What it keeps is bounded and set aside at the
// start: the last `hold_s` of each source's values, its keypoints' places over `window_ms`, and its minute values, at
// most a day's (`kMaxMinutes`, or as many as `today_min` holds).

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "xspectator/message.hpp"
#include "xspectator/page_message.hpp"
#include "xspectator/signals.hpp"
#include "xspectator/sound.hpp"

namespace xspectator {

inline constexpr std::size_t kMaxMinutes = 1440;  // a source's minute values kept of one session

/// One eye. Keypoints here and below are indices within their camera's.
struct Lids {
  std::string camera;
  std::size_t slot = 0, upper = 0, lower = 0;
  std::array<std::size_t, 2> reference{};
  double floor = 0;
};

struct Movement {
  std::string name;
  std::size_t slot = 0;
  std::vector<std::size_t> keypoints;
  std::array<std::size_t, 2> reference{};
  double window_ms = 0, floor = 0;
  std::string settings;  ///< the hash its minutes are kept under
};

/// `[looking_away]`: the signals it is judged from, by index.
struct LookingAway {
  double hold_s = 0;
  std::size_t facing = 0;                 ///< its area covers the screen: `States` refuses one that does not
  std::array<std::size_t, 2> turned{};    ///< one a side, in the file's order
};

/// A states file, its names resolved against the table.
struct StateSet {
  double ratio = 0, drowsy_hold_s = 0;
  std::vector<Lids> lids;
  double restless_hold_s = 0, k = 0, spread_least = 0, today_min = 0;
  std::size_t sessions = 0;
  std::vector<Movement> movement;
  std::optional<std::size_t> shaking;  ///< its index in the table's sound features, when it is a source
  std::string shaking_settings;
  std::array<std::size_t, message::kSlots> keypoints{};  ///< how many each camera has
  std::size_t features = 0;
  std::optional<LookingAway> looking_away;  ///< none: not set up
  std::vector<std::string> signals;         ///< the table's, by index
  std::vector<std::array<double, 2>> area;  ///< of the `facing` signal
  std::vector<std::size_t> faces;           ///< the face cameras' slots
};

/// A states file that cannot be used. `key` names the setting, as `restless.k` or `drowsy.lids.0.upper`.
class StatesError : public std::runtime_error {
 public:
  StatesError(const std::string& what, std::string key) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

/// A usual file that cannot be read or written, named in `what`, or a session that cannot be put in one.
class UsualError : public std::runtime_error {
  using std::runtime_error::runtime_error;
};

struct UsualSource {
  std::string name, settings;
  std::vector<double> minutes;
};
struct UsualSession {
  std::string day;  // YYYY-MM-DD
  std::vector<UsualSource> sources;
};
struct Usual {
  std::vector<UsualSession> sessions;  // the oldest first
};

/// Reads a states file against the table; `signals` is the signal file read against the same: the feature `shaking` was
/// made with its sound settings, and looking away is judged from its signals.
/// Throws StatesError naming the key that is missing, unknown or wrong.
StateSet load_states(const std::string& path, const message::Table& table, const SignalSet& signals);

/// The last `sessions` sessions of `animal`'s usual.json; none if there is no file. Throws UsualError naming a file it
/// cannot use, another animal's included, and leaves it as it is: judge on with an empty `Usual`.
Usual load_usual(const std::string& path, const StateSet& set, const std::string& animal);

/// Writes beside `path`, then renames. Throws UsualError if it cannot, and rather than replace a file that
/// `load_usual` would refuse.
void save_usual(const std::string& path, const Usual& usual, const std::string& animal);

/// Whether `text` has the form YYYY-MM-DD.
bool is_day(const std::string& text) noexcept;

using StateNow = page::PageState;

class States {
 public:
  /// `rate_hz` is the cameras' set rate. Throws std::invalid_argument if it or an `every` is not above 0, and StatesError
  /// if looking away's `facing` signal does not cover the calibration's screen.
  States(const StateSet& set, Usual usual, double rate_hz, const SignalsRig& rig);

  /// Takes a set: its number, status, keypoints, signals, sound and lab time are read. One not after the last is left out.
  void step(const message::RecordView& record) noexcept;

  /// The states after the last set, in `page::kStates`' order.
  std::span<const StateNow> now() const noexcept { return now_; }

  /// The usual with this session added and the oldest beyond `sessions` dropped; unchanged if the session has no
  /// minute value. Throws UsualError if `day` is not YYYY-MM-DD.
  Usual close(const std::string& day) const;

 private:
  struct Limit {
    double median = 0, limit = 0;
  };
  struct Value {
    double value = 0;
    std::uint8_t why = 0;  // not 0: not measured, and `value` means nothing; kNotDue: its camera was not due
  };
  static constexpr std::uint8_t kNotDue = 15;  // no why: above every one of them
  /// The last `sets` sets of one source.
  class Window {
   public:
    /// `every`: the source's camera is due in the sets whose number it divides.
    Window(std::size_t sets, std::uint32_t every);
    void put(std::uint64_t set, Value value) noexcept;
    void forget_through(std::uint64_t set) noexcept;  // drops every set up to and with this one
    bool empty() const noexcept { return count_ == 0; }
    std::size_t measured() const noexcept { return sorted_.size(); }
    /// Whether half of the sets `first` to `last` are measured, and one at least: those not due do not count, those that
    /// were due and never came do. The window holds no set outside of them.
    bool half(std::uint64_t first, std::uint64_t last) const noexcept {
      return !sorted_.empty() && sorted_.size() * 2 >= count_ - whys_[kNotDue] + never_came(first, last);
    }
    double median() const noexcept;                         // of the measured; there must be one
    std::uint8_t lowest_why(std::uint64_t first, std::uint64_t last) const noexcept;  // of the same sets

   private:
    struct Entry {
      std::uint64_t set = 0;
      Value value;
    };
    std::uint64_t never_came(std::uint64_t first, std::uint64_t last) const noexcept;  // of those due by their number

    std::uint32_t every_;
    std::size_t numbered_ = 0;  // how many of its sets are due by their number
    std::vector<Entry> ring_;
    std::size_t begin_ = 0, count_ = 0;
    std::vector<double> sorted_;
    std::array<std::size_t, kNotDue + 1> whys_{};  // by why: 0 to 11, and kNotDue
  };
  struct Places {  // a movement's keypoints at its measured sets
    std::size_t sets = 0;
    std::vector<std::uint64_t> set;
    std::vector<std::uint8_t> used;
    std::vector<double> xy;
  };
  struct Source {
    std::string name, settings;
    std::optional<std::size_t> movement;  // its index; none for shaking
    Window window;
    Places places;
    std::vector<double> minutes;
    std::uint64_t start_minute = 0;  // the number of its first kept minute
    std::int64_t start_lab_us = 0;   // and when that began; 0 unknown
    bool today_made = false;
    std::optional<Limit> sessions, today;
  };
  struct Run {
    std::uint64_t since = 0, count = 0, not_due = 0;
  };
  struct Eye {  // as the last set its camera was due in had it
    std::uint8_t why = page::kWhyNoData;
    bool closed = false;
  };

  bool not_due(const message::RecordView& record, std::size_t slot) const noexcept;
  std::uint8_t why(const message::RecordView& record, std::size_t slot, std::span<const std::size_t> keypoints,
                   const std::array<std::size_t, 2>& reference, double floor) const noexcept;
  Value movement(Source& source, const message::RecordView& record) noexcept;
  Value shaking(const message::RecordView& record) const noexcept;
  std::optional<Limit> limit(std::span<const double> minutes) noexcept;
  void keep_minutes_before(std::uint64_t set) noexcept;
  void place_minute(std::int64_t lab_us) noexcept;
  void make_today() noexcept;
  void judge_drowsy(const message::RecordView& record, std::int64_t lab_us) noexcept;
  void judge_restless(std::int64_t lab_us) noexcept;
  void judge_looking_away(const message::RecordView& record, std::int64_t lab_us) noexcept;
  std::uint64_t idle_before(std::uint64_t set, std::uint64_t hold, std::span<const std::size_t> slots) const noexcept;

  StateSet set_;
  Usual usual_;
  double rate_hz_;
  std::uint64_t drowsy_hold_, hold_, today_sets_, today_minutes_;
  std::size_t most_minutes_;
  std::vector<Source> sources_;
  std::vector<double> scratch_;
  std::optional<std::uint64_t> first_;
  std::uint64_t last_ = 0;
  std::array<std::uint32_t, message::kSlots> every_;
  std::vector<std::size_t> eye_slots_;
  std::uint64_t closed_minutes_ = 0;
  std::optional<std::uint64_t> minute_;  // the last set's
  std::int64_t minute_lab_us_ = 0;       // when it began; 0 unknown
  bool drowsy_ = false;
  std::optional<Run> run_;
  std::vector<Eye> eyes_;  // one a [[drowsy.lids]]
  std::optional<std::uint64_t> last_eye_;
  std::int64_t drowsy_since_ = 0;
  bool restless_ = false;
  std::int64_t restless_since_ = 0;
  std::uint64_t away_hold_ = 0;
  bool away_ = false;
  std::optional<Run> away_run_;
  std::optional<std::uint64_t> last_known_;  // the last set in which facing or turned was
  std::int64_t away_since_ = 0;
  std::array<StateNow, page::kStates.size()> now_;
};

}  // namespace xspectator
