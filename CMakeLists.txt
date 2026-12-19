# wl-xcamacq's C++ program. Ubuntu 24.04 ships CMake 3.28, the floor wl-xeyes has.
cmake_minimum_required(VERSION 3.28)
project(wl_xcamacq VERSION 0.0.1 LANGUAGES CXX)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "Build type" FORCE)
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_SCAN_FOR_MODULES OFF)  # none here; from 3.28 on it is on, and clang then needs a tool Ubuntu has apart
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(XCAMACQ_SANITIZE "Build with the address and undefined-behavior sanitizers" OFF)
option(XCAMACQ_SANITIZE_THREADS "Build with the thread sanitizer" OFF)
if(XCAMACQ_SANITIZE)
  add_compile_options(-fsanitize=address,undefined -fno-sanitize-recover=all)
  add_link_options(-fsanitize=address,undefined)
endif()
if(XCAMACQ_SANITIZE_THREADS)
  add_compile_options(-fsanitize=thread)
  add_link_options(-fsanitize=thread)
endif()

# CUDA, TensorRT and NVENC: optional to build, never assumed, OFF in CI and every CPU test. GPU tests carry the ctest
# label `gpu`. Nothing uses a GPU yet, so asking for it refuses rather than building a CPU program that says it has one.
option(XCAMACQ_GPU "CUDA, TensorRT and NVENC" OFF)
if(XCAMACQ_GPU)
  message(FATAL_ERROR "XCAMACQ_GPU: there is no GPU code yet; the plan's Task 5 adds it. Build with it OFF.")
endif()

include(FetchContent)
# Reads and writes the signals message's table (docs/contracts/signals-message.md). Pinned by hash, under the name and
# hash wl-xeyes declares it with, so that xcore's own declaration of it is the same one. Its headers are all we use,
# and its own CMake project is not entered: `include/` holds no CMakeLists.txt.
FetchContent_Declare(
  nlohmann_json
  URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
  URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa
  SOURCE_SUBDIR include)
FetchContent_MakeAvailable(nlohmann_json)
# Reads the signal files and the acquisition card's file (docs/contracts/signals.md). Pinned by hash, under the name and
# hash wl-xeyes declares it with (preflight F15), so that xcore's own declaration of it is the same one. Headers only;
# its own CMake project is not entered.
FetchContent_Declare(
  tomlplusplus
  URL https://github.com/marzer/tomlplusplus/archive/refs/tags/v3.5.1.tar.gz
  URL_HASH SHA256=4821c769370a6489b6a37814f16f3769eee0f2e733a5c129d5d99e2515a95c2b
  SOURCE_SUBDIR include)
FetchContent_MakeAvailable(tomlplusplus)

# ONNX Runtime's own C and C++ release: the CPU stand-in for pose (src/pose_cpu.cpp), for tests, tools and a session
# without a GPU; never the rig's live path. Pinned by the SHA-256 its GitHub release states for each archive, checked
# against the downloads (docs/dependencies.md). Its library is linked as it ships; nothing of it is built here.
set(XCAMACQ_ORT_VERSION 1.32.0)
if(APPLE AND CMAKE_SYSTEM_PROCESSOR MATCHES "^(arm64|aarch64)$")
  set(_ort_archive osx-arm64)
  set(_ort_sha256 8ddca23f532b9d4fbb279ba9b08dab6c0ac94fdc9aec2eb44a1db7049216c043)
elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64)$")
  set(_ort_archive linux-x64)
  set(_ort_sha256 bb169b7e374731730d2ae406fb39de7be4b315f413a9132efe896261c31bb503)
elseif(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64)$")
  set(_ort_archive linux-aarch64)
  set(_ort_sha256 81a46251dd90da4122f4b9ceb4433f836fbc79ee1eddffca7c09033af81a1939)
else()
  message(FATAL_ERROR "ONNX Runtime: no pinned archive for ${CMAKE_SYSTEM_NAME} ${CMAKE_SYSTEM_PROCESSOR}. "
                      "Linux x86_64 and aarch64 and macOS arm64 have one (CMakeLists.txt).")
