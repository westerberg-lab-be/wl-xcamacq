#pragma once

// An animal's head in 3D (docs/contracts/head-shape.md): the shape file, read at open.
// wl_xspectator/headshape.py is the reference reading, and makes the files.
//
// The shape's frame is the head's own, and the rig's when all three angles are 0: origin between the eyes, x to the
// animal's left, y up, z out of the face toward the screen, mm, right-handed.

#include <cstddef>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "xspectator/calibration.hpp"

namespace xspectator {

inline constexpr std::size_t kLeastHeadPoints = 4;
/// Points this near to one plane fit two poses alike.
inline constexpr double kFlatMm = 2.0;
/// The most bytes of `<name>@<version>`, the signals message's `head.shape`.
inline constexpr std::size_t kMaxLabelBytes = 64;
inline constexpr int kMaxShapeVersion = 999'999;

/// A head shape that cannot be used. `key` names what is wrong with it, as `points[2].mm`.
class HeadShapeError : public std::runtime_error {
 public:
  HeadShapeError(const std::string& what, std::string key) : std::runtime_error(what), key_(std::move(key)) {}
  const std::string& key() const noexcept { return key_; }

 private:
  std::string key_;
};

struct HeadPoint {
  std::string name;
  Vec3 mm{};
  double error_mm = 0;  ///< one standard deviation along any axis
};

class Shape {
 public:
  /// The shape in the file. Throws HeadShapeError naming the file and the key, also when no person has accepted it.
  static Shape load(const std::string& path);

  /// `<name>@<version>`, as the signals message's table names it.
  const std::string& label() const noexcept { return label_; }
  /// Made from video: its zero was marked on skin, not bone, and every record that rests on it says so.
  bool provisional() const noexcept { return provisional_; }
  /// How well its zero is known: one standard deviation of turn, nod and tilt, degrees, from the zero's marks.
  const Vec3& zero_error_deg() const noexcept { return zero_error_deg_; }
  /// Of its origin, midway between the eyes: one standard deviation along any axis, mm, from the eyes' points.
  double zero_error_mm() const noexcept { return zero_error_mm_; }
  const std::vector<HeadPoint>& points() const noexcept { return points_; }

 private:
  Shape() = default;

  std::string label_;
  bool provisional_ = false;
  Vec3 zero_error_deg_{};
  double zero_error_mm_ = 0;
  std::vector<HeadPoint> points_;
};

}  // namespace xspectator
