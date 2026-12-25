#pragma once

// Named signals: keypoints and sound features to on, off or not measured, with the reason (design §4.4;
// docs/contracts/signals.md). wl_xspectator/signalsref.py is the reference reading and the judge.
//
// A signal file names each signal's rule and every number it needs; nothing defaults, and no list of signals ships
// (the plan's Call 14): tests/fixtures/signals/example.toml is a fixture. `Signals::step` runs once a set, allocates
// nothing and takes no lock.

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

#include "xspectator/head_fit.hpp"
#include "xspectator/message.hpp"
#include "xspectator/sound.hpp"

namespace xspectator {

enum class RuleKind : std::uint8_t { inside, apart, seen, present, moving, sound, any, all };

/// One signal's rule, its names resolved against the table.
struct Rule {
  std::string name;
  RuleKind kind = RuleKind::seen;
  int slot = -1;      ///< the camera's slot, for the kinds that read keypoints; -1 otherwise
  bool pair = false;  ///< it names a pair: its inputs are 3D points, which are not calibrated (why 5)
  std::vector<std::size_t> keypoints;     ///< indices into all keypoints, in table order
  std::array<std::size_t, 2> reference{};  ///< `apart` and `moving`: the reference pair's indices
  std::vector<std::array<double, 2>> polygon;  ///< `inside`: x, y in px
  std::size_t feature = 0;  ///< `sound`: its index in the table's features
  int band = 0;             ///< `sound`: the band its feature reads, 0 if none
  std::vector<std::size_t> of;  ///< `any`, `all`: the signals it combines, by index
  double floor = 0, on_after_ms = 0, off_after_ms = 0;
  double ratio = 0, share = 0, window_ms = 0, speed = 0, above = 0;
};

/// A signal file, its rules in the table's order of signals, and its sound settings.
struct SignalSet {
  std::vector<Rule> rules;
  std::vector<std::size_t> order;  ///< the order `step` evaluates them in: every `any` and `all` after what it reads
  SoundSettings sound;
  std::size_t keypoints = 0;  ///< the table's keypoints, all cameras'
  std::size_t features = 0;   ///< the table's sound features
  std::optional<double> pairs_floor;  ///< `[pairs] floor`: from this likelihood a keypoint gives a pair's 3D point
  std::optional<double> pairs_far_off;  ///< `[pairs] far_off`: by how many errors the two lines may miss each other
  std::optional<HeadSettings> head;  ///< `[head]`: how the head is fitted; without it there is no head
};

/// A signal file that cannot be used. `key` names the setting, as `signal.<name>.<key>`, `sound.<key>` or `head.<key>`.
class SignalsError : public std::runtime_error {
 public:
  SignalsError(const std::string& what, std::string key) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

/// Reads a signal file against the table its records go out under. Throws SignalsError naming the signal and the
/// key that is missing, unknown or wrong, or a signal of the table the file does not define.
SignalSet load_signals(const std::string& path, const message::Table& table);

class Signals {
 public:
  /// `rate_hz` is the cameras' set rate: it turns each `_ms` into sets. Throws std::invalid_argument if it is not
  /// above 0.
  Signals(const SignalSet& signals, double rate_hz);

  /// Set `set`'s states, one per signal in table order. `keypoints` are every camera's in table order; `status` each
  /// slot's (message::Status); `features` the table's sound features. Spans of the wrong size are inputs not measured.
  /// A signal of which nothing it reads was due keeps its state, its reason and its hold.
  void step(std::uint64_t set, std::span<const message::Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
            std::span<const float> features, std::span<message::SignalState> out) noexcept;

  /// Forgets every state and hold, and the counts of changes: a new run.
  void reset() noexcept;

  std::size_t size() const noexcept { return rules_.size(); }

 private:
  struct Raw {
    bool on = false;
    std::uint8_t why = 0;
  };
  struct Held {
    bool on = false;
    bool pending = false;
    std::uint64_t since = 0;
    std::uint16_t changes = 0;
    std::uint8_t why = 1;  // of the last set judged; before the first, its camera has given no picture yet
    std::uint64_t on_sets = 0, off_sets = 0;
  };
  struct History {  // `moving`: the listed keypoints' places at earlier sets
    std::size_t sets = 0;   // how many sets back the window reaches
    std::vector<std::uint64_t> set;
    std::vector<std::uint8_t> good;
    std::vector<double> xy;  // per entry, per listed keypoint, x then y
  };

  bool kept(std::size_t r, std::span<const message::Keypoint> keypoints,
            std::span<const std::uint8_t, message::kSlots> status) const noexcept;
  Raw raw(std::size_t r, std::uint64_t set, std::span<const message::Keypoint> keypoints,
          std::span<const std::uint8_t, message::kSlots> status, std::span<const float> features,
          std::span<const message::SignalState> out) noexcept;
  Raw moving(std::size_t r, std::uint64_t set, std::span<const message::Keypoint> keypoints) noexcept;

  std::vector<Rule> rules_;
  std::vector<std::size_t> order_;
  SoundSettings sound_;
  double rate_hz_;
  std::size_t keypoints_ = 0;  // how many the table holds
  std::size_t features_ = 0;
  std::vector<Held> held_;
  std::vector<std::uint8_t> kept_;  // in this set: nothing the signal reads was due
  std::vector<History> history_;
  std::vector<double> scratch_;  // the speeds whose median `moving` takes
};

}  // namespace xspectator
