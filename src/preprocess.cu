// `preprocess` on the GPU: one thread per pixel of the network's input. It mirrors src/postprocess.cpp line by line
// (docs/contracts/model-folder.md, "Preprocessing"): cv2's INTER_LINEAR geometry with half-pixel centers clamped at the
// edge, kept in double; padding 0 right and below; Normalize in float32. Built with --fmad=false (CMakeLists.txt), as
// postprocess.cpp is with -ffp-contract=off, so no multiply and add are fused here that are not fused there.

#include <cmath>

#include "preprocess_gpu.hpp"

namespace xspectator::gpu {

namespace {

struct Tap {
  int i0, i1;
  double f;  // weight of i1
};

__device__ Tap tap(int d, int src, int dst) {
  const double at = (d + 0.5) * (static_cast<double>(src) / dst) - 0.5;
  double base = floor(at);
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
  return {i0, min(i0 + 1, src - 1), f};
}

__global__ void preprocess_kernel(const std::uint8_t* p, int w, int h, int rw, int rh, int iw, int ih, int channels,
                                  Normalize n, float* out) {
  const int u = blockIdx.x * blockDim.x + threadIdx.x;
  const int v = blockIdx.y * blockDim.y + threadIdx.y;
  if (u >= iw || v >= ih) return;
  double value = 0;
  if (u < rw && v < rh) {
    const Tap ty = tap(v, h, rh);
    const Tap tx = tap(u, w, rw);
    const double top = (1 - tx.f) * p[static_cast<long long>(ty.i0) * w + tx.i0] +
                       tx.f * p[static_cast<long long>(ty.i0) * w + tx.i1];
    const double bottom = (1 - tx.f) * p[static_cast<long long>(ty.i1) * w + tx.i0] +
                          tx.f * p[static_cast<long long>(ty.i1) * w + tx.i1];
    value = (1 - ty.f) * top + ty.f * bottom;
  }
  const float pixel = static_cast<float>(value);
  const long long plane = static_cast<long long>(iw) * ih;
  for (int c = 0; c < channels; ++c) out[c * plane + static_cast<long long>(v) * iw + u] = (pixel - n.mean[c]) * n.scale[c];
}

}  // namespace

cudaError_t preprocess(const std::uint8_t* frame, int width, int height, int resized_width, int resized_height,
                       int input_width, int input_height, int channels, Normalize normalize, float* out,
                       cudaStream_t stream) noexcept {
  const dim3 block(32, 8);
  const dim3 grid((input_width + block.x - 1) / block.x, (input_height + block.y - 1) / block.y);
  preprocess_kernel<<<grid, block, 0, stream>>>(frame, width, height, resized_width, resized_height, input_width,
                                                input_height, channels, normalize, out);
  return cudaGetLastError();
}

}  // namespace xspectator::gpu
