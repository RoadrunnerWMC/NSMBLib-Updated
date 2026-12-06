# Script for auto-generating wheels.yml.

# Note: we build with the *oldest* available Python version, not the
# latest, because "The Stable ABI is not generally forward-compatible:
# an extension built and tested with CPython 3.10 will not generally be
# compatible with CPython 3.9." -- PEP 652

# Specifically, we build with the oldest Python version available in the
# manylinux container (since doing otherwise would be a logistical
# nightmare), but still test with older 3.x versions because in practice
# they generally *are* forward-compatible for relatively simple
# extension modules.

PLATFORMS = ['macos']#'windows', 'macos', 'ubuntu']
ARCHITECTURES = ['x86', 'x64', 'arm64']
CPYTHON_TEST_VERSIONS = [(3,10), (3,11), (3,12), (3,13), (3,14), (3,15)]
CPYTHON_BUILD_VERSION = (3,10)
CPYTHON_BUILD_VERSION_WIN_ARM = (3,11)
WINDOWS_ARM_RUNNER = 'windows-11-arm'
UBUNTU_ARM_RUNNER = 'ubuntu-26.04-arm'
MACOS_X86_RUNNER = 'macos-26-intel'


def strings_for(platform: str, pyver: tuple) -> (str, str, str):
    """
    Given a (major, minor) tuple (e.g. (3,7)), return three strings:
    - '3.7'
    - '37'
    - the appropriate command for calling that Python on the specified platform
    """
    pyver_str_dot = '.'.join(str(x) for x in pyver)
    pyver_str_none = ''.join(str(x) for x in pyver)

    if platform == 'ubuntu':
        # Use the Python installations provided by the manylinux container
        py_cmd = f'/opt/python/cp{pyver_str_none}-cp{pyver_str_none}/bin/python'
    else:
        py_cmd = 'python'

    return pyver_str_dot, pyver_str_none, py_cmd


def runner_for(platform: str, arch: str) -> str:
    """
    Return the name of the appropriate GitHub Actions runner image for
    this platform/arch combination
    """
    if platform == 'windows' and arch == 'arm64':
        return WINDOWS_ARM_RUNNER
    elif platform == 'ubuntu' and arch == 'arm64':
        return UBUNTU_ARM_RUNNER
    elif platform == 'macos' and arch == 'x64':
        return MACOS_X86_RUNNER
    else:
        return f'{platform}-latest'


def container_for(arch: str) -> str:
    """
    Return the name of the appropriate manylinux container for this arch
    """
    # There's also an "i686" container, but GitHub Actions can't use it
    # (running Node.js for the built-in actions fails) :(
    if arch == 'x86':
        # Can't raise an exception here, since the way this is used --
        # with only_on() -- requires it to return *something* on 32-bit
        # non-Ubuntu platforms, which will be discarded
        return 'NONE'
    else:
        arch = {'x64': 'x86_64', 'arm64': 'aarch64'}[arch]
        return f'quay.io/pypa/manylinux_2_28_{arch}'


def make_sdist_job(pyver: tuple) -> str:
    """
    Make a job that runs `setup.py sdist`
    """
    pyver_str_dot, pyver_str_none, _ = strings_for('ubuntu', pyver)
    # Ignore strings_for()'s py_cmd, since it gives us the one for the
    # manylinux container but we're just in a regular Ubuntu VM for this job
    py_cmd = 'python'

    return f"""
  sdist:

    runs-on: ubuntu-latest

    steps:
    - uses: actions/checkout@v7
    - name: Set up Python {pyver_str_dot}
      uses: actions/setup-python@v7
      with:
        python-version: "{pyver_str_dot}"
    - name: Install dependencies
      run: |
        {py_cmd} -m pip install --upgrade pip
        {py_cmd} -m pip install --upgrade setuptools
    - name: Build
      shell: bash
      run: |
        {py_cmd} setup.py sdist
    - name: Upload artifacts
      uses: actions/upload-artifact@v7
      with:
        name: sdist
        path: dist
    """


def make_build_job(platform: str, arch: str, pyver: tuple) -> str:
    """
    Make a build job for the specified platform and Python version
    """
    pyver_str_dot, pyver_str_none, py_cmd = strings_for(platform, pyver)

    def only_on(platform_2, text, additional_condition=True):
        return text if (platform == platform_2 and additional_condition) else ''

    def only_on_not(platform_2, text, additional_condition=True):
        return text if (platform != platform_2 and additional_condition) else ''

    interpreter_tags = ' '.join(f'cp{a}{b}' for a, b in CPYTHON_TEST_VERSIONS)

    return f"""
  build-{platform}-{arch}-abi3:

    runs-on: {runner_for(platform, arch)}
    {only_on('ubuntu', f'container: {container_for(arch)}')}

    steps:
    - uses: actions/checkout@v7
    {only_on_not('ubuntu', f'''
    - name: Set up Python {pyver_str_dot}
      uses: actions/setup-python@v7
      with:
        python-version: "{pyver_str_dot}"
        architecture: {arch}
    ''')}
    - name: Install dependencies
      run: |
        {py_cmd} -m pip install --upgrade pip
        {py_cmd} -m pip install --upgrade setuptools wheel packaging {only_on('ubuntu', 'auditwheel')}
    - name: Build
      shell: bash
      run: |
        CFLAGS="-O1 -g -fsanitize=address -fno-omit-frame-pointer" LDFLAGS="-fsanitize=address" {py_cmd} setup.py bdist_wheel
    {only_on('ubuntu', f'''
    - name: Run auditwheel
      run: |
        mkdir dist/wheelhouse
        {py_cmd} -m auditwheel repair -w dist/wheelhouse/ dist/*.whl
        rm dist/*.whl
        mv dist/wheelhouse/* dist/
        rm -rf dist/wheelhouse
    ''')}
    - name: Rename wheel file
      shell: bash
      run: |
        cd dist
        {py_cmd} ../.github/workflows/rename_wheel.py *.whl - {interpreter_tags}
    - name: Upload artifacts
      uses: actions/upload-artifact@v7
      with:
        name: build-{platform}-{arch}-abi3
        path: dist
        """


