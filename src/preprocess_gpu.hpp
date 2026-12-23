#pragma once

// `preprocess` on the GPU (src/preprocess.cu), for TensorRtPose. Private to the GPU build.

#include <cstdint>

#include <cuda_runtime_api.h>

namespace xspectator::gpu {

/// Normalize's two numbers per channel, as `preprocess` computes them in float32: `mean * 255` and
/// `1 / (std * 255)`.
struct Normalize {
  float mean[3] = {0, 0, 0};
  float scale[3] = {0, 0, 0};
};

/// One 8-bit frame of `width` x `height` on the GPU to the network's input, `channels` planes of `input_width` x
/// `input_height` floats at `out`: resized to `resized_width` x `resized_height` with cv2's INTER_LINEAR geometry,
/// padded right and below with 0, normalized. The same arithmetic as `preprocess` (src/postprocess.cpp), in the same
/// order and precision, so that the two agree to the bit (built with --fmad=false). Queued on `stream`; returns the
/// launch's error.
cudaError_t preprocess(const std::uint8_t* frame, int width, int height, int resized_width, int resized_height,
                       int input_width, int input_height, int channels, Normalize normalize, float* out,
                       cudaStream_t stream) noexcept;

}  // namespace xspectator::gpu
