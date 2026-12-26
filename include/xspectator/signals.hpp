#pragma once

// Named signals: keypoints, the head and sound features to on, off or not measured, with the reason (design §4.4;
// docs/contracts/signals.md). wl_xspectator/signalsref.py is the reference reading and the judge.
//
// A signal file names each signal's rule and every number it needs; nothing defaults, and no list of signals ships
// (the plan's Call 14): tests/fixtures/signals/example.toml is a fixture. `Signals::step` runs once a set, allocates
// nothing and takes no lock.

#include <array>
#include <bitset>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

#include "xspectator/head_fit.hpp"
#include "xspectator/message.hpp"
#include "xspectator/page_message.hpp"
#include "xspectator/sound.hpp"

namespace xspectator {

enum class RuleKind : std::uint8_t {
  inside, apart, seen, present, moving, sound, any, all, facing, head_still, head_in, head_turning, turned
};
/// The kinds that read the head.
constexpr bool reads_head(RuleKind kind) noexcept { return kind >= RuleKind::facing; }

enum class Way : std::uint8_t { any, toward, away };  // from the screen's center

/// The longest time a head kind may look back over: each set in it is read again in every set.
inline constexpr double kMostWindowMs = 60'000;
/// A difference of two heads is a movement from this many of its own standard deviations on. Noise alone passes 5 less than
/// once in a million differences; a window holds many of them.
inline constexpr double kBeyondNoise = 5.0;

/// One signal's rule, its names resolved against the table.
struct Rule {
  std::string name;
  RuleKind kind = RuleKind::seen;
  int slot = -1;      ///< the camera's slot, for the kinds that read keypoints; -1 otherwise
  bool pair = false;  ///< it names a pair: its inputs are 3D points, which are not calibrated (why 5)
  std::vector<std::size_t> keypoints;     ///< indices into all keypoints, in table order
  std::array<std::size_t, 2> reference{};  ///< `apart` and `moving`: the reference pair's indices
  /// `inside`: x, y in px; `facing`, its `area`: mm from the screen's center, x to the animal's right, y up
  std::vector<std::array<double, 2>> polygon;
  std::size_t feature = 0;  ///< `sound`: its index in the table's features
  int band = 0;             ///< `sound`: the band its feature reads, 0 if none
  std::vector<std::size_t> of;  ///< `any`, `all`: the signals it combines, by index
  double floor = 0, on_after_ms = 0, off_after_ms = 0;
  double ratio = 0, share = 0, window_ms = 0, speed = 0, above = 0;
  // The head's kinds.
  double error_most = 0;  ///< a larger error is not measured (why 11): degrees; `head_in` mm; `head_still` both
  double within_mm = 0, within_deg = 0, for_ms = 0, faster_deg_s = 0, from_deg = 0, last_ms = 0;
  Way way = Way::any;
  page::Side side = page::Side::left;
  std::array<Vec3, 2> box{};  ///< `head_in`: its least and its most corner
};

/// A signal file, its rules in the table's order of signals, and its sound settings.
struct SignalSet {
  std::vector<Rule> rules;
  std::vector<std::size_t> order;  ///< the order `step` evaluates them in: every `any` and `all` after what it reads
  SoundSettings sound;
  std::size_t keypoints = 0;  ///< the table's keypoints, all cameras'
  std::size_t features = 0;   ///< the table's sound features
  message::Table table;       ///< the one it was read against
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

/// What the signals and the states need to know at open beside their files. Nothing defaults.
struct SignalsRig {
  std::array<std::uint32_t, message::kSlots> every;  ///< slot k takes a picture in each `every[k]`-th set, set 0 included
  const Calibration* calibration;  ///< the ones the head is found with; null where there is none
  const Shape* shape;
};

/// Throws std::invalid_argument if one is 0.
void check_every(const std::array<std::uint32_t, message::kSlots>& every);

/// The slots whose cameras the head is found from.
std::vector<std::size_t> face_slots(const message::Table& table);

/// Whether no face camera was due in this set. One that the stereoscope blocks is never due.
bool no_face_due(std::span<const std::size_t> faces, std::span<const std::uint8_t, message::kSlots> status) noexcept;

/// Whether the whole screen lies in the area, each of its corners taken `kScreenOffMm` toward the middle: a calibration
/// knows them no better.
bool covers_screen(const std::vector<std::array<double, 2>>& area, const Calibration& calibration);

class Signals {
 public:
  /// `rate_hz` is the cameras' set rate: it turns each `_ms` into sets. Throws std::invalid_argument if it or an `every`
  /// is not above 0, and SignalsError naming a window that does not reach its camera's picture before, or, when a signal
  /// reads the head, a table that names another calibration or head shape. The calibration and the shape are copied.
  Signals(const SignalSet& signals, double rate_hz, const SignalsRig& rig);

