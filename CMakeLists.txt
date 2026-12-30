cmake_minimum_required(VERSION 3.16)
project(pcm2erm CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(pcm2erm STATIC src/pcm2erm.cpp)
target_include_directories(pcm2erm PUBLIC include)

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
