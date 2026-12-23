// A frame to the network's input, and the network's outputs to keypoints: DeepLabCut 3's own steps, as read from its
// source (docs/contracts/model-folder.md, "Preprocessing" and "Keypoints", which cite the files and lines).
// wl_xspectator/poseref.py does the same in numpy and is the judge; tests/golden/pose-v1/ holds the two together.
//
// Built with -ffp-contract=off (CMakeLists.txt), so that no multiply and add are fused here and not in numpy.

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>

#include "xspectator/pose.hpp"

namespace xspectator {

namespace {

constexpr float kNan = std::numeric_limits<float>::quiet_NaN();

void fill_nan(std::span<float> out) noexcept { std::fill(out.begin(), out.end(), kNan); }

void fill_not_measured(std::span<Keypoint> out) noexcept {
  std::fill(out.begin(), out.end(), Keypoint{kNan, kNan, 0.0f});
}

// cv2's INTER_LINEAR geometry along one axis: the source position of destination pixel `d` with half-pixel centers,
// clamped to the edge pixel.
struct Tap {
  int i0 = 0, i1 = 0;
  double f = 0;  // weight of i1
};

Tap tap(int d, int src, int dst) noexcept {
  const double at = (d + 0.5) * (static_cast<double>(src) / dst) - 0.5;
  double base = std::floor(at);
  double f = at - base;
  if (base < 0) {
    base = 0;
    f = 0;
  }
  if (base >= src - 1) {
    base = src - 1;
    f = 0;
  }
  const int i0 = static_cast<int>(base);
  return {i0, std::min(i0 + 1, src - 1), f};
}

}  // namespace

Resized resized(Scale frame, const ModelFacts& facts) noexcept {
  if (frame.width == 0 || frame.height == 0 || facts.input_width <= 0 || facts.input_height <= 0) return {};
  const double w = frame.width, h = frame.height;
  const double s = std::min(facts.input_height / h, facts.input_width / w);
  // albumentations' `scale`: int(height * scale), int(width * scale), truncated as Python's int() does.
  const int rw = static_cast<int>(w * s), rh = static_cast<int>(h * s);
  if (rw <= 0 || rh <= 0) return {};
  return {rw, rh, w / rw, h / rh};
}

void preprocess(const FrameRef& frame, const ModelFacts& facts, std::span<float> out) noexcept {
  const std::size_t w = frame.width, h = frame.height;
  if (out.size() != facts.input_floats() || w == 0 || h == 0 || frame.pixels.size() != w * h ||
      facts.mean.size() != static_cast<std::size_t>(facts.channels) ||
      facts.std.size() != static_cast<std::size_t>(facts.channels)) {
    fill_nan(out);
    return;
  }
  const Resized r = resized({frame.width, frame.height}, facts);
  if (r.width == 0) {
    fill_nan(out);
    return;
  }
  const int iw = facts.input_width, ih = facts.input_height;
  const std::size_t plane = static_cast<std::size_t>(iw) * ih;
  const std::uint8_t* p = frame.pixels.data();
  for (int v = 0; v < ih; ++v) {
    const Tap ty = v < r.height ? tap(v, static_cast<int>(h), r.height) : Tap{};
    for (int u = 0; u < iw; ++u) {
      // Padding (right and below the resized image) is 0, before Normalize, as albumentations' PadIfNeeded leaves it.
      double value = 0;
      if (u < r.width && v < r.height) {
        const Tap tx = tap(u, static_cast<int>(w), r.width);
        const double top = (1 - tx.f) * p[ty.i0 * w + tx.i0] + tx.f * p[ty.i0 * w + tx.i1];
        const double bottom = (1 - tx.f) * p[ty.i1 * w + tx.i0] + tx.f * p[ty.i1 * w + tx.i1];
        value = (1 - ty.f) * top + ty.f * bottom;
      }
      const float pixel = static_cast<float>(value);
      for (int c = 0; c < facts.channels; ++c) {
        // albumentations' normalize, in float32: (pixel - mean * 255) * (1 / (std * 255)).
        const float mean = facts.mean[static_cast<std::size_t>(c)] * 255.0f;
        const float scale = 1.0f / (facts.std[static_cast<std::size_t>(c)] * 255.0f);
        out[static_cast<std::size_t>(c) * plane + static_cast<std::size_t>(v) * iw + u] = (pixel - mean) * scale;
      }
    }
  }
}

void to_keypoints(std::span<const float> heatmaps, std::span<const float> locrefs, const ModelFacts& facts, int slot,
                  Scale scale, std::span<Keypoint> out) noexcept {
  if (slot < 0 || slot >= static_cast<int>(kSlots)) {
    fill_not_measured(out);
    return;
  }
  const auto& keypoints = facts.slots[static_cast<std::size_t>(slot)];
  const Resized r = resized(scale, facts);
  if (heatmaps.size() != facts.heatmap_floats() || locrefs.size() != facts.locref_floats() ||
      out.size() != keypoints.names.size() || keypoints.channels.size() != keypoints.names.size() || r.width == 0) {
    fill_not_measured(out);
    return;
  }
  const std::size_t cells = static_cast<std::size_t>(facts.heatmap_width) * facts.heatmap_height;
  for (std::size_t i = 0; i < out.size(); ++i) {
    const auto channel = static_cast<std::size_t>(keypoints.channels[i]);
    const float* heat = heatmaps.data() + channel * cells;
    // HeatmapPredictor: the sigmoid if the model asks for it, then the first largest cell in row-major order
    // (torch.argmax over y * width + x).
    std::size_t best = 0;
    float best_value = -std::numeric_limits<float>::infinity();
    bool nan = false;
    for (std::size_t c = 0; c < cells; ++c) {
      float value = heat[c];
      if (std::isnan(value)) {
        nan = true;
        break;
      }
      if (facts.apply_sigmoid) value = 1.0f / (1.0f + std::exp(-value));
      if (c == 0 || value > best_value) {
        best_value = value;
        best = c;
      }
    }
    if (nan) {
      out[i] = {kNan, kNan, 0.0f};
      continue;
    }
    float score = best_value;
    if (facts.clip_scores) score = std::clamp(score, 0.0f, 1.0f);
    const std::size_t cy = best / static_cast<std::size_t>(facts.heatmap_width);
    const std::size_t cx = best % static_cast<std::size_t>(facts.heatmap_width);
    // Location refinement: channel 2j is joint j's x offset, 2j+1 its y offset, each times locref_std.
    const double dx = static_cast<double>(locrefs[(2 * channel) * cells + best]) * facts.locref_scale;
    const double dy = static_cast<double>(locrefs[(2 * channel + 1) * cells + best]) * facts.locref_scale;
    const double x_model = static_cast<double>(cx) * facts.stride + 0.5 * facts.stride + dx;
    const double y_model = static_cast<double>(cy) * facts.stride + 0.5 * facts.stride + dy;
    // RescaleAndOffset: p_original = p_model * scale + offset; the offset is 0, the padding being right and below.
    const double x = x_model * r.scale_x, y = y_model * r.scale_y;
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(score)) {
      out[i] = {kNan, kNan, 0.0f};
      continue;
    }
    out[i] = {static_cast<float>(x), static_cast<float>(y), score};
  }
}

}  // namespace xspectator
