cmake_minimum_required(VERSION 3.16)
project(caissaminds_replay LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(ENABLE_SANITIZERS "Build with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)

find_package(OpenSSL REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(PCAP REQUIRED libpcap)

add_library(replay_core STATIC
    src/packet_parser.cpp
    src/replay_window.cpp
    src/sha256.cpp
)
target_include_directories(replay_core PUBLIC include)
target_link_libraries(replay_core PUBLIC OpenSSL::Crypto)
target_compile_options(replay_core PUBLIC -Wall -Wextra -Wpedantic)

if(ENABLE_SANITIZERS)
    target_compile_options(replay_core PUBLIC -fsanitize=address,undefined -fno-omit-frame-pointer -g -O1)
    target_link_options(replay_core PUBLIC -fsanitize=address,undefined)
endif()

add_executable(replay_detector src/main.cpp)
target_include_directories(replay_detector PRIVATE ${PCAP_INCLUDE_DIRS})
target_link_libraries(replay_detector PRIVATE replay_core ${PCAP_LIBRARIES})
if(PCAP_LIBRARY_DIRS)
    target_link_directories(replay_detector PRIVATE ${PCAP_LIBRARY_DIRS})
endif()

enable_testing()
add_executable(test_replay tests/test_replay.cpp)
target_link_libraries(test_replay PRIVATE replay_core)
add_test(NAME test_replay COMMAND test_replay)