  /// Set `set`'s states, one per signal in table order. `keypoints` are every camera's in table order; `status` each
  /// slot's (message::Status); `head` the set's, from HeadFit; `features` the table's sound features. Spans of the wrong size are inputs not measured.
  /// A signal of which nothing it reads was due keeps its state, its reason and its hold.
  void step(std::uint64_t set, std::span<const message::Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
            const message::Head& head, std::span<const float> features, std::span<message::SignalState> out) noexcept;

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
    std::vector<std::uint8_t> why;  // 0: its places were measured
    std::vector<double> xy;  // per entry, per listed keypoint, x then y
  };

  bool kept(std::size_t r, std::span<const message::Keypoint> keypoints,
            std::span<const std::uint8_t, message::kSlots> status) const noexcept;
  Raw raw(std::size_t r, std::uint64_t set, std::span<const message::Keypoint> keypoints,
          std::span<const std::uint8_t, message::kSlots> status, const message::Head& head, std::span<const float> features,
          std::span<const message::SignalState> out) noexcept;
  /// `why`: the reason this set's places are not measured, or 0.
  Raw moving(std::size_t r, std::uint64_t set, std::span<const message::Keypoint> keypoints, std::uint8_t why) noexcept;

  /// The most keypoints there can be, a bit each: of a fixed size, so that keeping them allocates nothing.
  using Points = std::bitset<message::kSlots * message::kMaxKeypoints>;

  /// The head in a set that was judged: its place and angles with their errors, or why it was not measured.
  struct Seen {
    std::uint64_t set = 0;
    bool used = false;
    bool due = true;  // whether a face camera was: `head_still` keeps the others too, which are no gap
    std::uint8_t why = 0;
    std::array<double, 6> at{}, error{};  // x, y, z, mm; turn, nod, tilt, degrees. A change's error is the noise
    std::array<double, 6> fit{};       // the fit's error: a change's, between heads on other points
    Points on{};         // the points it rests on, a bit for each of `head_points_`
    bool known = false;  // whether `on` holds them: the message names no point that was left out

    /// Whether both rest on the same points: then their fixed errors cancel.
    [[nodiscard]] bool same_points(const Seen& other) const noexcept { return known && other.known && on == other.on; }
  };
  struct Heads {
    std::vector<Seen> ring;  // `head_still` and `head_turning`: by set
    std::uint64_t back = 0;  // how many sets the kind looks back
    std::optional<std::uint64_t> last;  // `turned`: the last head measured well enough, its set and its turn
    double turn = 0;
  };
  /// The points `HeadFit` gave the head from, by its own rule: those of the shape in the face cameras measured, at or above the floor. Not known when
  /// it left one out, or used another number of them.
  void rests_on(std::span<const message::Keypoint> keypoints, std::span<const std::uint8_t, message::kSlots> status,
                const message::Head& head, Seen& now) const noexcept;
  struct HeadPointSeen {
    std::size_t slot = 0, keypoint = 0;
  };
  struct SideCamera {
    std::size_t slot = 0;
    std::vector<std::size_t> points;  // its keypoints that are points of the shape
  };
  Raw of_head(std::size_t r, std::uint64_t set, std::span<const message::Keypoint> keypoints,
              std::span<const std::uint8_t, message::kSlots> status, const message::Head& head) noexcept;
  double error_of(const Rule& rule, const Seen& now) const noexcept;
  bool face_due(std::uint64_t set, std::span<const std::uint8_t, message::kSlots> status) const noexcept;
  Raw still(std::size_t r, const Seen& now, std::span<const std::uint8_t, message::kSlots> status) noexcept;
  Raw turning(std::size_t r, const Seen& now) noexcept;
  Raw face_lost(std::size_t r, std::uint64_t set, std::span<const message::Keypoint> keypoints,
                std::span<const std::uint8_t, message::kSlots> status, std::uint8_t why) const noexcept;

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
  std::vector<std::size_t> faces_;
  std::vector<HeadPointSeen> head_points_;  // the face cameras' keypoints that are points of the shape
  std::array<std::uint32_t, message::kSlots> every_{};
  std::array<SideCamera, 2> sides_;  // left, right
  std::optional<Calibration> calibration_;
  std::optional<Shape> shape_;
  std::optional<double> floor_;  // [head] likelihood_floor
  Vec3 screen_{};                // its center
  std::vector<Heads> heads_;
};

}  // namespace xspectator
