// 3D points from one calibration of all cameras (docs/contracts/calibration.md). wl_xspectator/calibration.py is the
// judge: the same steps, limits and refusals.

#include "xspectator/calibration.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

namespace xspectator {

namespace {

using message::kSlots;

double dot(const Vec3& a, const Vec3& b) noexcept { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
Vec3 minus(const Vec3& a, const Vec3& b) noexcept { return {a[0] - b[0], a[1] - b[1], a[2] - b[2]}; }
Vec3 along(const Vec3& a, const Vec3& d, double far) noexcept {
  return {a[0] + d[0] * far, a[1] + d[1] * far, a[2] + d[2] * far};
}
Vec3 cross(const Vec3& a, const Vec3& b) noexcept {
  return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
double length(const Vec3& a) noexcept { return std::sqrt(dot(a, a)); }
bool finite(const Vec3& a) noexcept { return std::isfinite(a[0]) && std::isfinite(a[1]) && std::isfinite(a[2]); }
double determinant(const Mat3& m) noexcept { return dot(m[0], cross(m[1], m[2])); }

/// The inverse of a symmetric matrix, or false where it has none.
bool inverse(const Mat3& m, Mat3& out) noexcept {
  const double d = determinant(m);
  if (!(std::isfinite(d) && d > 0)) return false;  // a sum of squares: never below 0
  const Vec3 a = cross(m[1], m[2]), b = cross(m[2], m[0]), c = cross(m[0], m[1]);
  out = {Vec3{a[0] / d, b[0] / d, c[0] / d}, Vec3{a[1] / d, b[1] / d, c[1] / d}, Vec3{a[2] / d, b[2] / d, c[2] / d}};
  return true;
}

Vec3 times(const Mat3& m, const Vec3& v) noexcept { return {dot(m[0], v), dot(m[1], v), dot(m[2], v)}; }

/// The lens: the place at depth 1 that (x, y) is seen at, and its derivatives. `across` is both mixed ones.
struct Bent {
  double x, y, x_by_x, across, y_by_y;
  double turns() const noexcept { return x_by_x * y_by_y - across * across; }
};
Bent bend(const CalibratedCamera& c, double x, double y) noexcept {
  const double s = x * x + y * y;
  const double radial = 1 + s * (c.k1 + s * (c.k2 + s * c.k3));
  const double slope = c.k1 + s * (2 * c.k2 + s * 3 * c.k3);
  return {x * radial + 2 * c.p1 * x * y + c.p2 * (s + 2 * x * x),
          y * radial + c.p1 * (s + 2 * y * y) + 2 * c.p2 * x * y,
          radial + 2 * x * x * slope + 2 * c.p1 * y + 6 * c.p2 * x,
          2 * x * y * slope + 2 * c.p1 * x + 2 * c.p2 * y,
          radial + 2 * y * y * slope + 6 * c.p1 * y + 2 * c.p2 * x};
}

/// The first s above 0 where g(s) = 1 + 3 k1 s + 5 k2 s^2 + 7 k3 s^3 falls to 0: from there on the lens model turns
/// back and two lines share a pixel. Infinite with none. g is monotone between the roots of its slope.
double fold_of(const CalibratedCamera& c) noexcept {
  const double a = 3 * c.k1, b = 5 * c.k2, d = 7 * c.k3;
  const auto g = [&](double s) { return 1 + s * (a + s * (b + s * d)); };
  std::array<double, 2> bends{std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity()};
  const auto keep = [](double s) { return s > 0 ? s : std::numeric_limits<double>::infinity(); };  // NaN too
  if (d != 0) {
    const double under = b * b - 3 * d * a;
    if (under >= 0) {
      const double q = -(b + std::copysign(std::sqrt(under), b));
      bends = {keep(q / (3 * d)), keep(a / q)};
    }
  } else if (b != 0) {
    bends[0] = keep(-a / (2 * b));
  }
  std::sort(bends.begin(), bends.end());
  double low = 0;
  for (double high : {bends[0], bends[1], std::numeric_limits<double>::infinity()}) {
    if (std::isinf(high)) {  // the last stretch: as far as it takes to fall below 0, if it does
      high = std::max(1.0, 2 * low);
      for (int i = 0; i < 200 && g(high) > 0; ++i) high *= 2;
      if (!(g(high) <= 0)) return std::numeric_limits<double>::infinity();
    }
    if (g(high) <= 0) {
      for (int i = 0; i < 200; ++i) {
        const double middle = low + (high - low) / 2;
        (g(middle) > 0 ? low : high) = middle;
      }
      return low;
    }
    low = high;
  }
  return std::numeric_limits<double>::infinity();
}

}  // namespace

Calibration::Calibration(CalibrationData data) : data_(std::move(data)) {
  id_ = calibration_id(data_);  // checks every camera's values first
  for (std::size_t k = 0; k < kSlots; ++k) {
    const CalibratedCamera& c = data_.cameras[k];
    for (std::size_t i = 0; i < 3; ++i)
      center_[k][i] = -(c.R[0][i] * c.t[0] + c.R[1][i] * c.t[1] + c.R[2][i] * c.t[2]);
    fold_[k] = fold_of(c);
  }

  const auto fail = [](const std::string& why) { throw CalibrationError("screen: " + why, "screen"); };
  const auto& corner = data_.screen;
  for (const Vec3& p : corner)
    if (!finite(p)) fail("is not 4 corners of 3 numbers");
  Vec3 right{}, up{};
  for (std::size_t i = 0; i < 3; ++i) {
    screen_center_[i] = (corner[0][i] + corner[1][i] + corner[2][i] + corner[3][i]) / 4;
    right[i] = (corner[1][i] - corner[0][i] + corner[2][i] - corner[3][i]) / 2;
    up[i] = (corner[0][i] - corner[3][i] + corner[1][i] - corner[2][i]) / 2;
  }
  const double width = length(right);
  if (!(width > kScreenOffMm)) fail("has no width");
  for (double& v : right) v /= width;
  up = along(up, right, -dot(up, right));
  const double height = length(up);
  if (!(height > kScreenOffMm)) fail("has no height");
  for (double& v : up) v /= height;
  constexpr std::array<Vec2, 4> kSides{Vec2{-1, 1}, Vec2{1, 1}, Vec2{1, -1}, Vec2{-1, -1}};
  for (std::size_t i = 0; i < 4; ++i) {
    const Vec3 square = along(along(screen_center_, right, kSides[i][0] * width / 2), up, kSides[i][1] * height / 2);
    if (!(length(minus(corner[i], square)) <= kScreenOffMm)) fail("is not a flat rectangle within 5 mm");
  }
  screen_right_ = right;
  screen_up_ = up;
  screen_out_ = cross(up, right);
  // The animal looks along +z, its left is +x, up is +y. A mirrored or turned list of corners fails one of these.
  if (!(right[0] < 0 && up[1] > 0 && dot(screen_out_, screen_center_) > 0))
    fail("does not start at the top left and go right, as the animal sees it");
  const auto check_errors = [](const Vec3& errors, const std::string& key) {
    if (!std::all_of(errors.begin(), errors.end(), [](double v) { return std::isfinite(v) && v > 0; }))
      throw CalibrationError(key + ": is not 3 numbers above 0", key);
  };
  check_errors(data_.place_error_mm, "place_error_mm");
  check_errors(data_.direction_error_deg, "direction_error_deg");
}

/// The pixel a point is seen at, and the pixel's derivatives by the point's x, y and z.
bool Calibration::project(std::size_t slot, const Vec3& point, Vec2& pixel, std::array<Vec3, 2>& by) const noexcept {
  if (slot >= kSlots) return false;
  const CalibratedCamera& c = data_.cameras[slot];
  const double z = dot(c.R[2], point) + c.t[2];
  if (!(z > 0)) return false;
  const double u = (dot(c.R[0], point) + c.t[0]) / z, v = (dot(c.R[1], point) + c.t[1]) / z;
  if (!(u * u + v * v < fold_[slot])) return false;
  const Bent b = bend(c, u, v);
  if (!(b.turns() > 0)) return false;
  const Vec2 at{c.fx * b.x + c.cx, c.fy * b.y + c.cy};
  if (!(std::isfinite(at[0]) && std::isfinite(at[1]))) return false;
  for (std::size_t i = 0; i < 3; ++i) {
    const double du = (c.R[0][i] - u * c.R[2][i]) / z, dv = (c.R[1][i] - v * c.R[2][i]) / z;
    by[0][i] = c.fx * (b.x_by_x * du + b.across * dv);
    by[1][i] = c.fy * (b.across * du + b.y_by_y * dv);
  }
  pixel = at;
  return true;
}

bool Calibration::project(std::size_t slot, const Vec3& point, Vec2& pixel) const noexcept {
  std::array<Vec3, 2> by{};
  return project(slot, point, pixel, by);
}

/// The unit direction, in the rig's frame, of what is seen at a pixel: the lens errors undone by Newton's rounds.
bool Calibration::direction(std::size_t slot, const Vec2& pixel, Vec3& unit) const noexcept {
  if (slot >= kSlots || !std::isfinite(pixel[0]) || !std::isfinite(pixel[1])) return false;
  const CalibratedCamera& c = data_.cameras[slot];
  const double want_x = (pixel[0] - c.cx) / c.fx, want_y = (pixel[1] - c.cy) / c.fy;
  double x = want_x, y = want_y;
  for (int round = 0; round < kRounds; ++round) {
    const Bent b = bend(c, x, y);
    const double off_x = b.x - want_x, off_y = b.y - want_y;
    if (!(std::isfinite(off_x) && std::isfinite(off_y))) return false;
    const double turns = b.turns();
    if (std::hypot(off_x * c.fx, off_y * c.fy) <= kSettledPx) {
      if (!(x * x + y * y < fold_[slot] && turns > 0)) return false;
      Vec3 d{};
      for (std::size_t i = 0; i < 3; ++i) d[i] = c.R[0][i] * x + c.R[1][i] * y + c.R[2][i];
      const double n = length(d);
      unit = {d[0] / n, d[1] / n, d[2] / n};
      return finite(unit);
    }
    if (turns == 0) return false;
    x -= (b.y_by_y * off_x - b.across * off_y) / turns;
    y -= (b.x_by_x * off_y - b.across * off_x) / turns;
  }
  return false;
}

bool Calibration::ray(std::size_t slot, const Vec2& pixel, Vec3& from, Vec3& to) const noexcept {
  Vec3 unit{};
  if (slot >= kSlots || !direction(slot, pixel, unit)) return false;
  from = center_[slot];
  to = along(from, unit, 1.0);
  return true;
}

bool Calibration::fit_at(std::span<const Seen> seen, const Vec3& point, Fit& fit) const noexcept {
  fit = {};
  for (const Seen& s : seen) {
    Vec2 at{};
    std::array<Vec3, 2> by{};
    if (!project(s.slot, point, at, by)) return false;
    const Vec2 off{(s.x - at[0]) / s.sigma_px, (s.y - at[1]) / s.sigma_px};
    for (std::size_t row = 0; row < 2; ++row) {
      for (double& v : by[row]) v /= s.sigma_px;
      for (std::size_t i = 0; i < 3; ++i) {
        fit.toward[i] += by[row][i] * off[row];
        for (std::size_t j = 0; j < 3; ++j) fit.normal[i][j] += by[row][i] * by[row][j];
      }
      fit.squares += off[row] * off[row];
    }
  }
  return true;
}

bool Calibration::triangulate(std::span<const Seen> seen, Vec3& point, Vec3& error) const noexcept {
  double misfit = 0;
  return triangulate(seen, point, error, misfit);
}

bool Calibration::triangulate(std::span<const Seen> seen, Vec3& point, Vec3& error, double& misfit) const noexcept {
  if (seen.size() < 2 || seen.size() > kSlots) return false;
  std::array<Vec3, kSlots> unit{};
  std::array<bool, kSlots> named{};
  std::size_t lines = 0;
  double sine = 0;
  Mat3 across{};  // to start: the point nearest to the lines, all alike
  Vec3 sum{};
  for (const Seen& s : seen) {
    if (s.slot >= kSlots || named[s.slot] || !(std::isfinite(s.sigma_px) && s.sigma_px > 0)) return false;
    named[s.slot] = true;
    Vec3 d{};
    if (lines >= kSlots || !direction(s.slot, {s.x, s.y}, d)) return false;
    for (std::size_t other = 0; other < lines; ++other) sine = std::max(sine, length(cross(unit[other], d)));
    unit[lines++] = d;
    const Vec3& center = center_[s.slot];
    const double far = dot(d, center);
    for (std::size_t i = 0; i < 3; ++i) {
      sum[i] += center[i] - d[i] * far;
      for (std::size_t j = 0; j < 3; ++j) across[i][j] += (i == j ? 1.0 : 0.0) - d[i] * d[j];
    }
  }
  if (!(sine >= kLeastSine)) return false;
  Mat3 inverted{};
  if (!inverse(across, inverted)) return false;
  Vec3 at = times(inverted, sum);

  Fit fit;
  bool settled = false;
  for (int round = 0; round < kRounds && !settled; ++round) {
    if (!fit_at(seen, at, fit) || !inverse(fit.normal, inverted)) return false;
    const Vec3 step = times(inverted, fit.toward);
    at = along(at, step, 1.0);
    settled = length(step) <= kSettledMm;
  }
  if (!settled || !fit_at(seen, at, fit) || !inverse(fit.normal, inverted)) return false;
  const double left_over = std::sqrt(fit.squares / static_cast<double>(2 * seen.size() - 3));
  const double times_misfit = std::max(1.0, left_over);
  const Vec3 deviation{std::sqrt(inverted[0][0]) * times_misfit, std::sqrt(inverted[1][1]) * times_misfit,
                       std::sqrt(inverted[2][2]) * times_misfit};
  if (!finite(at) || !finite(deviation)) return false;
  point = at;
  error = deviation;
  misfit = left_over;
  return true;
}

bool Calibration::meet_screen(const Vec3& from, const Vec3& to, Vec2& mm) const noexcept {
  Vec3 d = minus(to, from);
  const double n = length(d);
  if (!(std::isfinite(n) && n > 0)) return false;
  for (double& v : d) v /= n;
  const double toward = dot(d, screen_out_);
  if (std::abs(toward) < 1e-9) return false;  // along the screen
  const double far = dot(minus(screen_center_, from), screen_out_) / toward;
  if (!(far > 0)) return false;
  const Vec3 at = minus(along(from, d, far), screen_center_);
  const Vec2 met{dot(at, screen_right_), dot(at, screen_up_)};
  if (!(std::isfinite(met[0]) && std::isfinite(met[1]))) return false;
  mm = met;
  return true;
}

// ---- The pairs' 3D points ---------------------------------------------------------------------------------------

PairPoints::PairPoints(const Calibration* calibration, const message::Table& table, std::optional<double> floor,
                       std::optional<double> far_off) {
  if (!calibration) return;
  const auto fail = [](const std::string& key, const std::string& why) {
    throw CalibrationError(key + ": " + why, key);
  };
  if (table.head.calibration != calibration->id())
    fail("head.calibration",
         "in the message's table is '" + table.head.calibration + "', not '" + calibration->id() + "'");
  bool any = false;
  for (const message::PairEntry& entry : table.pairs) {
    Pair pair;
    for (std::size_t side = 0; side < 2; ++side) {
      pair.slots[side] = entry.slots[side];
      if (pair.slots[side] >= kSlots) fail("pairs." + entry.name, "names no slot of the table");
    }
    for (const std::string& name : entry.points) {
      std::array<std::size_t, 2> at{};
      for (std::size_t side = 0; side < 2; ++side) {
        const message::CameraEntry& camera = table.cameras[pair.slots[side]];
        const auto found = std::find(camera.keypoints.begin(), camera.keypoints.end(), name);
        if (found == camera.keypoints.end())
          fail("pairs." + entry.name, name + " is not a keypoint of " + camera.role);
        at[side] = static_cast<std::size_t>(found - camera.keypoints.begin());
      }
      pair.at.push_back(at);
      any = true;
    }
    pairs_.push_back(std::move(pair));
  }
  if (any) {
    if (!floor) fail("pairs.floor", "is missing");
    if (!(*floor >= 0 && *floor <= 1)) fail("pairs.floor", "is not a number from 0 to 1");
    if (!far_off) fail("pairs.far_off", "is missing");
    if (!(std::isfinite(*far_off) && *far_off > 0)) fail("pairs.far_off", "is not a number above 0");
    floor_ = *floor;
    far_off_ = *far_off;
  }
  calibration_ = *calibration;
}

void PairPoints::step(message::RecordView& record) const noexcept {
  constexpr float kNothing = std::numeric_limits<float>::quiet_NaN();
  for (std::size_t p = 0; p < record.points.size(); ++p) {
    for (std::size_t i = 0; i < record.points[p].size(); ++i) {
      record.points[p][i] = {kNothing, kNothing, kNothing};
      if (!calibration_ || p >= pairs_.size() || i >= pairs_[p].at.size()) continue;
      std::array<Seen, 2> seen{};
      bool both = true;
      for (std::size_t side = 0; side < 2; ++side) {
        const std::size_t slot = pairs_[p].slots[side], k = pairs_[p].at[i][side];
        if (slot >= kSlots || k >= record.keypoints[slot].size() ||
            record.status[slot] != static_cast<std::uint8_t>(message::Status::measured)) {
          both = false;
          break;
        }
        const message::Keypoint& keypoint = record.keypoints[slot][k];
        if (!(static_cast<double>(keypoint.likelihood) >= floor_)) {
          both = false;
          break;
        }
        seen[side] = {slot, keypoint.x, keypoint.y, kPairErrorPx};
      }
      Vec3 point{}, error{};
      double misfit = 0;
      if (both && calibration_->triangulate(seen, point, error, misfit) && misfit <= far_off_)
        record.points[p][i] = {static_cast<float>(point[0]), static_cast<float>(point[1]),
                               static_cast<float>(point[2])};
    }
  }
}

}  // namespace xspectator