endif()
FetchContent_Declare(
  onnxruntime
  URL https://github.com/microsoft/onnxruntime/releases/download/v${XCAMACQ_ORT_VERSION}/onnxruntime-${_ort_archive}-${XCAMACQ_ORT_VERSION}.tgz
  URL_HASH SHA256=${_ort_sha256}
  SOURCE_SUBDIR include)  # holds no CMakeLists.txt: the archive is unpacked, not built
FetchContent_MakeAvailable(onnxruntime)
add_library(onnxruntime SHARED IMPORTED)
set_target_properties(onnxruntime PROPERTIES
  IMPORTED_LOCATION ${onnxruntime_SOURCE_DIR}/lib/${CMAKE_SHARED_LIBRARY_PREFIX}onnxruntime${CMAKE_SHARED_LIBRARY_SUFFIX}
  INTERFACE_INCLUDE_DIRECTORIES ${onnxruntime_SOURCE_DIR}/include)

set(XCAMACQ_WARNINGS -Wall -Wextra -Wpedantic -Werror)

add_library(xcamacq src/message.cpp src/model_file.cpp src/postprocess.cpp src/pose_cpu.cpp src/pose_truth.cpp
  src/signals.cpp src/signals_file.cpp src/sound.cpp src/daq_sim.cpp src/daq_file.cpp)
target_include_directories(xcamacq PUBLIC include)
target_include_directories(xcamacq SYSTEM PRIVATE ${nlohmann_json_SOURCE_DIR}/include ${tomlplusplus_SOURCE_DIR}/include)
target_link_libraries(xcamacq PRIVATE onnxruntime)
# preprocess and to_keypoints are held to numpy's answer to 1e-6, and the signals and the sound's sample times to the
# Python judge's exactly: no multiply and add fused here that Python does not.
set_source_files_properties(src/postprocess.cpp src/signals.cpp src/sound.cpp src/daq_sim.cpp src/daq_file.cpp
  PROPERTIES COMPILE_OPTIONS -ffp-contract=off)
target_compile_options(xcamacq PRIVATE ${XCAMACQ_WARNINGS})
# The one place the version is written for C++. tests/test_skeleton.py holds Python's to it.
target_compile_definitions(xcamacq PRIVATE XCAMACQ_VERSION="${PROJECT_VERSION}")

include(CTest)
if(BUILD_TESTING)
  # Pinned by hash. An installed GoogleTest of this version or newer is used instead when there is one.
  FetchContent_Declare(
    googletest
    URL https://github.com/google/googletest/archive/refs/tags/v1.18.0.tar.gz
    URL_HASH SHA256=6e3191c1455468b3fc35a417fb565c1c5071aee1b7e7f85e30cf48a98d37d8b5
    FIND_PACKAGE_ARGS 1.18 NAMES GTest)
  set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
  set(BUILD_GMOCK OFF CACHE BOOL "" FORCE)
  FetchContent_MakeAvailable(googletest)
  include(GoogleTest)

  # tests/cpp/allocations.cpp is the counting `operator new`, linked into every test program.
  add_executable(xcamacq_tests tests/cpp/allocations.cpp tests/cpp/message_test.cpp tests/cpp/pose_test.cpp
    tests/cpp/signals_test.cpp tests/cpp/daq_test.cpp)
  target_compile_definitions(xcamacq_tests PRIVATE XCAMACQ_TESTS="${PROJECT_SOURCE_DIR}/tests")
  target_include_directories(xcamacq_tests SYSTEM PRIVATE ${nlohmann_json_SOURCE_DIR}/include)
  target_link_libraries(xcamacq_tests PRIVATE xcamacq GTest::gtest_main)
  target_compile_options(xcamacq_tests PRIVATE ${XCAMACQ_WARNINGS})
  gtest_discover_tests(xcamacq_tests)

  # The C++ half of the Python tests of signals and sound (tests/signals_replay.py runs it): replays sets and a card's
  # file through Sound and Signals and writes what they said. A test tool; never in a session.
  add_executable(xcamacq_replay tests/cpp/replay.cpp)
  target_link_libraries(xcamacq_replay PRIVATE xcamacq)
  target_compile_options(xcamacq_replay PRIVATE ${XCAMACQ_WARNINGS})
endif()
