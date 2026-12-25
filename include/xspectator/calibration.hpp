#pragma once

// One calibration for all cameras (docs/contracts/calibration.md): the file, and 3D points from it.
// wl_xspectator/calibration.py is the reference reading and the judge.
//
// The frame is the rig's (the head tracking design's §4): x to the animal's left, y up, z from the animal to the screen,
// mm, right-handed. A camera's own is x right in its picture, y down, z ahead of it.
//
// `load` runs at open. `project`, `ray`, `triangulate`, `meet_screen` and `PairPoints::step` run on the fast path: they
// allocate nothing, take no lock, open no file and have a fixed most number of rounds. Where one gives false, there is
// no answer, and what it was to write is left as it was.

#include <array>
#include <cstddef>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "xspectator/message.hpp"

namespace xspectator {

using Vec2 = std::array<double, 2>;
using Vec3 = std::array<double, 3>;
using Mat3 = std::array<Vec3, 3>;  ///< rows

inline constexpr std::size_t kMaxSerialBytes = 64;
/// How far R R^T may be off the unit matrix: far above a double's rounding, far below what moves a point (1e-6 of 1 m
/// is 1 um).
inline constexpr double kRotationOff = 1e-6;
/// How far a corner may lie off a flat rectangle: corners are measured to a few mm, and a mix-up is off by far more.
inline constexpr double kScreenOffMm = 5.0;
/// `ray` has undone the lens errors when the pixel is met this closely: far below any pixel error.
inline constexpr double kSettledPx = 1e-6;
/// `triangulate` has settled when a round moves the point by no more than this.
inline constexpr double kSettledMm = 1e-6;
/// The most rounds of either. Each round about doubles the right digits, so one that needs more is not settling.
inline constexpr int kRounds = 20;
/// The sine of 2 degrees, the least angle between two lines that meet. At 2 degrees a place is already 29 times
/// (1 / sin 2) less certain along the lines than across them.
inline constexpr double kLeastSine = 0.03489949670250097;
/// What one error of a pair's keypoint is, px: the unit `pairs.far_off` counts in. The model gives a keypoint no error
/// of its own; the place does not depend on it, since both cameras count alike.
inline constexpr double kPairErrorPx = 1.0;

/// What a calibration needs of a rig's slot, to tell that it is this rig's. The plan's Task 3b fills it from its
/// `load_rig`, which reads the rig file in C++; until then the tests do. Python takes `rig.Rig`.
struct RigCamera {
  std::string role;
  std::string serial;  ///< "" until a camera is chosen
  int width_px = 0;
  int height_px = 0;
};
using RigCameras = std::array<RigCamera, message::kSlots>;  ///< slot k at index k

/// A calibration that cannot be used. `key` names what is wrong with it, as `cameras[2].serial`.
class CalibrationError : public std::runtime_error {
 public:
  CalibrationError(const std::string& what, std::string key) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

struct CalibratedCamera {
  std::string role;
  std::string serial;
  int width_px = 0;
  int height_px = 0;
  double fx = 0, fy = 0, cx = 0, cy = 0;
  double k1 = 0, k2 = 0, p1 = 0, p2 = 0, k3 = 0;
  Mat3 R{};  ///< x_camera = R x_rig + t
  Vec3 t{};
  double rms_px = 0;
};

/// What a calibration file holds, but for its id.
struct CalibrationData {
  std::string made;  ///< YYYY-MM-DD
  std::array<CalibratedCamera, message::kSlots> cameras;  ///< slot k at index k
  std::array<Vec3, 4> screen{};  ///< as the animal sees it: top left, top right, bottom right, bottom left
  /// One standard deviation of what the calibration alone puts a head at the usual place off by, the same in every set:
  /// its place along x, y and z, mm, and its turn about them, degrees.
  Vec3 place_error_mm{}, direction_error_deg{};
};

/// Where one camera saw a point: px, a pixel's center at an integer, and its one standard deviation, px.
struct Seen {
  std::size_t slot = 0;
  double x = 0, y = 0;
  double sigma_px = 0;
};

class Calibration {
 public:
  /// Throws CalibrationError if the values break a rule of the contract.
  explicit Calibration(CalibrationData data);

