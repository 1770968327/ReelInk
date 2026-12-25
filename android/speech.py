"""Build CPU-only Android whisper-cli and pin optional weights by SHA-256."""

import json
import subprocess
import tarfile

from native import ABI, BUILD, ROOT, SDK, check_elf, dependency, digest, tool

VERSION = "b5907"
WHISPER = (
    "https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/b5907",
    "6896da37782405144d9c26160d51bac9eca265dfe6b15c744b25342aa46fd56b",
)


def models():
    entries = json.loads((ROOT / "src-tauri/resources/components.json").read_text(encoding="utf-8"))
    return {file["name"]: file for part in entries for file in part["assets"] if file["name"].endswith(".bin")}


def cli(abi):
    archive = dependency("whisper-b5907.tar.gz", *WHISPER)
    src = BUILD / "whisper.cpp-b5907"
    if not (src / "CMakeLists.txt").exists():
        with tarfile.open(archive) as tar:
            tar.extractall(BUILD, filter="data")
    work = BUILD / "whisper" / abi
    target = work / "bin/whisper-cli"
    stamp = work / "reelink-build.sha256"
    recipe = digest(__file__)
    if not (target.is_file() and stamp.is_file() and stamp.read_text("ascii") == recipe + digest(target)):
        cm = SDK / "cmake/3.22.1/bin"
        cmake = tool(cm, "cmake")
        ndk = SDK / "ndk/27.2.12479018/build/cmake/android.toolchain.cmake"
        # __FILE__ in ggml diagnostics should never reveal the developer's source directory.
        prefix = f'"-ffile-prefix-map={src.as_posix()}=whisper.cpp"'
        subprocess.run(
            [
                cmake,
                "-G",
                "Ninja",
                "-S",
                src,
                "-B",
                work,
                f"-DCMAKE_MAKE_PROGRAM={tool(cm, 'ninja')}",
                f"-DCMAKE_TOOLCHAIN_FILE={ndk}",
                f"-DCMAKE_C_FLAGS={prefix}",
                f"-DCMAKE_CXX_FLAGS={prefix}",
                "-DCMAKE_BUILD_TYPE=Release",
                f"-DANDROID_ABI={abi}",
                "-DANDROID_PLATFORM=android-29",
                "-DANDROID_STL=c++_static",
                "-DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON",
                "-DCMAKE_EXE_LINKER_FLAGS=-Wl,-z,max-page-size=16384 -Wl,-s",
                "-DBUILD_SHARED_LIBS=OFF",
                "-DWHISPER_BUILD_EXAMPLES=ON",
                "-DWHISPER_BUILD_TESTS=OFF",
                "-DWHISPER_BUILD_IS_DEV=OFF",
                "-DWHISPER_BUILD_SERVER=OFF",
                "-DWHISPER_CURL=OFF",
                "-DGGML_OPENMP=OFF",
                "-DGGML_NATIVE=OFF",
                "-DGGML_AVX=OFF",
                "-DGGML_AVX2=OFF",
                "-DGGML_FMA=OFF",
                "-DGGML_F16C=OFF",
                "-DGGML_BMI2=OFF",
                "-DGGML_SSE42=OFF",
                "-DGGML_CPU_ARM_ARCH=armv8-a",
                "-DGGML_CCACHE=OFF",
            ],
            check=True,
        )
        subprocess.run([cmake, "--build", work, "-j", "6", "--target", "whisper-cli"], check=True)
        stamp.write_text(recipe + digest(target), encoding="ascii")
    data = target.read_bytes()
    if src.as_posix().encode() in data or str(src).encode() in data:
        raise ValueError("Local paths in the speech runtime")
    assert check_elf(target.name, data, abi)
    return target


if __name__ == "__main__":
    for arch in ABI:
        print(arch, cli(arch).stat().st_size)
