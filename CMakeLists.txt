cmake_minimum_required(VERSION 3.21)
project(EnBL LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON) # clangd가 build/에서 읽는다

add_executable(enbl_core
    core/src/main.cpp
    core/src/app/core_app.cpp
    core/src/binary/binary_reader.cpp
    core/src/binary/lz4_chain.cpp
    core/src/enfusion/anm_reader.cpp
    core/src/enfusion/edds_converter.cpp
    core/src/enfusion/pak_reader.cpp
    core/src/enfusion/rdb_reader.cpp
    core/src/enfusion/terrain_reader.cpp
    core/src/enfusion/text_parser.cpp
    core/src/enfusion/xob_package.cpp
    core/src/enfusion/xob_reader.cpp
    core/src/json/json_writer.cpp
    core/src/net/workbench_client.cpp
    core/src/scan/asset_scanner.cpp
)
target_include_directories(enbl_core PRIVATE core/include)
target_link_libraries(enbl_core PRIVATE ws2_32)
target_compile_options(enbl_core PRIVATE /W4 /WX /utf-8)
