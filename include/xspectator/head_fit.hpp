#pragma once

// Where the head is and where it points, from the points the face cameras saw in one set (docs/contracts/head-fit.md):
// the animal's head shape laid on them by least squares. wl_xspectator/headref.py is the reference and the judge.
//
// `HeadFit::fit` runs once a set on the fast path: it allocates nothing, takes no lock, opens no file, and has a fixed most
// number of rounds. A head that cannot be told is "not measured" with its reason: never a rough one, never the last one.

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "xspectator/calibration.hpp"
#include "xspectator/head_shape.hpp"
#include "xspectator/message.hpp"

namespace xspectator {

/// The signal file's `[head]` (docs/contracts/signals.md). Nothing defaults.
struct HeadSettings {
  double likelihood_floor = 0;   ///< from this likelihood a keypoint counts as seen
  double point_px = 0;           ///< how well the pose model places a point, one standard deviation, px, its bias included
  std::size_t points_least = 0;  ///< fewer different points of the shape than this give no head
  double far_off = 0;            ///< a point this many of its errors from the fit is left out
  int rounds_most = 0;           ///< the most rounds of the fit from each start
  bool operator==(const HeadSettings&) const = default;
};

inline constexpr int kMostRounds = 1000;  ///< the most `rounds_most` may be
/// While the fit still looks for the far-off points, a point pulls no harder from this many of its errors on.
/// `far_off` must be above it.
inline constexpr double kPullsLess = 2.0;
/// Leaving out more than one seen point in three is no longer leaving out a few: what is left may be the wrong ones.
inline constexpr std::size_t kLeftOutOneIn = 3;
/// Heads that explain the points about alike are one head when each number is within this many of the errors sent.
inline constexpr double kReach = 2.0;
/// The cosine from which a side of the head is turned away from a camera: 102 degrees. The sides are taken as those of a ball
/// around a place behind the eyes, half as far as the shape's farthest point is from them; a nose is seen from a little
/// behind.
inline constexpr double kTurnedAway = -0.2;
/// Settled: one more round would move the head by less than this share of its own errors.
inline constexpr double kSettledErrors = 1e-4;
/// Up to this nod, degrees, up or down, the three angles are given. At 90 turn and tilt are one and the same movement; at 75
/// an error in the head's direction is already 4 times (1 / cos 75) as large in the turn.
inline constexpr double kMostNodDeg = 75.0;

/// Settings, a shape, a calibration and a table that do not go together. `key` names what is wrong, as `head.point_px`.
class HeadFitError : public std::runtime_error {
 public:
  HeadFitError(const std::string& what, std::string key) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

class HeadFit {
 public:
  /// Throws HeadFitError if a setting is out of its range, if the table does not name this calibration and this shape or
  /// names a camera otherwise than the calibration does, or if the face cameras' keypoints hold fewer than
  /// `points_least` of the shape's points.
  HeadFit(const Calibration& calibration, const Shape& shape, const HeadSettings& settings, const message::Table& table);
  /// The same with some of it missing: every head is then not measured, for no calibration (5), or else no shape or no
  /// `[head]` in the signal file (6). The table must name none where there is none.
  HeadFit(const Calibration* calibration, const Shape* shape, const std::optional<HeadSettings>& settings,
          const message::Table& table);

  /// Set `set`'s head. `keypoints` are every camera's in table order, `status` each slot's (message::Status). All of `out`
  /// is written.
  void fit(std::uint64_t set, std::span<const message::Keypoint> keypoints,
           std::span<const std::uint8_t, message::kSlots> status, message::Head& out) noexcept;

  /// The most rounds any one start took in the last set.
  int rounds() const noexcept { return rounds_; }

 private:
  static constexpr std::size_t kMostSpots = 3 * message::kMaxKeypoints;  // three face cameras
  static constexpr std::size_t kTurns = 7, kNods = 2;                    // the fixed starting directions
  static constexpr std::size_t kStarts = kTurns * kNods + 1 + 3 + kMostSpots + 3;  // the last head, mirrored ones, doubts