def make_test_job(platform: str, arch: str, pyver: tuple) -> str:
    """
    Make a test job for the specified platform and Python version
    (tests both the built wheel and the sdist)
    """
    pyver_str_dot, pyver_str_none, py_cmd = strings_for(platform, pyver)

    def only_if(condition, text):
        return text if condition else ''

    def only_on(platform_2, text):
        return only_if(platform == platform_2)

    return f"""
  test-{platform}-{arch}-{pyver_str_none}:

    needs: [build-{platform}-{arch}-abi3, sdist]
    runs-on: {runner_for(platform, arch)}
    {only_if(platform == 'ubuntu' and pyver >= CPYTHON_BUILD_VERSION, f'container: {container_for(arch)}')}

    steps:
    - uses: actions/checkout@v7
    {only_if((platform == 'ubuntu' and pyver < CPYTHON_BUILD_VERSION) or platform != 'ubuntu', f'''
    - name: Set up Python {pyver_str_dot}
      uses: actions/setup-python@v7
      with:
        python-version: "{pyver_str_dot}"
        architecture: {arch}
    ''')}
    - name: Download build artifact
      uses: actions/download-artifact@v8
      with:
        name: build-{platform}-{arch}-abi3
    - name: Download sdist artifact
      uses: actions/download-artifact@v8
      with:
        name: sdist
    - name: Install dependencies
      run: |
        {py_cmd} -m pip install --upgrade pip
        {py_cmd} -m pip install pytest
    - name: Install wheel
      shell: bash
      run: |
        {py_cmd} -m pip install *.whl
        unzip *.whl
        echo "XXX"
        otool -L nsmblib.abi3.so
        echo "YYY"
    - name: Test wheel with pytest
      run: |
        cd tests
        clang -print-file-name=libclang_rt.asan_osx_dynamic.dylib
        ASAN_LIB="$(clang -print-file-name=libclang_rt.asan_osx_dynamic.dylib)"
        DYLD_INSERT_LIBRARIES="$ASAN_LIB" {py_cmd} -c "print('Python started successfully')"
        ASAN_OPTIONS=verbosity=1:log_path=/tmp/asan {py_cmd} -c "import nsmblib" || true
        ls /tmp/asan*
        cat /tmp/asan*
        exit
        ASAN_OPTIONS=verify_asan_link_order=0 DYLD_INSERT_LIBRARIES="$ASAN_LIB" {py_cmd} -c "print('Python started successfully')"
        DYLD_INSERT_LIBRARIES="$ASAN_LIB" {py_cmd} -m pytest -vv
    - name: Uninstall wheel
      shell: bash
      run: {py_cmd} -m pip uninstall -y nsmblib
    - name: Install sdist
      shell: bash
      run: {py_cmd} -m pip install *.tar.gz
    - name: Test sdist with pytest
      run: |
        cd tests
        {py_cmd} -m pytest
    """


# YAML header
yml = ["""
name: Build and test
on: [push]

jobs:
"""]


# Make one build per platform (abi3),
# and perform one test per platform / Python version combo
yml.append(make_sdist_job(CPYTHON_BUILD_VERSION))
for platform in PLATFORMS:
    for arch in ARCHITECTURES:
        # No 32-bit x86 Ubuntu or macOS runners
        if platform in {'ubuntu', 'macos'} and arch == 'x86':
            continue

        # We *can* make x86_64 macOS builds, but -- at least currently
        # -- the arm64 ones are already automatically universal2, so
        # there's actually no point
        if platform == 'macos' and arch == 'x64':
            continue

        # GitHub doesn't provide Python 3.10 arm64 Windows builds, so we
        # need 3.11 here
        if platform == 'windows' and arch == 'arm64':
            build_version = CPYTHON_BUILD_VERSION_WIN_ARM
        else:
            build_version = CPYTHON_BUILD_VERSION

        yml.append(make_build_job(platform, arch, build_version))

        for pyver in CPYTHON_TEST_VERSIONS:
            # Same 3.10 Windows arm64 caveat as above
            if platform == 'windows' and arch == 'arm64' and pyver < CPYTHON_BUILD_VERSION_WIN_ARM:
                continue

            yml.append(make_test_job(platform, arch, pyver))


# Write the output file
with open('wheels.yml', 'w', encoding='utf-8') as f:
    f.write("""################################################################
# THIS FILE IS AUTOGENERATED -- DO NOT EDIT DIRECTLY
# Edit the Python script in this same folder instead, and then run it to
# regenerate this file.
################################################################
""")

    for line in ''.join(yml).splitlines():
        line = line.rstrip()
        if not line: continue
        f.write(line + '\n')
