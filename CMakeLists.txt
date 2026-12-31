cmake_minimum_required(VERSION 3.16)
project(pcm2erm CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(pcm2erm src/pcm2erm.cpp src/pcm2erm_c.cpp)
set_target_properties(pcm2erm PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
target_include_directories(pcm2erm PUBLIC include)

if(MSVC)
    target_compile_options(pcm2erm PRIVATE /W4)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(pcm2erm PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_executable(pcm2erm_cli tools/pcm2erm_cli.cpp)
target_link_libraries(pcm2erm_cli PRIVATE pcm2erm)

enable_testing()
find_package(Python3 COMPONENTS Interpreter)
if(Python3_FOUND)
    add_test(
        NAME vectors
        COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/tests/validate.py
                $<TARGET_FILE:pcm2erm_cli> ${CMAKE_SOURCE_DIR}/tests/vectors
    )
endif()
