# run your first tree

A small wheeled robot can move when its path is known to be clear. What should it do when that observation disappears? Run the example twice and watch the command change. Allow about five minutes with a prebuilt download, a terminal and a text editor.

## 1. unpack the starter

Choose your platform. Download both files into your Downloads folder and follow the unpacking command. The starter contains the `muslisp` interpreter and the editable `drive-or-hold.lisp` file. Everything runs locally.

<!-- starter-downloads -->

For a different platform or a source checkout, follow [build from source](#build-from-source).

## 2. run with a clear path

From the unpacked directory, run the example.

```sh
./bin/muslisp drive-or-hold.lisp
```

Look for this line in the output.

```text
(command 1)
```

**Move.** The tree received an `obstacle-clear` observation and wrote command `1` to its [blackboard](terminology.md), the memory it uses during execution. The command is simulated.

## 3. take away the observation

Open `drive-or-hold.lisp` in your text editor (or type `nano drive-or-hold.lisp` in the same terminal). Find this line.

```lisp
(define observed '((obstacle-clear #t)))
```

Replace it with an empty observation list and save the file. In nano, press Ctrl+O, Enter, then Ctrl+X.

```lisp
(define observed '())
```

What command do you expect now? Run the same file again.

```sh
./bin/muslisp drive-or-hold.lisp
```

```text
(command 0)
```

**Hold.** The first branch checks whether the key exists. Without the key, that branch fails and the selector takes the fallback, which writes `0`. Setting the value to `#f` would keep the key present. Restore the original line and rerun to get Move again.

??? example "Read the complete example"
    ```lisp
    --8<-- "examples/bt/drive-or-hold.lisp"
    ```

## where next

[Follow a tick through its event log](tutorials/runtime-contract-in-practice.md) to see which nodes ran and validate the recorded events. If you have an integration in mind, the [advanced guides](getting-oriented/choose-your-path.md) take you straight to C++, Nav2, planning or agent-proposed behaviour.

## build from source

Use this route if your OS or CPU differs from the downloads, or if macOS blocks the download because it has no Developer ID signature. Building takes additional time. You need Git, CMake 3.20 or newer, Ninja and a C++20 compiler. On macOS or Linux, open a terminal in the [project source](https://github.com/unswei/muesli-bt) and run the following from the repository root.

```sh
cmake --preset core-only
cmake --build --preset core-only --parallel --target muslisp
mkdir -p build/first-tree/bin
cp build/core-only/muslisp build/first-tree/bin/
cp examples/bt/drive-or-hold.lisp build/first-tree/
cd build/first-tree
```

Continue at [run with a clear path](#2-run-with-a-clear-path). For dependency installation and other build options, see [getting started](getting-started.md).
