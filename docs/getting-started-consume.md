# consume as a package

## what this is

This page shows how to install `muesli-bt` from source and consume it from a
separate CMake project using `find_package(muesli_bt CONFIG REQUIRED)`.

## when to use it

Use this flow when you are:

- embedding the runtime in another application
- building inspector/tooling consumers (for example Studio adapters)
- needing a clean runtime-only package boundary without demo sources

## how it works

`muesli-bt` installs exported CMake targets and public headers under an install
prefix. Downstream projects point `CMAKE_PREFIX_PATH` at that prefix and link
against imported targets.

Core runtime target:

- `muesli_bt::runtime`

Optional integration targets (only when built and exported):

- `muesli_bt::integration_pybullet`
- `muesli_bt::integration_booster` (SDK-independent local host bridge)
- `muesli_bt::integration_webots`
- `muesli_bt::integration_ros2` (Linux ROS2 transport target)

## api / syntax

Install from source (runtime-only boundary):

```bash
cmake -S . -B build/install-core -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PWD/build/install-root" \
  -DMUESLI_BT_BUILD_INTEGRATION_PYBULLET=OFF \
  -DMUESLI_BT_BUILD_INTEGRATION_WEBOTS=OFF \
  -DMUESLI_BT_BUILD_INTEGRATION_ROS2=OFF \
  -DMUESLI_BT_BUILD_INTEGRATION_BOOSTER=OFF \
  -DMUESLI_BT_BUILD_PYTHON_BRIDGE=OFF \
  -DMUESLI_BT_BUILD_WEBOTS_EXAMPLES=OFF
cmake --build build/install-core --parallel
cmake --install build/install-core
```

Source installs from the current development tree include the CLI and a small
behaviour tree. From the repository root, copy `drive-or-hold.lisp` from
`build/install-root/share/muesli_bt/examples/` into your working directory.
Run `build/install-root/bin/muslisp drive-or-hold.lisp`.
The example prints `(command 1)` when the clearance observation is present.
The [Field Guide quickstart](getting-started-10min.md) provides tested macOS and Ubuntu starter downloads from the same revision as the published guide. Each starter puts the editable example at its root for `./bin/muslisp drive-or-hold.lisp`. For a version-pinned C++ SDK, the generic [v0.8.0 release archives](https://github.com/unswei/muesli-bt/releases/tag/v0.8.0) contain the SDK only.

Consume from another project:

```cmake
find_package(muesli_bt CONFIG REQUIRED)

add_executable(app main.cpp)
target_link_libraries(app PRIVATE muesli_bt::runtime)
```

Optional integration probe pattern:

```cmake
if(TARGET muesli_bt::integration_pybullet)
  target_link_libraries(app PRIVATE muesli_bt::integration_pybullet)
endif()

if(TARGET muesli_bt::integration_booster)
  target_link_libraries(app PRIVATE muesli_bt::integration_booster)
endif()

if(TARGET muesli_bt::integration_webots)
  target_link_libraries(app PRIVATE muesli_bt::integration_webots)
endif()

if(TARGET muesli_bt::integration_ros2)
  target_link_libraries(app PRIVATE muesli_bt::integration_ros2)
endif()
```

Recommended consumer preset shape:

```json
{
  "version": 6,
  "configurePresets": [
    {
      "name": "dev",
      "generator": "Ninja",
      "binaryDir": "${sourceDir}/build/dev",
      "cacheVariables": {
        "CMAKE_BUILD_TYPE": "Debug",
        "CMAKE_PREFIX_PATH": "/abs/path/to/muesli-bt/build/install-root"
      }
    }
  ]
}
```

## example

Minimal configure + build in a downstream consumer:

```bash
cmake -S . -B build/dev -G Ninja \
  -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_PREFIX_PATH="/abs/path/to/muesli-bt/build/install-root"
cmake --build build/dev --parallel
```

Studio/tooling contract assets are installed with the package and exposed via
`muesli_bt_SHARE_DIR` in `muesli_btConfig.cmake`.

## gotchas

- `muesli_bt::integration_webots` is omitted when Webots SDK is unavailable.
- `muesli_bt::integration_booster` uses Unix-domain sockets at runtime and
  fails closed on platforms without them.
- `muesli_bt::integration_ros2` currently targets Ubuntu 22.04 + ROS 2 Humble with `nav_msgs/msg/Odometry` input and `geometry_msgs/msg/Twist` output.
- enabling `MUESLI_BT_BUILD_PYTHON_BRIDGE` requires PyBullet integration.
- do not link against non-exported internal targets; only use imported
  `muesli_bt::*` targets.

## see also

- [getting started](getting-started.md)
- [muesli-studio integration contract](contracts/muesli-studio-integration.md)
- [contracts index](contracts/README.md)