  /// The calibration in the file, if it is this rig's. Throws CalibrationError naming the file and the key.
  static Calibration load(const std::string& path, const RigCameras& rig);

  const std::string& id() const noexcept { return id_; }
  const CalibrationData& data() const noexcept { return data_; }

  /// The pixel a point is seen at, also outside the picture. False beside or behind the camera, and past where its
  /// lens model turns back on itself.
  bool project(std::size_t slot, const Vec3& point, Vec2& pixel) const noexcept;
  /// The same, and the pixel's derivatives by the point's x, y and z, px per mm: `by[0]` those of its x, `by[1]` of its y.
  bool project(std::size_t slot, const Vec3& point, Vec2& pixel, std::array<Vec3, 2>& by) const noexcept;

  /// The line seen at a pixel: `from` is the camera's center, `to` the point 1 mm along it. False where the lens
  /// errors cannot be undone.
  bool ray(std::size_t slot, const Vec2& pixel, Vec3& from, Vec3& to) const noexcept;

  /// The point that fits every line best, each by its sigma, and one standard deviation of it along x, y and z. False
  /// for fewer than two cameras, a camera named twice, nearly parallel lines, or a point behind a camera.
  bool triangulate(std::span<const Seen> seen, Vec3& point, Vec3& error) const noexcept;
  /// The same, and the misfit: how far the lines miss each other, in their own errors. About 1 when `sigma_px` is right.
  bool triangulate(std::span<const Seen> seen, Vec3& point, Vec3& error, double& misfit) const noexcept;

  /// Where the line from `from` through `to` meets the screen's plane ahead, mm from the screen's center: x to the
  /// animal's right, y up; also outside the screen. False along the screen or away from it.
  bool meet_screen(const Vec3& from, const Vec3& to, Vec2& mm) const noexcept;

 private:
  struct Fit {  // what `triangulate` sums over the lines at one place
    Mat3 normal{};
    Vec3 toward{};
    double squares = 0;
  };
  bool direction(std::size_t slot, const Vec2& pixel, Vec3& unit) const noexcept;
  bool fit_at(std::span<const Seen> seen, const Vec3& point, Fit& fit) const noexcept;

  CalibrationData data_;
  std::string id_;
  std::array<Vec3, message::kSlots> center_{};   // each camera's place
  std::array<double, message::kSlots> fold_{};   // where its lens model turns back, as x^2 + y^2 at depth 1
  Vec3 screen_center_{}, screen_right_{}, screen_up_{}, screen_out_{};  // out: away from the animal
};

/// The id of what a file holds (the contract's "The id").
std::string calibration_id(const CalibrationData& data);

/// The pairs' 3D points of the signals message, from the keypoints of both cameras.
class PairPoints {
 public:
  /// `calibration` may be null: every point is then NaN. With one, throws CalibrationError if the table does not name
  /// its id, if a pair's point is not a keypoint of both its cameras, or if a pair has points and one of the signal
  /// file's `pairs.floor` and `pairs.far_off` (SignalSet::pairs_floor and pairs_far_off) is missing.
  PairPoints(const Calibration* calibration, const message::Table& table, std::optional<double> floor,
             std::optional<double> far_off);

  /// Writes every point of the record, from its keypoints and status. The record is one of the table's layout.
  void step(message::RecordView& record) const noexcept;

 private:
  struct Pair {
    std::array<std::size_t, 2> slots{};
    std::vector<std::array<std::size_t, 2>> at;  // per point, its keypoint in each of the two cameras
  };
  std::optional<Calibration> calibration_;
  std::vector<Pair> pairs_;
  double floor_ = 0, far_off_ = 0;
};

}  // namespace xspectator
