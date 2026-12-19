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

set(XCAMACQ_WARNINGS -Wall -Wextra -Wpedantic -Werror)

add_library(xcamacq src/message.cpp)
target_include_directories(xcamacq PUBLIC include)
target_include_directories(xcamacq SYSTEM PRIVATE ${nlohmann_json_SOURCE_DIR}/include)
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
  add_executable(xcamacq_tests tests/cpp/allocations.cpp tests/cpp/message_test.cpp)
  target_compile_definitions(xcamacq_tests PRIVATE XCAMACQ_TESTS="${PROJECT_SOURCE_DIR}/tests")
  target_link_libraries(xcamacq_tests PRIVATE xcamacq GTest::gtest_main)
  target_compile_options(xcamacq_tests PRIVATE ${XCAMACQ_WARNINGS})
  gtest_discover_tests(xcamacq_tests)
endif()
