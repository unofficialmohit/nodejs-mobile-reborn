cmake_minimum_required(VERSION 3.22.1)
project(node_js_mobile_reborn CXX)

set(ENGINE_SRC ${CMAKE_CURRENT_SOURCE_DIR}/../../../../../../engine/additions/src)

add_library(node SHARED IMPORTED)
set_target_properties(node PROPERTIES
  IMPORTED_LOCATION ${RUNTIME_DIR}/${ANDROID_ABI}/libnode.so)

add_library(node-js-mobile-reborn SHARED
  jni.cc
  ${ENGINE_SRC}/mobile/bridge.cc)
target_compile_features(node-js-mobile-reborn PRIVATE cxx_std_20)
target_compile_options(node-js-mobile-reborn PRIVATE
  -Wall -Wextra -Wno-missing-field-initializers -fvisibility=hidden)
target_include_directories(node-js-mobile-reborn PRIVATE
  ${ENGINE_SRC} ${RUNTIME_DIR}/include)
# The C++ library is linked in; hidden, so that no other library picks it up.
target_link_options(node-js-mobile-reborn PRIVATE
  -Wl,-z,max-page-size=16384 -Wl,--exclude-libs,ALL)
target_link_libraries(node-js-mobile-reborn PRIVATE node log)
