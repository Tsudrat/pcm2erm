cmake_minimum_required(VERSION 3.16)
project(pcm2erm CXX)

option(PCM2ERM_BUILD_CLI "Build the pcm2erm command-line converter" ON)

add_library(pcm2erm src/pcm2erm.cpp src/pcm2erm_c.cpp)
set_target_properties(pcm2erm PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
target_include_directories(pcm2erm PUBLIC include)
target_compile_features(pcm2erm PUBLIC cxx_std_17)

if(MSVC)
    target_compile_options(pcm2erm PRIVATE /W4)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(pcm2erm PRIVATE -Wall -Wextra -Wpedantic)
endif()

if(PCM2ERM_BUILD_CLI)
    add_executable(pcm2erm_cli tools/pcm2erm_cli.cpp)
    target_link_libraries(pcm2erm_cli PRIVATE pcm2erm)
endif()

include(CTest)
if(BUILD_TESTING AND PCM2ERM_BUILD_CLI)
    find_package(Python3 COMPONENTS Interpreter)
    if(Python3_FOUND)
        add_test(
            NAME vectors
            COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tests/validate.py
                    $<TARGET_FILE:pcm2erm_cli> ${CMAKE_CURRENT_SOURCE_DIR}/tests/vectors
        )
    endif()
endif()
