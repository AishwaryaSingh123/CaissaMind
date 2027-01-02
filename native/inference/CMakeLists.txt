cmake_minimum_required(VERSION 3.16)
project(cm_inference LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(CM_ENABLE_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
option(CM_OPT_INFO_VEC "Print compiler auto-vectorization report for cm_inference_lib" OFF)

add_library(cm_inference_lib STATIC src/cm_inference.cpp)
set_target_properties(cm_inference_lib PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_include_directories(cm_inference_lib PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_options(cm_inference_lib PRIVATE -Wall -Wextra -Wpedantic)

add_library(cm_inference_shared SHARED src/c_api.cpp)
set_target_properties(cm_inference_shared PROPERTIES OUTPUT_NAME cm_inference)
target_link_libraries(cm_inference_shared PRIVATE cm_inference_lib)
target_include_directories(cm_inference_shared PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_options(cm_inference_shared PRIVATE -Wall -Wextra -Wpedantic)

if(CM_OPT_INFO_VEC AND CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
    target_compile_options(cm_inference_lib PRIVATE -fopt-info-vec)
endif()

add_executable(cm_infer src/main.cpp)
target_link_libraries(cm_infer PRIVATE cm_inference_lib)
target_compile_options(cm_infer PRIVATE -Wall -Wextra -Wpedantic)

add_executable(cm_bench src/bench.cpp)
target_link_libraries(cm_bench PRIVATE cm_inference_lib)
target_compile_options(cm_bench PRIVATE -Wall -Wextra -Wpedantic)

if(CM_ENABLE_SANITIZERS)
    foreach(tgt cm_inference_lib cm_inference_shared cm_infer cm_bench)
        target_compile_options(${tgt} PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
        target_link_options(${tgt} PRIVATE -fsanitize=address,undefined)
    endforeach()
endif()

enable_testing()
add_executable(test_inference tests/test_inference.cpp)
target_link_libraries(test_inference PRIVATE cm_inference_lib)
target_compile_options(test_inference PRIVATE -Wall -Wextra -Wpedantic)
if(CM_ENABLE_SANITIZERS)
    target_compile_options(test_inference PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -g)
    target_link_options(test_inference PRIVATE -fsanitize=address,undefined)
endif()
add_test(NAME test_inference COMMAND test_inference)