  using Vec6 = std::array<double, 6>;
  using Mat6 = std::array<Vec6, 6>;
  struct Pose {  // a point p of the shape is at R p + t
    Mat3 R{};
    Vec3 t{};
  };
  struct Source {  // a keypoint that is a point of the shape
    std::size_t slot, keypoint, point;  // keypoint: among all of the table's
  };
  struct Spot {  // one seen in this set
    std::size_t slot, point;
    Vec2 pixel;
    Vec3 from, along;  // the line it is seen on; `along` 0 where the lens errors cannot be undone
  };
  struct Look {  // the spots against one pose
    std::array<bool, kMostSpots> seen;
    std::array<Vec2, kMostSpots> off;                   // px, what was seen less where the pose puts it
    std::array<double, kMostSpots> sigma;               // px
    std::array<std::array<Vec3, 2>, kMostSpots> by;     // the pixel by the point's place
    std::array<std::array<Vec6, 2>, kMostSpots> by_pose;  // and by a small turn, rad, and shift, mm, of the head
  };
  using Kept = std::array<bool, kMostSpots>;
  struct End {  // where one start led
    Pose pose{};
    Kept kept{};
    std::size_t left_out = 0;
    double cost = 0;       // over all spots, each at most far_off^2
    bool settled = false;
    bool usable = false;  // settled, with enough of the spots
  };

  bool look(const Pose& pose, Look& out) const noexcept;
  double far(const Look& look, std::size_t spot, double sigma) const noexcept;
  double cost(const Look& look, const Look& by, const Kept& kept, double pulls_less) const noexcept;
  void sum(const Look& look, const Kept& kept, double pulls_less, bool near_end, Mat6& normal, Vec6& toward) const noexcept;
  bool settle(Pose& pose, const Kept& kept, double pulls_less, int& rounds) noexcept;
  bool place(Pose& pose) const noexcept;
  std::size_t points(const Kept& kept) const noexcept;
  bool enough(const Kept& kept) const noexcept;
  void follow(Pose pose) noexcept;
  void doubt(Pose pose, const Kept& kept) noexcept;
  void close(End& end, const Pose& pose, int rounds) noexcept;
  bool from_behind(const End& end) const noexcept;
  bool mirrored(const Pose& pose, const Kept& kept, std::size_t slot, Pose& out) const noexcept;
  /// One standard deviation of the six numbers: of one set's fit (`fit`), from the px errors and the shape's points together, and the
  /// part of it that is new in each set (`noise`), from the px errors alone.
  struct Errors {
    Vec3 mm{}, deg{};
  };
  bool errors(const End& end, Errors& fit, Errors& noise, double& misfit) noexcept;
  /// The total: the fit's error in, and out with what the calibration and the shape's zero are off by, the same in every set.
  void add_fixed(const Pose& pose, Vec3& mm, Vec3& deg) const noexcept;

  std::optional<Calibration> calibration_;
  std::vector<HeadPoint> points_;
  HeadSettings settings_;
  std::uint8_t missing_ = 0;  // why there is no head at all
  std::uint8_t flags_ = 0;
  std::size_t keypoints_ = 0;
  std::vector<Source> sources_;
  std::array<bool, message::kSlots> face_{};
  Vec3 place_mm_{}, direction_deg_{};  // the calibration's fixed errors, along and about the rig's axes
  Vec3 zero_deg_{};                    // the shape's, about the head's own: nod, turn, tilt
  double zero_mm_ = 0;                 // and of its origin
  std::array<Vec3, message::kSlots> centers_{};  // each camera's place
  double middle_mm_ = 0;  // how far behind the eyes the head's middle is taken to lie

  // One set's, made with the fit: nothing is allocated later.
  std::array<Spot, kMostSpots> spots_{};
  std::size_t count_ = 0;
  std::array<Look, 2> looks_{};
  std::array<End, kStarts> ends_{};
  std::size_t end_count_ = 0;
  std::optional<Pose> last_;
  int rounds_ = 0;
};

}  // namespace xspectator
